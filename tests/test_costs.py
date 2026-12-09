import pytest

from quantflow import costs


@pytest.mark.parametrize('value, expected', [
    (1_000, 10),               # minimum commission
    (50_000, 180),             # 0.36%
    (100_000, 330),            # 0.33% on the whole amount, not in bands
    (1_000_000, 3_100),        # 0.31%
    (5_000_000, 13_500),       # 0.27%
    (20_000_000, 48_000),      # 0.24%
])
def test_commission_slabs(value, expected):
    assert costs.commission(value) == pytest.approx(expected)


def test_trade_cost_adds_sebon_and_dp():
    assert costs.trade_cost(100_000) == pytest.approx(330 + 15 + 25)


def test_tax_depends_on_holding_period_and_ignores_losses():
    assert costs.capital_gains_tax(1_000, 365) == pytest.approx(50)
    assert costs.capital_gains_tax(1_000, 366) == pytest.approx(37.5)
    assert costs.capital_gains_tax(-1_000, 10) == 0


@pytest.mark.parametrize('cash, price', [(100_000, 333.33), (50_200, 100), (1_000, 7.1), (30, 10), (501_800, 250)])
def test_affordable_shares_never_overspends(cash, price):
    shares = costs.affordable_shares(cash, price)
    assert shares == 0 or shares * price + costs.trade_cost(shares * price) <= cash
