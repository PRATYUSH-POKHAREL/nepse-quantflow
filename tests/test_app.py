import io
from datetime import datetime

import pytest

from app import app
from quantflow.market import is_open

PAGES = ['dashboard', 'compare', 'optimizer', 'walkforward', 'builder', 'data', 'market', 'portfolio', 'alerts', 'learn']


def upload(client, name='mine', closes=None):
    closes = closes or [100 + i % 9 for i in range(90)]
    text = 'Date,Close\n' + '\n'.join(f'2024-{1 + i // 28:02d}-{1 + i % 28:02d},{c}' for i, c in enumerate(closes))
    return client.post('/api/data', data={'name': name, 'file': (io.BytesIO(text.encode()), 'p.csv')})


@pytest.mark.parametrize('name', PAGES)
def test_pages_need_a_session(client, name):
    assert client.get('/' + name).status_code == 200
    assert app.test_client().get('/' + name).location == '/login'


@pytest.mark.parametrize('topic', ['start', 'strategies', 'metrics', 'costs', 'mistakes', 'nepse', 'glossary', 'nonsense'])
def test_learn_topics(client, topic):
    assert client.get('/learn?topic=' + topic).status_code == 200


def test_public_pages_and_api_lock():
    visitor = app.test_client()
    assert visitor.get('/').status_code == visitor.get('/login').status_code == visitor.get('/healthz').status_code == 200
    assert visitor.post('/api/backtest', json={}).status_code == 401


@pytest.mark.parametrize('strategy', ['ma_crossover', 'rsi', 'bollinger', 'buy_hold'])
def test_backtest_and_exports(client, strategy):
    asked = {'symbol': 'NABIL', 'strategy': strategy}
    reply = client.post('/api/backtest', json=asked).json
    assert reply['ok'] and len(reply['data']['equity']) == len(reply['data']['dates']) == len(reply['hold']['equity'])
    assert client.post('/api/export/pdf', json=asked).data.startswith(b'%PDF')
    assert client.post('/api/export/csv', json=asked).data.startswith(b'date,action')


@pytest.mark.parametrize('asked', [
    {}, {'symbol': 'NOPE'}, {'symbol': 'NABIL', 'capital': 'lots'}, {'symbol': 'NABIL', 'capital': 'nan'},
    {'symbol': 'NABIL', 'start_date': '2024-01-01', 'end_date': '2023-01-01'}, {'symbol': 'NABIL', 'strategy': 'magic'},
    {'symbol': 'NABIL', 'strategy': 'custom', 'spec': {'entry': [], 'exit': []}}, {'symbol': 'NABIL', 'start_date': 'soon'},
])
def test_bad_requests_are_explained(client, asked):
    reply = client.post('/api/backtest', json=asked)
    assert reply.status_code == 400 and reply.json['error']


def test_compare_optimise_and_walk_forward(client):
    assert len(client.post('/api/compare', json={'symbols': ['NABIL', 'NTC']}).json['results']) == 2
    assert client.post('/api/compare', json={'symbols': ['NABIL', 'NABIL']}).status_code == 400
    assert client.post('/api/optimize', json={'symbol': 'NABIL', 'strategy': 'rsi'}).json['data']['tested'] == 64
    assert client.post('/api/walkforward', json={'symbol': 'NABIL'}).json['data']['windows']


def test_upload_is_private_and_usable(client):
    reply = upload(client).json
    assert reply['saved']['symbol'] == reply['files'][0]['symbol'] == 'MY-MINE'
    asked = {'symbol': 'MY-MINE', 'strategy': 'rsi', 'start_date': '2024-01-01'}
    assert client.post('/api/backtest', json=asked).json['ok']
    other = app.test_client()
    other.get('/demo')
    assert other.post('/api/backtest', json=asked).status_code == 400
    assert client.delete('/api/data', json={'symbol': 'MY-MINE'}).json['files'] == []


def test_portfolio_profit_is_after_costs(client):
    pid = client.post('/api/portfolio', json={'action': 'create', 'name': 'Test'}).json['portfolios'][0]['id']
    now = client.get('/api/price/NABIL').json['price']
    reply = client.post('/api/portfolio', json={'action': 'add', 'portfolio_id': pid, 'symbol': 'NABIL', 'shares': 10, 'price': now})
    assert reply.json['portfolios'][0]['holdings'][0]['profit'] < 0  # fees on both sides
    bad = {'action': 'add', 'portfolio_id': pid, 'symbol': 'NABIL', 'shares': -5, 'price': now}
    assert client.post('/api/portfolio', json=bad).status_code == 400


def test_alerts_report_real_signals(client):
    closes = [100.0] * 60 + [100 - i for i in range(15)] + [85 + 3 * i for i in range(15)]
    upload(client, closes=closes)
    alerts = client.post('/api/alerts', json={'symbol': 'MY-MINE', 'strategy': 'rsi', 'side': 'buy'}).json['alerts']
    assert [s['side'] for s in alerts[0]['signals']] == ['BUY']
    assert client.delete('/api/alerts', json={'id': alerts[0]['id']}).json['alerts'] == []


def test_old_demo_password_and_forged_google_callback_fail():
    visitor = app.test_client()
    visitor.post('/login', data={'email': 'demo@quantflow.com', 'password': 'password'})
    visitor.get('/auth/google/callback?code=x&state=y')
    assert visitor.get('/dashboard').location == '/login'


def test_market_hours():
    assert is_open(datetime(2026, 12, 11, 11, 0)) and not is_open(datetime(2026, 12, 11, 15, 0))  # Friday
    assert not is_open(datetime(2026, 12, 13, 12, 0))  # Sunday
