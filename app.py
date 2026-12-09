"""NEPSE QuantFlow web app: pages, sign-in and the JSON API around the quantflow package."""

import csv
import hmac
import io
import json
import os
import secrets
from functools import lru_cache, wraps

import requests
from flask import Flask, jsonify, redirect, render_template, request, send_file, session
from werkzeug.exceptions import HTTPException

from quantflow import costs, engine, market, optimize, report
from quantflow.alerts import Alerts
from quantflow.data import UPLOAD_PREFIX, DataError, UploadStore, simulated_prices, today
from quantflow.portfolio import Portfolios
from quantflow.stocks import get_all_stocks, get_sectors, get_stock, get_stocks_by_sector, search_stocks
from quantflow.userdata import user_dir

app = Flask(__name__)
# Set SECRET_KEY in production so sign-ins survive a restart.
app.secret_key = os.environ.get('SECRET_KEY') or secrets.token_hex(32)
app.config.update(
    SESSION_COOKIE_SAMESITE='Lax',
    SESSION_COOKIE_SECURE=bool(os.environ.get('RENDER')),
    MAX_CONTENT_LENGTH=2 * 1024 * 1024,
)
app.json.sort_keys = False

# Optional email accounts, as JSON in an environment variable: {"you@example.com": "password"}.
# Never put passwords in this file: the repository is public.
USERS = json.loads(os.environ.get('QUANTFLOW_USERS') or '{}')


def google_credentials():
    """OAuth client from environment variables, or from google_credentials.json when run locally."""
    client = {'client_id': os.environ.get('GOOGLE_CLIENT_ID'), 'client_secret': os.environ.get('GOOGLE_CLIENT_SECRET')}
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'google_credentials.json')
    if not client['client_id'] and os.path.exists(path):
        with open(path) as f:
            client = json.load(f).get('web', {})
    return client if client.get('client_id') and client.get('client_secret') else None


GOOGLE = google_credentials()
GOOGLE_REDIRECT_URI = os.environ.get('GOOGLE_REDIRECT_URI', 'http://localhost:8080/auth/google/callback')


@app.after_request
def security_headers(response):
    response.headers.setdefault('X-Content-Type-Options', 'nosniff')
    response.headers.setdefault('X-Frame-Options', 'SAMEORIGIN')
    response.headers.setdefault('Referrer-Policy', 'strict-origin-when-cross-origin')
    return response


# ---------- helpers ----------

def page(view):
    """Pages need a sign-in."""
    @wraps(view)
    def wrapped(*args, **kwargs):
        return view(*args, **kwargs) if 'user' in session else redirect('/login')
    return wrapped


def api(view):
    """API calls need a sign-in, and report problems as JSON."""
    @wraps(view)
    def wrapped(*args, **kwargs):
        if 'user' not in session:
            return jsonify(ok=False, error='Your session has ended. Open the demo again.'), 401
        try:
            result = view(*args, **kwargs)
            return jsonify(ok=True, **(result or {})) if result is None or isinstance(result, dict) else result
        except DataError as error:
            return jsonify(ok=False, error=str(error)), 400
        except HTTPException as error:
            message = 'That file is too large. The limit is 2 MB.' if error.code == 413 else error.description
            return jsonify(ok=False, error=message), error.code
        except Exception:
            app.logger.exception('Request failed')
            return jsonify(ok=False, error='Something went wrong on our side. Please try again.'), 500
    return wrapped


def body():
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        raise DataError('The request was not valid JSON.')
    return data


def uploads():
    return UploadStore(user_dir(session['user']))


def prices(symbol):
    symbol = str(symbol or '').upper()
    if symbol.startswith(UPLOAD_PREFIX):
        return uploads().load(symbol)
    if not get_stock(symbol):
        raise DataError('Unknown stock.')
    return simulated_prices(symbol)


def latest_price(symbol):
    return float(prices(symbol)['Close'].iloc[-1])


def period(data):
    return data.get('start_date') or '2020-01-01', data.get('end_date') or str(today().date())


def run_with_hold(data):
    """The requested strategy and buy and hold, over the same prices and dates."""
    df = prices(data.get('symbol'))
    capital = data.get('capital', 100_000)
    if data.get('strategy') == 'custom':
        spec = data.get('spec')
        if not isinstance(spec, dict):
            raise DataError('The strategy rules are missing.')
        result = engine.run_custom(df, *period(data), capital, spec)
    else:
        result = engine.run(df, *period(data), capital, data.get('strategy', 'ma_crossover'), data.get('params'))
    return result, engine.run(df, *period(data), capital, 'buy_hold')


def render(template, **context):
    mine = [{'symbol': s, 'name': 'Your uploaded prices'} for s in uploads().list()]
    groups = ([('Your data', mine)] if mine else []) + [(s, get_stocks_by_sector(s)) for s in get_sectors()]
    return render_template(template, user_name=session.get('user_name'), stock_groups=groups,
                           today=str(today().date()), **context)


# ---------- public pages and sign-in ----------

@app.route('/')
def home():
    return render_template('landing.html', signed_in='user' in session, total_stocks=len(get_all_stocks()),
                           total_sectors=len(get_sectors()), sample=landing_sample(today()), costs=costs,
                           slabs=[[None if limit == float('inf') else limit, rate] for limit, rate in costs.COMMISSION_SLABS])


@lru_cache(maxsize=1)
def landing_sample(day):
    """A real run of the engine, on simulated prices, for the landing page chart."""
    df, dates = simulated_prices('NABIL'), ('2020-01-01', day)
    return {'strategy': engine.run(df, *dates), 'hold': engine.run(df, *dates, strategy='buy_hold')}


@app.route('/healthz')
def health():
    return 'ok'


def sign_in(user, name):
    session.clear()
    session['user'], session['user_name'] = user, name


@app.route('/demo')
def demo():
    """One-click demo. Every visitor gets a private guest workspace."""
    if 'user' not in session:
        sign_in(f'guest-{secrets.token_hex(16)}', 'Guest')
    return redirect('/dashboard')


@app.route('/login', methods=['GET', 'POST'])
def login():
    if 'user' in session:
        return redirect('/dashboard')
    error = 'Google sign-in did not work. Please try again.' if request.args.get('error') else None
    if request.method == 'POST':
        email = request.form.get('email', '').strip().lower()
        password = request.form.get('password', '')
        if email in USERS and hmac.compare_digest(USERS[email].encode(), password.encode()):
            sign_in(email, email.split('@')[0].capitalize())
            return redirect('/dashboard')
        error = 'Wrong email or password.'
    return render_template('login.html', google_enabled=bool(GOOGLE), email_enabled=bool(USERS), error=error)


@app.route('/auth/google')
def google_login():
    if not GOOGLE:
        return redirect('/login')
    session['oauth_state'] = secrets.token_urlsafe(24)
    query = requests.models.PreparedRequest()
    query.prepare_url('https://accounts.google.com/o/oauth2/v2/auth', {
        'response_type': 'code', 'client_id': GOOGLE['client_id'], 'redirect_uri': GOOGLE_REDIRECT_URI,
        'scope': 'openid email profile', 'prompt': 'select_account', 'state': session['oauth_state']})
    return redirect(query.url)


@app.route('/auth/google/callback')
def google_callback():
    state = session.pop('oauth_state', None)
    if not GOOGLE or not state or state != request.args.get('state') or not request.args.get('code'):
        return redirect('/login?error=1')
    try:
        token = requests.post('https://oauth2.googleapis.com/token', timeout=10, data={
            'code': request.args['code'], 'client_id': GOOGLE['client_id'], 'client_secret': GOOGLE['client_secret'],
            'redirect_uri': GOOGLE_REDIRECT_URI, 'grant_type': 'authorization_code'}).json()['access_token']
        profile = requests.get('https://www.googleapis.com/oauth2/v3/userinfo', timeout=10,
                               headers={'Authorization': f'Bearer {token}'}).json()
        if not profile.get('email') or not profile.get('email_verified'):
            return redirect('/login?error=1')
    except (requests.RequestException, KeyError, ValueError):
        return redirect('/login?error=1')
    sign_in(profile['email'].lower(), profile.get('name') or 'You')
    return redirect('/dashboard')


@app.route('/logout')
def logout():
    session.clear()
    return redirect('/')


# ---------- app pages ----------

@app.route('/dashboard')
@page
def dashboard():
    return render('dashboard.html', active='dashboard')


@app.route('/market')
@page
def market_page():
    return render('market.html', active='market', data=market.overview())


@app.route('/compare')
@page
def compare_page():
    return render('compare.html', active='compare')


@app.route('/optimizer')
@page
def optimizer_page():
    return render('optimizer.html', active='optimizer')


@app.route('/walkforward')
@page
def walkforward_page():
    return render('walkforward.html', active='walkforward')


@app.route('/builder')
@page
def builder_page():
    return render('builder.html', active='builder')


@app.route('/data')
@page
def data_page():
    return render('data.html', active='data')


@app.route('/portfolio')
@page
def portfolio_page():
    return render('portfolio.html', active='portfolio')


@app.route('/alerts')
@page
def alerts_page():
    return render('alerts.html', active='alerts')


@app.route('/learn')
@page
def learn():
    return render('learn.html', active='learn', topic=request.args.get('topic', 'start'), costs=costs)


@app.route('/tutorial')
@app.route('/onboarding')
def old_pages():
    return redirect('/learn')


# ---------- API ----------

@app.route('/api/backtest', methods=['POST'])
@api
def api_backtest():
    result, hold = run_with_hold(body())
    return {'data': result, 'hold': hold}


@app.route('/api/compare', methods=['POST'])
@api
def api_compare():
    data = body()
    symbols = data.get('symbols')
    if not isinstance(symbols, list) or not 2 <= len(set(map(str, symbols))) <= 4:
        raise DataError('Choose between 2 and 4 different stocks.')
    results = []
    for symbol in dict.fromkeys(map(str, symbols)):
        result = engine.run(prices(symbol), *period(data), data.get('capital', 100_000),
                            data.get('strategy', 'ma_crossover'), data.get('params'))
        result.pop('orders')
        results.append({'symbol': symbol, 'name': (get_stock(symbol) or {}).get('name', 'Your uploaded prices'), **result})
    return {'results': sorted(results, key=lambda r: r['sharpe_ratio'], reverse=True)}


@app.route('/api/optimize', methods=['POST'])
@api
def api_optimize():
    data = body()
    return {'data': optimize.optimise(prices(data.get('symbol')), *period(data), data.get('capital', 100_000),
                                      data.get('strategy', 'ma_crossover'))}


@app.route('/api/walkforward', methods=['POST'])
@api
def api_walkforward():
    data = body()
    return {'data': optimize.walk_forward(prices(data.get('symbol')), *period(data), data.get('capital', 100_000),
                                          data.get('strategy', 'ma_crossover'))}


@app.route('/api/export/<kind>', methods=['POST'])
@api
def api_export(kind):
    data = body()
    result, hold = run_with_hold(data)
    symbol = str(data.get('symbol')).upper()
    if kind == 'pdf':
        source = 'Uploaded prices.' if symbol.startswith(UPLOAD_PREFIX) else 'Simulated prices, not real NEPSE data.'
        content = report.build(symbol, result, hold, f"{result['dates'][0]} to {result['dates'][-1]}", source)
        return send_file(io.BytesIO(content), 'application/pdf', as_attachment=True, download_name=f'{symbol}-report.pdf')
    if kind == 'csv':
        text = io.StringIO()
        writer = csv.DictWriter(text, ['date', 'action', 'shares', 'price', 'fees', 'tax', 'profit'])
        writer.writeheader()
        writer.writerows(result['orders'])
        return send_file(io.BytesIO(text.getvalue().encode()), 'text/csv', as_attachment=True,
                         download_name=f'{symbol}-trades.csv')
    raise DataError('Unknown export type.')


@app.route('/api/data', methods=['GET', 'POST', 'DELETE'])
@api
def api_data():
    store, reply = uploads(), {}
    if request.method == 'POST':
        file = request.files.get('file')
        if not file:
            raise DataError('Choose a CSV file first.')
        reply['saved'] = store.save(request.form.get('name', ''), file.read())
    if request.method == 'DELETE':
        store.delete(str(body().get('symbol', '')))
    files = []
    for symbol in store.list():
        df = store.load(symbol)
        files.append({'symbol': symbol, 'rows': len(df), 'start': str(df.index[0].date()), 'end': str(df.index[-1].date())})
    return {**reply, 'files': files}


@app.route('/api/portfolio', methods=['GET', 'POST'])
@api
def api_portfolio():
    store = Portfolios(session['user'], latest_price)
    if request.method == 'POST':
        data = body()
        action, pid = data.get('action'), data.get('portfolio_id')
        if action == 'create':
            store.create(data.get('name'))
        elif action == 'delete':
            store.delete(pid)
        elif action == 'add':
            store.add(pid, str(data.get('symbol')), data.get('shares'), data.get('price'))
        elif action == 'remove':
            store.remove(pid, data.get('holding_id'))
        else:
            raise DataError('Unknown action.')
    return {'portfolios': store.all()}


@app.route('/api/price/<symbol>')
@api
def api_price(symbol):
    return {'price': round(latest_price(symbol), 2)}


@app.route('/api/alerts', methods=['GET', 'POST', 'DELETE'])
@api
def api_alerts():
    store = Alerts(session['user'], prices)
    if request.method == 'POST':
        data = body()
        store.create(str(data.get('symbol')), data.get('strategy'), data.get('side', 'both'))
    elif request.method == 'DELETE':
        store.delete(body().get('id'))
    return {'alerts': store.check()}


@app.route('/api/stocks')
def api_stocks():
    if request.args.get('search'):
        return jsonify(search_stocks(request.args['search']))
    return jsonify(get_stocks_by_sector(request.args.get('sector')))


if __name__ == '__main__':
    port = int(os.environ.get('PORT', '8080'))
    print(f'NEPSE QuantFlow: http://localhost:{port}')
    if os.environ.get('FLASK_DEBUG') == '1':
        # The debugger lets anyone who can connect run code, so only this computer may.
        app.run(debug=True, host='127.0.0.1', port=port)
    else:
        from waitress import serve
        serve(app, host='0.0.0.0', port=port, threads=4)
