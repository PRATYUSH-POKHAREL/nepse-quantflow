"""What it costs an individual to trade on NEPSE.

Rates checked on 2026-12-10 against guides published in October 2026:
  https://sharehubnepal.com/blogs/real-cost-of-buying-and-selling-shares-in-nepal
  https://nepsense.com/guides/share-trading-cost-nepal
Today's rates are applied to every date in a backtest. Brokers may charge less than
the listed commission, and sources differ on whether the DP charge applies to buys.
"""

# (trade value up to, rate). The rate applies to the whole trade, not to bands of it.
COMMISSION_SLABS = [
    (50_000, 0.0036),
    (500_000, 0.0033),
    (2_000_000, 0.0031),
    (10_000_000, 0.0027),
    (float('inf'), 0.0024),
]
MIN_COMMISSION = 10
SEBON_RATE = 0.00015
DP_CHARGE = 25
CGT_SHORT = 0.05     # held 365 days or fewer
CGT_LONG = 0.0375    # held longer


def commission(value):
    rate = next(rate for limit, rate in COMMISSION_SLABS if value <= limit)
    return max(value * rate, MIN_COMMISSION)


def trade_cost(value):
    """Commission, SEBON fee and DP charge for one buy or one sell."""
    return commission(value) + value * SEBON_RATE + DP_CHARGE


def capital_gains_tax(gain, days_held):
    """Tax on a gain that is already net of all trading costs. Losses are not taxed."""
    return max(gain, 0) * (CGT_LONG if days_held > 365 else CGT_SHORT)


def affordable_shares(cash, price):
    """The most whole shares that cash can buy once costs are paid."""
    shares = int(cash / price)
    while shares > 0:
        value = shares * price
        total = value + trade_cost(value)
        if total <= cash:
            return shares
        shares -= max(1, int((total - cash) / price))
    return 0
