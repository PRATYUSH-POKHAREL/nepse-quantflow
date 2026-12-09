"""Saved signals to watch. They are checked against the latest prices whenever the page opens."""

import numpy as np

from . import strategies
from .data import DataError
from .userdata import JsonFile, new_id

MAX_ALERTS = 20
LOOKBACK_DAYS = 90


class Alerts:
    def __init__(self, user, prices_of):
        self.file = JsonFile(user, 'alerts.json', [])
        self.prices_of = prices_of

    def create(self, symbol, strategy, side):
        if side not in ('both', 'buy', 'sell'):
            raise DataError('Choose buy signals, sell signals or both.')
        if strategy == 'buy_hold':
            raise DataError('Buy and hold has no signals to watch.')
        params = strategies.clean_params(strategy)
        self.prices_of(symbol)
        if len(self.file.data) >= MAX_ALERTS:
            raise DataError(f'You can keep up to {MAX_ALERTS} alerts.')
        self.file.data.append({'id': new_id(), 'symbol': symbol, 'strategy': strategy, 'params': params, 'side': side})
        self.file.save()

    def delete(self, alert_id):
        self.file.data = [a for a in self.file.data if a['id'] != alert_id]
        self.file.save()

    def check(self):
        """Every alert with its signals from the last 90 days of its data, newest first."""
        checked = []
        for alert in self.file.data:
            row = {'id': alert['id'], 'symbol': alert['symbol'], 'side': alert['side'],
                   'strategy': strategies.label(alert['strategy'], alert['params']), 'signals': [], 'today': False}
            checked.append(row)
            try:
                df = self.prices_of(alert['symbol'])
            except DataError as error:
                row['error'] = str(error)
                continue
            wanted = {'both': (1, -1), 'buy': (1,), 'sell': (-1,)}[alert['side']]
            signals = strategies.signals(alert['strategy'], df, alert['params'])
            recent = (df.index[-1] - df.index).days <= LOOKBACK_DAYS
            for i in np.flatnonzero(np.isin(signals, wanted) & recent)[::-1]:
                row['signals'].append({'date': str(df.index[i].date()), 'price': round(float(df['Close'].iloc[i]), 2),
                                       'side': 'BUY' if signals[i] > 0 else 'SELL'})
            row['today'] = bool(row['signals']) and row['signals'][0]['date'] == str(df.index[-1].date())
            row['checked'] = str(df.index[-1].date())
        return checked
