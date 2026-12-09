"""Paper portfolios, valued at the latest price after the cost of selling."""

from .costs import trade_cost
from .data import DataError
from .userdata import JsonFile, new_id

MAX_PORTFOLIOS, MAX_HOLDINGS = 20, 100


class Portfolios:
    def __init__(self, user, price_of):
        self.file = JsonFile(user, 'portfolios.json', {})
        self.price_of = price_of

    def _get(self, pid):
        if pid not in self.file.data:
            raise DataError('That portfolio no longer exists. Guest data is cleared when the server restarts.')
        return self.file.data[pid]

    def create(self, name):
        name = str(name or '').strip()[:60]
        if not name:
            raise DataError('Give the portfolio a name.')
        if len(self.file.data) >= MAX_PORTFOLIOS:
            raise DataError(f'You can keep up to {MAX_PORTFOLIOS} portfolios.')
        pid = new_id()
        self.file.data[pid] = {'name': name, 'holdings': []}
        self.file.save()
        return pid

    def delete(self, pid):
        self._get(pid)
        del self.file.data[pid]
        self.file.save()

    def add(self, pid, symbol, shares, price):
        holdings = self._get(pid)['holdings']
        try:
            shares, price = int(shares), float(price)
        except (TypeError, ValueError, OverflowError):
            raise DataError('Shares and price must be numbers.') from None
        if not (1 <= shares <= 10_000_000 and 0 < price <= 1_000_000):
            raise DataError('Enter at least 1 share and a price above zero.')
        if len(holdings) >= MAX_HOLDINGS:
            raise DataError(f'A portfolio can hold up to {MAX_HOLDINGS} entries.')
        self.price_of(symbol)  # rejects unknown stocks
        holdings.append({'id': new_id(), 'symbol': symbol, 'shares': shares, 'price': price})
        self.file.save()

    def remove(self, pid, holding_id):
        portfolio = self._get(pid)
        portfolio['holdings'] = [h for h in portfolio['holdings'] if h['id'] != holding_id]
        self.file.save()

    def all(self):
        return [self._value(pid, p) for pid, p in self.file.data.items()]

    def _value(self, pid, portfolio):
        rows = []
        for h in portfolio['holdings']:
            try:
                now = self.price_of(h['symbol'])
            except DataError:  # an uploaded file that has since been deleted
                now = h['price']
            paid = h['shares'] * h['price']
            value = h['shares'] * now
            cost, worth = paid + trade_cost(paid), value - trade_cost(value)
            rows.append({**h, 'now': round(now, 2), 'cost': round(cost, 2), 'worth': round(worth, 2),
                         'profit': round(worth - cost, 2), 'profit_pct': round((worth / cost - 1) * 100, 2)})
        cost, worth = sum(r['cost'] for r in rows), sum(r['worth'] for r in rows)
        return {'id': pid, 'name': portfolio['name'], 'holdings': rows, 'cost': round(cost, 2),
                'worth': round(worth, 2), 'profit': round(worth - cost, 2),
                'profit_pct': round((worth / cost - 1) * 100, 2) if cost else 0}
