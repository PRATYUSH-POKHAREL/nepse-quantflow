"""The backtest engine: turns signals into trades, costs, tax and performance figures."""

import numpy as np
import pandas as pd

from . import strategies
from .costs import affordable_shares, capital_gains_tax, trade_cost
from .data import DataError

DAYS_PER_YEAR = 252


def simulate(df, signals, capital):
    """Trade one stock, long only, with all available cash.

    A signal from day t is filled at the open of day t+1, so no decision can use a
    price that was not known yet. `df` and `signals` cover the same days, and
    `signals` must already be shifted by one day (see `backtest`).
    """
    opens, closes = df['Open'].to_numpy(), df['Close'].to_numpy()
    cash_by_day = np.empty(len(df))
    shares_by_day = np.zeros(len(df))
    cash, shares, filled_to = float(capital), 0, 0
    orders, trips, entry = [], [], None

    for i in np.flatnonzero(signals):
        wanted = signals[i]
        if (wanted > 0) == (shares > 0):
            continue  # already in the right position
        price = opens[i]
        if wanted > 0:
            quantity = affordable_shares(cash, price)
            if quantity == 0:
                continue
        else:
            quantity = shares
        cash_by_day[filled_to:i], shares_by_day[filled_to:i], filled_to = cash, shares, i

        value = quantity * price
        fees, tax, profit = trade_cost(value), 0.0, None
        if wanted > 0:
            cash -= value + fees
            shares, entry = quantity, (i, value + fees)
        else:
            gain = value - fees - entry[1]
            tax = capital_gains_tax(gain, (df.index[i] - df.index[entry[0]]).days)
            profit = gain - tax
            cash += value - fees - tax
            shares = 0
            trips.append(profit)
        orders.append({'date': str(df.index[i].date()), 'action': 'BUY' if wanted > 0 else 'SELL',
                       'shares': int(quantity), 'price': round(float(price), 2), 'fees': round(fees, 2),
                       'tax': round(tax, 2), 'profit': None if profit is None else round(profit, 2)})

    cash_by_day[filled_to:], shares_by_day[filled_to:] = cash, shares
    equity = pd.Series(cash_by_day + shares_by_day * closes, index=df.index)
    return equity, orders, trips, shares_by_day > 0


def drawdown(equity, capital):
    peak = np.maximum(equity.cummax(), capital)
    return (equity / peak - 1) * 100


def chart_dates(index):
    """The last trading day of each week, or every day for short periods."""
    return index.to_series().groupby(index.to_period('W')).tail(1).index if len(index) > 260 else index


def daily_returns(equity, capital):
    return (equity / equity.shift(fill_value=capital) - 1).to_numpy()


def sharpe(returns):
    spread = returns.std(ddof=1) if len(returns) > 1 else 0
    return float(returns.mean() / spread * np.sqrt(DAYS_PER_YEAR)) if spread > 1e-12 else 0.0


def sharpe_range(returns, samples=500, block=20):
    """95% range for the Sharpe ratio from a block bootstrap.

    Re-draws 20-day blocks of daily returns to show how much of the result could be luck.
    """
    n = len(returns)
    if n < block * 3:
        return None
    starts = np.random.default_rng(0).integers(0, n - block + 1, (samples, n // block))
    drawn = returns[(starts[:, :, None] + np.arange(block)).reshape(samples, -1)]
    spread = drawn.std(axis=1, ddof=1)
    if not (spread > 1e-12).all():
        return None
    low, high = np.percentile(drawn.mean(axis=1) / spread * np.sqrt(DAYS_PER_YEAR), [2.5, 97.5])
    return [round(float(low), 2), round(float(high), 2)]


def window(df, start, end):
    """Check the date range and return it as a boolean mask over the price table."""
    try:
        start, end = pd.Timestamp(start), pd.Timestamp(end)
    except (ValueError, TypeError):
        raise DataError('Please enter valid dates.') from None
    if pd.isna(start) or pd.isna(end) or start >= end:
        raise DataError('The start date must be before the end date.')
    mask = (df.index >= start) & (df.index <= end)
    if mask.sum() < 20:
        raise DataError(f'There are too few prices in that range. This data runs from '
                        f'{df.index[0].date()} to {df.index[-1].date()}.')
    return mask


def check_capital(capital):
    try:
        capital = float(capital)
    except (TypeError, ValueError):
        raise DataError('Capital must be a number.') from None
    if not 1_000 <= capital <= 1_000_000_000:
        raise DataError('Capital must be between NPR 1,000 and NPR 100 crore.')
    return capital


def backtest(df, raw_signals, mask, capital, name='', detail=True):
    """Run signals over the masked dates and report the results.

    Signals are worked out on the full history, so moving averages are already warm on
    the first day, then shifted one day to fill at the next open.
    """
    fills = np.concatenate(([0], raw_signals[:-1]))
    if (raw_signals == 1).all():
        fills[0] = 1  # buy and hold may start on the very first day of the data
    df, fills = df[mask], fills[mask]
    equity, orders, trips, held = simulate(df, fills, capital)
    returns = daily_returns(equity, capital)
    falls = drawdown(equity, capital)
    total = equity.iloc[-1] / capital - 1
    result = {
        'strategy': name,
        'total_return': round(float(total) * 100, 2),
        'sharpe_ratio': round(sharpe(returns), 2),
        'max_drawdown': round(float(falls.min()), 2),
        'closed_trades': len(trips),
        'win_rate': round(sum(p > 0 for p in trips) / len(trips) * 100, 1) if trips else None,
    }
    if not detail:
        return result

    years = max((df.index[-1] - df.index[0]).days / 365.25, 1 / 365.25)
    downside = np.sqrt(np.mean(np.minimum(returns, 0) ** 2)) * np.sqrt(DAYS_PER_YEAR)
    won, lost = sum(p for p in trips if p > 0), -sum(p for p in trips if p < 0)
    weekly = chart_dates(equity.index)
    result.update({
        'initial_capital': capital,
        'final_equity': round(float(equity.iloc[-1]), 2),
        'cagr': round(((1 + total) ** (1 / years) - 1) * 100, 2) if years >= 1 else None,
        'volatility': round(float(returns.std(ddof=1)) * np.sqrt(DAYS_PER_YEAR) * 100, 2),
        'sortino': round(float(returns.mean() * DAYS_PER_YEAR / downside), 2) if downside > 1e-12 else None,
        'sharpe_range': sharpe_range(returns),
        'profit_factor': round(won / lost, 2) if lost else None,
        'exposure': round(float(held.mean()) * 100, 1),
        'total_fees': round(sum(o['fees'] for o in orders), 2),
        'total_tax': round(sum(o['tax'] for o in orders), 2),
        'orders': orders,
        'dates': [str(d.date()) for d in weekly],
        'equity': [round(float(v), 2) for v in equity.loc[weekly]],
        'drawdown': [round(float(v), 2) for v in falls.loc[weekly]],
    })
    return result


def hold_curve(df, mask, capital):
    """Daily value of buying on the first day of the mask and never selling."""
    part = df[mask]
    return simulate(part, np.ones(len(part), dtype=int), capital)[0]


def run(df, start, end, capital=100_000, strategy='ma_crossover', params=None, detail=True):
    """Backtest one built-in strategy."""
    params = strategies.clean_params(strategy, params)
    return backtest(df, strategies.signals(strategy, df, params), window(df, start, end),
                    check_capital(capital), strategies.label(strategy, params), detail)


def run_custom(df, start, end, capital, spec):
    """Backtest rules made in the strategy builder."""
    name = str(spec.get('name') or 'My strategy')[:60]
    return backtest(df, strategies.custom_signals(df, spec), window(df, start, end), check_capital(capital), name)
