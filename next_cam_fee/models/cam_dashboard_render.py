# -*- coding: utf-8 -*-
"""HTML/SVG rendering of the CAM director dashboard.

Pure Python on plain dicts (no ORM) so the layout can be previewed and
tested without a database; next_cam_dashboard.py gathers the figures."""
from html import escape

NAVY, BLUE, LIGHT, ORANGE = '#1E3A6E', '#4472C4', '#B4C7E7', '#E97132'
GOOD, WARN, BAD, INK, QUIET, RULE = '#1B7F4B', '#B26A00', '#C00000', '#1F2937', '#6B7280', '#E5E7EB'
AGE_COLORS = ['#9BC59D', '#F2C14E', '#F29E4C', '#E4572E', '#9E1B1B']


def money(v, sym='$', blank=False):
    v = v or 0.0
    if blank and abs(v) < 0.005:
        return '&ndash;'
    txt = '{:,.2f}'.format(abs(v))
    return '(%s%s)' % (sym, txt) if v < 0 else '%s%s' % (sym, txt)


def short(v, sym='$'):
    v = v or 0.0
    a = abs(v)
    txt = ('%.1fM' % (a / 1e6)) if a >= 1e6 else (('%.1fk' % (a / 1e3)) if a >= 1e4 else '{:,.0f}'.format(a))
    return ('-' if v < 0 else '') + sym + txt


def pct(v):
    return '&ndash;' if v is None else '%.0f%%' % (v * 100)


def _e(s):
    return escape(str(s if s is not None else ''))


def _card(title, body, sub='', extra_style=''):
    sub_html = '<div style="color:%s;font-size:12px;margin-top:2px;">%s</div>' % (QUIET, sub) if sub else ''
    return ('<div style="background:#fff;border:1px solid %s;border-radius:10px;padding:16px 18px;%s">'
            '<div style="font-size:14px;font-weight:700;color:%s;">%s</div>%s'
            '<div style="margin-top:12px;">%s</div></div>') % (RULE, extra_style, INK, title, sub_html, body)


def _kpi(label, value, note='', color=INK, note_color=QUIET, accent=None):
    bar = 'border-top:3px solid %s;' % accent if accent else ''
    return ('<div style="flex:1 1 170px;background:#fff;border:1px solid %s;border-radius:10px;padding:14px 16px;%s">'
            '<div style="font-size:11.5px;letter-spacing:.4px;text-transform:uppercase;color:%s;">%s</div>'
            '<div style="font-size:24px;font-weight:700;color:%s;margin-top:6px;white-space:nowrap;">%s</div>'
            '<div style="font-size:12px;color:%s;margin-top:4px;min-height:16px;">%s</div></div>') % (
        RULE, bar, QUIET, _e(label), color, value, note_color, note)


def _bar(rate, width=110):
    rate = max(0.0, min(rate or 0.0, 1.5))
    color = GOOD if rate >= 0.9 else (WARN if rate >= 0.6 else BAD)
    return ('<div style="display:flex;align-items:center;gap:8px;justify-content:flex-end;">'
            '<div style="width:%dpx;height:8px;background:#EEF2F7;border-radius:4px;overflow:hidden;">'
            '<div style="width:%d%%;height:8px;background:%s;"></div></div>'
            '<span style="min-width:38px;text-align:right;font-weight:600;color:%s;">%s</span></div>') % (
        width, min(rate, 1.0) * 100, color, color, pct(rate))


def _nice_max(v):
    if v <= 0:
        return 1.0
    import math
    exp = 10 ** math.floor(math.log10(v))
    for m in (1, 1.2, 1.5, 2, 2.5, 3, 4, 5, 6, 8, 10):
        if m * exp >= v:
            return m * exp
    return 10 * exp


def trend_svg(points, sym='$'):
    """Grouped bars expected vs received (total) per month, line = expenses."""
    if not points:
        return '<div style="color:%s;">No CAM periods yet.</div>' % QUIET
    W, H, left, right, top, bottom = 760, 250, 56, 16, 16, 36
    pw, ph = W - left - right, H - top - bottom
    vmax = _nice_max(max(max(p['expected'], p['received'], p['expenses']) for p in points))
    n = len(points)
    slot = pw / n
    bw = min(22, slot * 0.32)
    y = lambda v: top + ph - (v / vmax) * ph
    parts = ['<svg viewBox="0 0 %d %d" width="100%%" style="max-width:100%%;font-family:Arial,sans-serif;" '
             'role="img" aria-label="CAM expected, received and expenses by month">' % (W, H)]
    for i in range(5):
        v = vmax * i / 4
        yy = y(v)
        parts.append('<line x1="%d" x2="%d" y1="%.1f" y2="%.1f" stroke="%s"/>' % (left, W - right, yy, yy, RULE))
        parts.append('<text x="%d" y="%.1f" font-size="11" fill="%s" text-anchor="end">%s</text>' % (
            left - 6, yy + 4, QUIET, short(v, sym)))
    line_pts = []
    for i, p in enumerate(points):
        cx = left + slot * i + slot / 2
        for k, (val, col) in enumerate(((p['expected'], LIGHT), (p['received'], BLUE))):
            x = cx - bw - 1 + k * (bw + 2)
            parts.append('<rect x="%.1f" y="%.1f" width="%.1f" height="%.1f" rx="2" fill="%s"><title>%s %s: %s</title></rect>' % (
                x, y(val), bw, max(0.0, top + ph - y(val)), col, _e(p['label']),
                'expected' if k == 0 else 'received', money(val, sym)))
        line_pts.append((cx, y(p['expenses'])))
        parts.append('<text x="%.1f" y="%d" font-size="11" fill="%s" text-anchor="middle">%s</text>' % (
            cx, H - 14, INK if i == n - 1 else QUIET, _e(p['label'])))
    if len(line_pts) > 1:
        parts.append('<polyline fill="none" stroke="%s" stroke-width="2.2" points="%s"/>' % (
            ORANGE, ' '.join('%.1f,%.1f' % xy for xy in line_pts)))
    for (cx, cy), p in zip(line_pts, points):
        parts.append('<circle cx="%.1f" cy="%.1f" r="3.5" fill="#fff" stroke="%s" stroke-width="2">'
                     '<title>%s expenses: %s</title></circle>' % (cx, cy, ORANGE, _e(p['label']), money(p['expenses'], sym)))
    parts.append('</svg>')
    legend = ('<div style="display:flex;gap:18px;font-size:12px;color:%s;margin-top:4px;">'
              '<span><span style="display:inline-block;width:10px;height:10px;background:%s;border-radius:2px;"></span> Expected</span>'
              '<span><span style="display:inline-block;width:10px;height:10px;background:%s;border-radius:2px;"></span> Received (all CAM receipts)</span>'
              '<span><span style="display:inline-block;width:14px;height:3px;background:%s;vertical-align:middle;"></span> Expenses</span></div>') % (
        QUIET, LIGHT, BLUE, ORANGE)
    return ''.join(parts) + legend


def ageing_block(rows, labels, sym='$'):
    if not rows:
        return '<div style="color:%s;">Nothing owing.</div>' % QUIET
    total_max = max(sum(r['buckets']) for r in rows) or 1.0
    out = []
    for r in rows:
        total = sum(r['buckets'])
        segs = ''.join(
            '<div title="%s: %s" style="width:%.2f%%;background:%s;height:18px;"></div>' % (
                _e(labels[i]), money(v, sym), v / total_max * 100, AGE_COLORS[i])
            for i, v in enumerate(r['buckets']) if v > 0.005)
        out.append('<div style="display:grid;grid-template-columns:130px 1fr 96px;align-items:center;gap:10px;margin:7px 0;">'
                   '<div style="font-weight:600;color:%s;font-size:13px;">%s</div>'
                   '<div style="display:flex;background:#F3F4F6;border-radius:4px;overflow:hidden;">%s</div>'
                   '<div style="text-align:right;font-weight:700;color:%s;font-size:13px;">%s</div></div>' % (
                       INK, _e(r['name']), segs, BAD if total > 0.005 else GOOD, money(total, sym)))
    legend = ''.join('<span style="white-space:nowrap;"><span style="display:inline-block;width:10px;height:10px;'
                     'background:%s;border-radius:2px;"></span> %s</span>' % (AGE_COLORS[i], _e(l))
                     for i, l in enumerate(labels))
    return ''.join(out) + '<div style="display:flex;flex-wrap:wrap;gap:14px;font-size:12px;color:%s;margin-top:10px;">%s</div>' % (
        QUIET, legend)


def hbars(items, sym, value_key='value', width_label=180):
    if not items:
        return '<div style="color:%s;">No expenses recorded for the month.</div>' % QUIET
    vmax = max(i[value_key] for i in items) or 1.0
    rows = []
    for it in items:
        rows.append('<div style="display:grid;grid-template-columns:%dpx 1fr 110px;align-items:center;gap:10px;margin:6px 0;font-size:12.5px;">'
                    '<div style="color:%s;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;" title="%s">%s</div>'
                    '<div style="background:#F3F4F6;border-radius:4px;"><div style="width:%.1f%%;height:12px;background:%s;border-radius:4px;"></div></div>'
                    '<div style="text-align:right;color:%s;">%s</div></div>' % (
                        width_label, INK, _e(it['label']), _e(it['label']), it[value_key] / vmax * 100,
                        it.get('color', BLUE), INK, money(it[value_key], sym)))
    return ''.join(rows)


def _table(headers, rows, aligns, foot=None):
    th = ''.join('<th style="text-align:%s;padding:8px 10px;font-size:11.5px;text-transform:uppercase;letter-spacing:.3px;'
                 'color:%s;border-bottom:2px solid %s;white-space:nowrap;">%s</th>' % (a, QUIET, RULE, h)
                 for h, a in zip(headers, aligns))
    body = ''.join('<tr>%s</tr>' % ''.join(
        '<td style="text-align:%s;padding:8px 10px;border-bottom:1px solid #F1F3F5;font-size:13px;color:%s;">%s</td>' % (
            a, INK, c) for c, a in zip(r, aligns)) for r in rows)
    tfoot = ''
    if foot:
        tfoot = '<tr>%s</tr>' % ''.join(
            '<td style="text-align:%s;padding:9px 10px;font-weight:700;border-top:2px solid %s;background:#F8FAFC;font-size:13px;">%s</td>' % (
                a, RULE, c) for c, a in zip(foot, aligns))
    return '<div style="overflow-x:auto;"><table style="width:100%%;border-collapse:collapse;">' \
           '<thead><tr>%s</tr></thead><tbody>%s%s</tbody></table></div>' % (th, body, tfoot)


def _link(text, url):
    return '<a href="%s" style="color:%s;text-decoration:none;font-weight:600;">%s</a>' % (_e(url), BLUE, text) if url else text


def render_dashboard(d):
    sym = d['sym']
    k = d['kpis']
    signed = lambda v: '<span style="color:%s;font-weight:700;">%s</span>' % (BAD if v < -0.005 else GOOD, money(v, sym))

    # --- header
    head = ('<div style="background:linear-gradient(90deg,#111827 0%%,#2B4C86 60%%,%s 100%%);color:#fff;border-radius:12px;'
            'padding:20px 24px;display:flex;justify-content:space-between;align-items:flex-end;flex-wrap:wrap;gap:12px;">'
            '<div><div style="font-size:12px;letter-spacing:1px;opacity:.75;text-transform:uppercase;">CAM Fees &middot; Director dashboard</div>'
            '<div style="font-size:26px;font-weight:600;margin-top:4px;">%s</div>'
            '<div style="font-size:13px;opacity:.85;margin-top:4px;">%s</div></div>'
            '<div style="text-align:right;font-size:12.5px;opacity:.9;line-height:1.6;">%s</div></div>') % (
        NAVY, _e(d['scope']), _e(d['month_label']), d['header_right'])

    # --- KPI tiles
    delta = ''
    if k.get('prev_collection_rate') is not None and k.get('collection_rate') is not None:
        diff = (k['collection_rate'] - k['prev_collection_rate']) * 100
        delta = '<span style="color:%s;">%s%.0f pts</span> vs %s' % (
            GOOD if diff >= 0 else BAD, '&#9650; ' if diff >= 0 else '&#9660; ', abs(diff), _e(d.get('prev_label', 'last month')))
    rate = k['collection_rate'] or 0
    tiles = ''.join([
        _kpi('Expected this month', money(k['expected'], sym), '%d billable units' % k['units'], accent=LIGHT),
        _kpi('Collected this month', money(k['received_total'], sym),
             'Month %s &middot; arrears %s &middot; advance %s' % (short(k['received_month'], sym), short(k['arrears_received'], sym), short(k['advance_received'], sym)),
             accent=BLUE),
        _kpi('Collection rate', pct(k['collection_rate']), delta or 'Fee for the month received &divide; expected',
             color=GOOD if rate >= 0.9 else (WARN if rate >= 0.6 else BAD), accent=GOOD if rate >= 0.9 else (WARN if rate >= 0.6 else BAD)),
        _kpi('Surplus / (deficit)', money(k['surplus_month'], sym), 'On all receipts: %s' % money(k['surplus_total'], sym),
             color=BAD if k['surplus_month'] < -0.005 else GOOD, accent=BAD if k['surplus_month'] < -0.005 else GOOD),
        _kpi('Expenses this month', money(k['expenses'], sym), '%s at %s' % (_e(d['local_total_label']), _e(d['rate_label'])), accent=ORANGE),
        _kpi('Owing at month end', money(k['owing_end'], sym), '%d of %d units in arrears' % (k['units_owing'], k['units']),
             color=BAD if k['owing_end'] > 0.005 else GOOD, accent=BAD if k['owing_end'] > 0.005 else GOOD),
        _kpi('Paid in advance (credit)', money(k['credit_held'], sym), 'Held for future months', accent=LIGHT),
        _kpi('Waived this month', money(k['waived'], sym), 'Approved waivers dated in the month', accent=LIGHT),
    ])
    tiles = '<div style="display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:12px;margin-top:16px;">%s</div>' % tiles

    # --- property comparison
    prow, aligns = [], ['left'] + ['right'] * 9
    for p in d['properties']:
        prow.append([
            _link(_e(p['name']), p.get('url')), str(p['units']), money(p['expected'], sym), money(p['received_month'], sym),
            money(p['received_total'], sym), _bar(p['collection_rate']), money(p['expenses'], sym, blank=True),
            signed(p['surplus_month']), '<span style="color:%s;font-weight:600;">%s</span>' % (
                BAD if p['owing_end'] > 0.005 else GOOD, money(p['owing_end'], sym)),
            '%d / %d' % (p['units_owing'], p['units'])])
    foot = None
    if len(d['properties']) > 1:
        foot = ['Portfolio', str(k['units']), money(k['expected'], sym), money(k['received_month'], sym),
                money(k['received_total'], sym), _bar(k['collection_rate']), money(k['expenses'], sym),
                signed(k['surplus_month']), money(k['owing_end'], sym), '%d / %d' % (k['units_owing'], k['units'])]
    comparison = _card('Property performance &middot; %s' % _e(d['month_label']), _table(
        ['Property', 'Units', 'Expected', 'For the month', 'All receipts', 'Collection', 'Expenses', 'Surplus', 'Owing', 'Units owing'],
        prow, aligns, foot), 'Collection = fee for the month received &divide; expected. Surplus = fee for the month received &minus; expenses.')

    # --- alerts
    level_color = {'bad': BAD, 'warn': WARN, 'ok': GOOD, 'info': BLUE}
    alerts = ''.join(
        '<div style="display:flex;gap:10px;align-items:flex-start;padding:9px 0;border-bottom:1px solid #F1F3F5;font-size:13px;">'
        '<span style="flex:0 0 8px;height:8px;margin-top:5px;border-radius:50%%;background:%s;"></span>'
        '<div style="flex:1;color:%s;">%s</div></div>' % (level_color.get(a['level'], QUIET), INK, _link(a['text'], a.get('url')))
        for a in d['alerts']) or '<div style="color:%s;">Nothing needs attention.</div>' % GOOD

    # --- debtors
    drows = [[_e(r['unit']), _e(r['property']), _e(r['owner']), '<b style="color:%s;">%s</b>' % (BAD, money(r['owing'], sym)),
              '%.1f' % r['months'], _e(r['last_paid'] or 'never'), '<span style="color:%s;font-size:12px;">%s</span>' % (QUIET, _e(r['comment']))]
             for r in d['debtors']]
    debtors = _table(['Unit', 'Property', 'Homeowner', 'Owing', 'Months', 'Last paid', 'Latest comment'], drows,
                     ['left', 'left', 'left', 'right', 'right', 'left', 'left']) if drows else \
        '<div style="color:%s;">No unit owes CAM fees.</div>' % GOOD

    # --- receipts
    rrows = [[_e(r['date']), _e(r['unit']), _e(r['property']), _e(r['owner']), money(r['amount'], sym),
              '<span style="color:%s;font-size:12px;">%s</span>' % (QUIET, r['split'])] for r in d['receipts']]
    receipts = _table(['Date', 'Unit', 'Property', 'Homeowner', 'Amount', 'Applied to'], rrows,
                      ['left', 'left', 'left', 'left', 'right', 'left']) if rrows else \
        '<div style="color:%s;">No receipts posted this month yet.</div>' % QUIET

    two = lambda a, b: '<div style="display:grid;grid-template-columns:minmax(0,3fr) minmax(0,2fr);gap:16px;margin-top:16px;">%s%s</div>' % (a, b)
    two_even = lambda a, b: '<div style="display:grid;grid-template-columns:minmax(0,1fr) minmax(0,1fr);gap:16px;margin-top:16px;">%s%s</div>' % (a, b)
    body = [
        head, tiles,
        '<div style="margin-top:16px;">%s</div>' % comparison,
        two(_card('Collections vs expenses, last %d months' % len(d['trend']), trend_svg(d['trend'], sym),
                  'Bars: expected and received CAM per month. Line: expenses counted against CAM.'),
            _card('Needs attention', alerts)),
        two_even(_card('Arrears by age', ageing_block(d['ageing'], d['ageing_labels'], sym),
                       'What units owe at month end, by how many months of fees it represents.'),
                 _card('Where the money went &middot; %s' % _e(d['month_label']), hbars(d['expense_cats'], sym),
                       'Expenses counted against CAM, in %s at the month\'s rate.' % _e(d['ccy_name']))),
        '<div style="margin-top:16px;">%s</div>' % _card('Largest balances owing', debtors,
                                                        'Top %d units by amount owing at month end.' % len(d['debtors'])),
        '<div style="margin-top:16px;">%s</div>' % _card('Latest receipts', receipts),
        '<div style="color:%s;font-size:11.5px;margin-top:14px;text-align:right;">%s</div>' % (QUIET, _e(d['footer'])),
    ]
    return '<div style="font-family:-apple-system,\'Segoe UI\',Roboto,Arial,sans-serif;background:#F4F6FA;padding:18px;border-radius:12px;">%s</div>' % ''.join(body)
