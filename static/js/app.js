// Shared helpers for every app page.
const $ = (selector, root = document) => root.querySelector(selector);
const $$ = (selector, root = document) => [...root.querySelectorAll(selector)];
const esc = value => String(value ?? '').replace(/[&<>"']/g, c => `&#${c.charCodeAt(0)};`);
const npr = value => 'NPR ' + Math.round(value).toLocaleString('en-IN');
const price = value => Number(value).toLocaleString('en-IN', { minimumFractionDigits: 2, maximumFractionDigits: 2 });
const pct = value => value == null ? 'n/a' : `${value > 0 ? '+' : ''}${Number(value).toFixed(1)}%`;
const fixed = (value, digits = 2) => value == null ? 'n/a' : Number(value).toFixed(digits);
const tone = value => value > 0 ? 'up' : value < 0 ? 'down' : '';
const figures = items => `<dl class="figures">${items.map(([name, value, note, cls]) =>
  `<div><dt>${name}</dt><dd class="${cls || ''}">${value}</dd>${note ? `<small>${note}</small>` : ''}</div>`).join('')}</dl>`;

function message(text, good = false) {
  const box = $('#message');
  box.hidden = !text;
  box.textContent = text || '';
  box.classList.toggle('good', good);
  if (text) box.scrollIntoView({ block: 'nearest' });
}

async function call(url, data, method) {
  const isForm = data instanceof FormData;
  let response;
  try {
    response = await fetch(url, {
      method: method || (data ? 'POST' : 'GET'),
      headers: data && !isForm ? { 'Content-Type': 'application/json' } : {},
      body: data ? (isForm ? data : JSON.stringify(data)) : undefined,
    });
  } catch {
    throw new Error('Could not reach the server. Check your connection and try again.');
  }
  if (response.ok && !response.headers.get('Content-Type').includes('json')) return response.blob();
  const json = await response.json().catch(() => ({ error: 'The server sent an unexpected reply. Please try again.' }));
  if (!json.ok) throw new Error(json.error);
  return json;
}

// Runs a task with the button disabled and the old results dimmed, showing any error on the page.
async function work(button, task) {
  const label = button?.textContent, results = $('#results');
  message('');
  if (button) { button.disabled = true; button.textContent = 'Working…'; }
  results?.classList.add('busy');
  try { await task(); } catch (error) { message(error.message); } finally {
    if (button) { button.disabled = false; button.textContent = label; }
    results?.classList.remove('busy');
  }
}

// Reads the shared form: stock, dates, capital, strategy and that strategy's own settings.
function settings() {
  const strategy = $('#strategy')?.value, params = {};
  $$(`[data-for="${strategy}"] input`).forEach(input => { params[input.name] = input.value; });
  return { symbol: $('#symbol')?.value, strategy, params, start_date: $('#start').value, end_date: $('#end').value, capital: $('#capital').value };
}

function showParams() {
  $$('[data-for]').forEach(field => { field.hidden = field.dataset.for !== $('#strategy').value; });
}
if ($('#strategy')) { $('#strategy').addEventListener('change', showParams); showParams(); }

// Opens a page with a stock already chosen, for example /dashboard?symbol=NTC
const wanted = new URLSearchParams(location.search).get('symbol');
if (wanted && $('#symbol') && $$('#symbol option').some(o => o.value === wanted)) $('#symbol').value = wanted;

const charts = {};
function lineChart(id, labels, lines, format = npr, fill = false) {
  charts[id]?.destroy();
  charts[id] = new Chart($('#' + id), {
    type: 'line',
    data: {
      labels,
      datasets: lines.map(([label, data, colour]) => ({
        label, data, borderColor: colour, backgroundColor: fill ? colour + '22' : colour, fill: fill ? 'origin' : false,
        borderWidth: 2, pointRadius: 0, pointHitRadius: 12, tension: 0,
      })),
    },
    options: {
      responsive: true, maintainAspectRatio: false, animation: false, interaction: { mode: 'index', intersect: false },
      plugins: {
        title: { display: lines.length > 1, text: '', weight: 500, font: { size: 1 }, padding: { top: 0, bottom: 8 } },
        legend: { display: lines.length > 1, align: 'start', labels: { boxWidth: 14, boxHeight: 3, color: '#0f172a', font: { family: 'Inter', size: 13 } } },
        tooltip: { callbacks: { label: item => ` ${item.dataset.label}: ${format(item.parsed.y)}` } },
      },
      scales: {
        x: { grid: { display: false }, ticks: { maxTicksLimit: 8, maxRotation: 0, color: '#52607a', callback(value) { return this.getLabelForValue(value).slice(0, 7); } } },
        y: { grid: { color: '#e8edf3' }, border: { display: false }, ticks: { maxTicksLimit: 6, color: '#52607a', callback: value => format(value) } },
      },
    },
  });
}

// The result block shared by the backtest page and the strategy builder.
function showResult(data, hold) {
  const diff = data.total_return - hold.total_return, range = data.sharpe_range;
  const isHold = data.strategy === hold.strategy;
  $('#finding').innerHTML = (isHold
    ? `Buying and holding returned <b>${pct(hold.total_return)}</b>.`
    : `${esc(data.strategy)} returned <b>${pct(data.total_return)}</b>, ${Math.abs(diff).toFixed(1)} points ${diff >= 0 ? 'more' : 'less'} than simply holding (${pct(hold.total_return)}).`)
    + (range ? ` Its Sharpe ratio could plausibly be anywhere from ${range[0]} to ${range[1]}, ${range[0] <= 0 ? 'so this result could be luck.' : 'so it is unlikely to be pure luck on this data.'}` : '');
  $('#figures').innerHTML = figures([
    ['Final value', npr(data.final_equity), `from ${npr(data.initial_capital)}`],
    ['Yearly return', pct(data.cagr), `holding: ${pct(hold.cagr)}`, tone(data.cagr)],
    ['Sharpe ratio', fixed(data.sharpe_ratio), `holding: ${fixed(hold.sharpe_ratio)}`],
    ['Worst drop', pct(data.max_drawdown), `holding: ${pct(hold.max_drawdown)}`, 'down'],
    ['Trades won', data.win_rate == null ? 'n/a' : `${data.win_rate}%`, `of ${data.closed_trades} closed trades`],
    ['Fees and tax', npr(data.total_fees + data.total_tax), `${npr(data.total_fees)} fees, ${npr(data.total_tax)} tax`],
    ['Time invested', `${data.exposure}%`, 'of trading days'],
    ['Volatility', `${fixed(data.volatility, 1)}%`, 'a year'],
  ]);
  $('#results').hidden = false;
  lineChart('equity', data.dates, isHold ? [['Buy and hold', data.equity, '#dc2626']] : [[data.strategy, data.equity, '#dc2626'], ['Buy and hold', hold.equity, '#64748b']]);
  lineChart('falls', data.dates, [['Below peak', data.drawdown, '#dc2626']], v => v.toFixed(0) + '%', true);
  $('#orders').innerHTML = data.orders.map(o => `<tr><td>${o.date}</td><td><span class="tag ${o.action}">${o.action}</span></td>
    <td class="num">${o.shares.toLocaleString('en-IN')}</td><td class="num">${price(o.price)}</td><td class="num">${price(o.fees)}</td>
    <td class="num">${o.action === 'SELL' ? price(o.tax) : ''}</td><td class="num ${tone(o.profit)}">${o.profit == null ? '' : price(o.profit)}</td></tr>`).join('')
    || '<tr><td colspan="7">This strategy never traded in that period.</td></tr>';
}

async function download(kind, data) {
  const blob = await call('/api/export/' + kind, data);
  const link = document.createElement('a');
  link.href = URL.createObjectURL(blob);
  link.download = `${data.symbol}-${kind === 'pdf' ? 'report.pdf' : 'trades.csv'}`;
  link.click();
  setTimeout(() => URL.revokeObjectURL(link.href), 1000);
}
