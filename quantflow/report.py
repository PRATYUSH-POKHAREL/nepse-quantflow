"""One-page PDF summary of a backtest."""

from fpdf import FPDF


def _text(value):
    return str(value).encode('latin-1', 'replace').decode('latin-1')


def build(symbol, result, hold, period, source):
    pdf = FPDF()
    pdf.add_page()
    line = {'new_x': 'LMARGIN', 'new_y': 'NEXT'}
    pdf.set_font('Helvetica', 'B', 20)
    pdf.cell(0, 12, 'NEPSE QuantFlow backtest', **line)
    pdf.set_font('Helvetica', '', 11)
    pdf.cell(0, 7, _text(f"{symbol}  |  {result['strategy']}  |  {period}"), **line)
    pdf.set_font('Helvetica', 'I', 9)
    pdf.cell(0, 7, _text(source + ' For learning only, not financial advice.'), **line)

    # Equity chart: strategy in red, buy and hold in grey
    left, top, width, height = 12, 46, 186, 70
    values = result['equity'] + hold['equity']
    low, high = min(values), max(values)
    pdf.set_draw_color(210)
    pdf.rect(left, top, width, height)
    for curve, colour in ((hold['equity'], (148, 163, 184)), (result['equity'], (220, 38, 38))):
        pdf.set_draw_color(*colour)
        pdf.set_line_width(0.5)
        n = len(curve)
        pdf.polyline([(left + i / max(n - 1, 1) * width, top + height - 3 - (v - low) / ((high - low) or 1) * (height - 6))
                      for i, v in enumerate(curve)])
    pdf.set_y(top + height + 2)
    pdf.set_font('Helvetica', '', 9)
    pdf.cell(0, 6, f'Red: strategy. Grey: buy and hold. Range NPR {low:,.0f} to {high:,.0f}.', **line)
    pdf.ln(4)

    rows = [('', 'Strategy', 'Buy and hold')]
    for name, key, unit in (('Total return', 'total_return', '%'), ('Yearly return', 'cagr', '%'),
                            ('Sharpe ratio', 'sharpe_ratio', ''), ('Worst drop', 'max_drawdown', '%'),
                            ('Closed trades', 'closed_trades', ''), ('Win rate', 'win_rate', '%'),
                            ('Fees paid (NPR)', 'total_fees', ''), ('Tax paid (NPR)', 'total_tax', '')):
        rows.append((name, *('-' if r[key] is None else f'{r[key]:,}{unit}' for r in (result, hold))))
    pdf.set_draw_color(220)
    pdf.set_line_width(0.2)
    for i, row in enumerate(rows):
        pdf.set_font('Helvetica', 'B' if i == 0 else '', 11)
        for j, value in enumerate(row):
            pdf.cell(62, 8, value, border='B', align='L' if j == 0 else 'R')
        pdf.ln()
    return bytes(pdf.output())
