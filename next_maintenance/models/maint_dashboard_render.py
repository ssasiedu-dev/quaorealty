# -*- coding: utf-8 -*-
"""HTML/SVG rendering of the maintenance dashboard (plain dicts in, HTML out)
so the layout can be previewed and tested without a database;
next_maintenance_dashboard.py gathers the figures."""
from html import escape

NAVY, BLUE, LIGHT, ORANGE = '#1E3A6E', '#4472C4', '#B4C7E7', '#E97132'
GOOD, WARN, BAD, INK, QUIET, RULE = '#1B7F4B', '#B26A00', '#C00000', '#1F2937', '#6B7280', '#E5E7EB'
STEP_COLORS = {'new': '#9CA3AF', 'assigned': '#7FA6D9', 'in_progress': BLUE, 'resolved': '#F2C14E'}
AGE_COLORS = ['#9BC59D', '#C9D86B', '#F2C14E', '#F29E4C', '#C0392B']


def _e(s):
    return escape(str(s if s is not None else ''))


def money(v, sym):
    v = v or 0.0
    txt = '{:,.2f}'.format(abs(v))
    return '(%s%s)' % (sym, txt) if v < 0 else '%s%s' % (sym, txt)


def _card(title, body, sub=''):
    sub_html = '<div style="color:%s;font-size:12px;margin-top:2px;">%s</div>' % (QUIET, sub) if sub else ''
    return ('<div style="background:#fff;border:1px solid %s;border-radius:10px;padding:16px 18px;min-width:0;">'
            '<div style="font-size:14px;font-weight:700;color:%s;">%s</div>%s<div style="margin-top:12px;">%s</div></div>') % (
        RULE, INK, title, sub_html, body)


def _kpi(label, value, note='', color=INK, accent=LIGHT, url=None):
    inner = ('<div style="font-size:11.5px;letter-spacing:.4px;text-transform:uppercase;color:%s;">%s</div>'
             '<div style="font-size:26px;font-weight:700;color:%s;margin-top:6px;white-space:nowrap;">%s</div>'
             '<div style="font-size:12px;color:%s;margin-top:4px;min-height:16px;">%s</div>') % (
        QUIET, _e(label), color, value, QUIET, note)
    box = ('<div style="background:#fff;border:1px solid %s;border-radius:10px;padding:14px 16px;border-top:3px solid %s;height:100%%;box-sizing:border-box;">%s</div>') % (
        RULE, accent, inner)
    return '<a href="%s" style="text-decoration:none;color:inherit;">%s</a>' % (_e(url), box) if url else box


def _link(text, url):
    return '<a href="%s" style="color:%s;text-decoration:none;font-weight:600;">%s</a>' % (_e(url), BLUE, text) if url else text


def _num(v, bad_if_positive=False, warn=False):
    if not v:
        return '<span style="color:#C4C9D0;">0</span>'
    color = BAD if bad_if_positive else (WARN if warn else INK)
    return '<span style="color:%s;font-weight:%s;">%s</span>' % (color, 700 if bad_if_positive or warn else 400, v)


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


def _legend(items):
    return '<div style="display:flex;flex-wrap:wrap;gap:14px;font-size:12px;color:%s;margin-top:8px;">%s</div>' % (
        QUIET, ''.join('<span style="white-space:nowrap;"><span style="display:inline-block;width:10px;height:10px;'
                       'background:%s;border-radius:2px;"></span> %s</span>' % (c, _e(l)) for l, c in items))


def stacked_rows(rows, labels, colors, fmt=str, label_width=130):
    """One horizontal stacked bar per row; rows = [{'name', 'values': [...]}]."""
    if not rows:
        return '<div style="color:%s;">Nothing to show.</div>' % GOOD
    vmax = max(sum(r['values']) for r in rows) or 1
    out = []
    for r in rows:
        total = sum(r['values'])
        segs = ''.join('<div title="%s: %s" style="width:%.2f%%;background:%s;height:18px;"></div>' % (
            _e(labels[i]), fmt(v), v / vmax * 100, colors[i]) for i, v in enumerate(r['values']) if v)
        out.append('<div style="display:grid;grid-template-columns:%dpx 1fr 60px;align-items:center;gap:10px;margin:7px 0;">'
                   '<div style="font-weight:600;color:%s;font-size:13px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;">%s</div>'
                   '<div style="display:flex;background:#F3F4F6;border-radius:4px;overflow:hidden;min-height:18px;">%s</div>'
                   '<div style="text-align:right;font-weight:700;color:%s;font-size:13px;">%s</div></div>' % (
                       label_width, INK, _e(r['name']), segs, INK, fmt(total)))
    return ''.join(out) + _legend(list(zip(labels, colors)))


def hbars(items, fmt, color=BLUE, label_width=170):
    if not items:
        return '<div style="color:%s;">Nothing recorded.</div>' % QUIET
    vmax = max(i['value'] for i in items) or 1
    return ''.join(
        '<div style="display:grid;grid-template-columns:%dpx 1fr 84px;align-items:center;gap:10px;margin:6px 0;font-size:12.5px;">'
        '<div style="color:%s;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;" title="%s">%s</div>'
        '<div style="background:#F3F4F6;border-radius:4px;"><div style="width:%.1f%%;height:12px;background:%s;border-radius:4px;"></div></div>'
        '<div style="text-align:right;color:%s;white-space:nowrap;">%s</div></div>' % (
            label_width, INK, _e(i['label']), _e(i['label']), i['value'] / vmax * 100, i.get('color', color), INK, fmt(i['value']))
        for i in items)


def flow_svg(weeks):
    """Weekly opened vs closed bars + open backlog line."""
    if not weeks:
        return '<div style="color:%s;">No tickets yet.</div>' % QUIET
    W, H, left, right, top, bottom = 760, 240, 40, 40, 14, 34
    pw, ph = W - left - right, H - top - bottom
    vmax = max(max(w['opened'], w['closed']) for w in weeks) or 1
    vmax = max(4, int(vmax * 1.2 + 0.999))
    bmax = max(w['backlog'] for w in weeks) or 1
    bmax = max(4, int(bmax * 1.2 + 0.999))
    n = len(weeks)
    slot = pw / n
    bw = min(16, slot * 0.3)
    y = lambda v: top + ph - v / vmax * ph
    yb = lambda v: top + ph - v / bmax * ph
    p = ['<svg viewBox="0 0 %d %d" width="100%%" style="font-family:Arial,sans-serif;" role="img" '
         'aria-label="Tickets opened and closed per week">' % (W, H)]
    for i in range(5):
        v = vmax * i / 4
        p.append('<line x1="%d" x2="%d" y1="%.1f" y2="%.1f" stroke="%s"/>' % (left, W - right, y(v), y(v), RULE))
        p.append('<text x="%d" y="%.1f" font-size="11" fill="%s" text-anchor="end">%d</text>' % (left - 6, y(v) + 4, QUIET, round(v)))
        p.append('<text x="%d" y="%.1f" font-size="11" fill="%s">%d</text>' % (W - right + 6, yb(bmax * i / 4) + 4, ORANGE, round(bmax * i / 4)))
    pts = []
    for i, w in enumerate(weeks):
        cx = left + slot * i + slot / 2
        for k, (val, col, lbl) in enumerate(((w['opened'], LIGHT, 'opened'), (w['closed'], BLUE, 'closed'))):
            x = cx - bw - 1 + k * (bw + 2)
            p.append('<rect x="%.1f" y="%.1f" width="%.1f" height="%.1f" rx="2" fill="%s"><title>Week of %s: %d %s</title></rect>' % (
                x, y(val), bw, max(0, top + ph - y(val)), col, _e(w['label']), val, lbl))
        pts.append((cx, yb(w['backlog'])))
        if i % 2 == 0 or i == n - 1:
            p.append('<text x="%.1f" y="%d" font-size="10.5" fill="%s" text-anchor="middle">%s</text>' % (
                cx, H - 12, INK if i == n - 1 else QUIET, _e(w['label'])))
    p.append('<polyline fill="none" stroke="%s" stroke-width="2.2" points="%s"/>' % (ORANGE, ' '.join('%.1f,%.1f' % q for q in pts)))
    for (cx, cy), w in zip(pts, weeks):
        p.append('<circle cx="%.1f" cy="%.1f" r="3.2" fill="#fff" stroke="%s" stroke-width="2"><title>%d open at week end</title></circle>' % (
            cx, cy, ORANGE, w['backlog']))
    p.append('</svg>')
    return ''.join(p) + _legend([('Opened', LIGHT), ('Closed (verified)', BLUE), ('Open at week end (right scale)', ORANGE)])


def render_dashboard(d):
    sym, k = d['sym'], d['kpis']
    head = ('<div style="background:linear-gradient(90deg,#111827 0%%,#2B4C86 60%%,%s 100%%);color:#fff;border-radius:12px;'
            'padding:20px 24px;display:flex;justify-content:space-between;align-items:flex-end;flex-wrap:wrap;gap:12px;">'
            '<div><div style="font-size:12px;letter-spacing:1px;opacity:.75;text-transform:uppercase;">Maintenance &middot; Operations dashboard</div>'
            '<div style="font-size:26px;font-weight:600;margin-top:4px;">%s</div>'
            '<div style="font-size:13px;opacity:.85;margin-top:4px;">%s</div></div>'
            '<div style="text-align:right;font-size:12.5px;opacity:.9;line-height:1.6;">%s</div></div>') % (
        NAVY, _e(d['scope']), _e(d['period_label']), d['header_right'])

    late_share = (k['late'] / k['open']) if k['open'] else 0
    tiles = [
        _kpi('Open tickets', k['open'], '%s unassigned &middot; %s in progress' % (k['unassigned'], k['in_progress']),
             accent=BLUE, url=d['urls'].get('open')),
        _kpi('Late', k['late'], '%.0f%% of open tickets are past their scheduled date' % (late_share * 100) if k['open'] else 'Nothing open',
             color=BAD if k['late'] else GOOD, accent=BAD if k['late'] else GOOD, url=d['urls'].get('late')),
        _kpi('Awaiting verification', k['resolved'], 'Resolved, waiting for a supervisor', color=WARN if k['resolved'] else INK,
             accent='#F2C14E', url=d['urls'].get('resolved')),
        _kpi('Opened / closed', '%s / %s' % (k['opened'], k['closed']), 'In %s' % _e(d['period_short']), accent=LIGHT),
        _kpi('Average days to close', ('%.1f' % k['avg_close']) if k['avg_close'] is not None else '&ndash;',
             'Tickets verified in %s' % _e(d['period_short']), accent=LIGHT),
        _kpi('Equipment overdue', k['eq_overdue'], '%s more due within 14 days' % k['eq_due_soon'],
             color=BAD if k['eq_overdue'] else GOOD, accent=BAD if k['eq_overdue'] else GOOD, url=d['urls'].get('overdue_eq')),
        _kpi('Maintenance cost', money(k['cost'], sym), 'In %s &middot; penalties %s' % (_e(d['period_short']), money(k['penalties'], sym)),
             accent=ORANGE),
        _kpi('Rooms out of service', k['rooms_blocked'], '%s external job(s) open' % k['external'],
             color=WARN if k['rooms_blocked'] else INK, accent='#9CA3AF'),
    ]
    tiles_html = '<div style="display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:12px;margin-top:16px;">%s</div>' % ''.join(tiles)

    prow, aligns = [], ['left'] + ['right'] * 10
    for p in d['properties']:
        prow.append([_e(p['name']), _num(p['open']), _num(p['unassigned'], warn=True), _num(p['late'], bad_if_positive=True),
                     _num(p['resolved'], warn=True), _num(p['closed']),
                     ('%.1f' % p['avg_close']) if p['avg_close'] is not None else '&ndash;',
                     _num(p['rooms_blocked'], warn=True), _num(p['eq_overdue'], bad_if_positive=True), _num(p['eq_due_soon'], warn=True),
                     money(p['cost'], sym)])
    foot = None
    if len(d['properties']) > 1:
        foot = ['All properties', k['open'], k['unassigned'], k['late'], k['resolved'], k['closed'],
                ('%.1f' % k['avg_close']) if k['avg_close'] is not None else '&ndash;', k['rooms_blocked'],
                k['eq_overdue'], k['eq_due_soon'], money(k['cost'], sym)]
    comparison = _card('Property by property', _table(
        ['Property', 'Open', 'Unassigned', 'Late', 'To verify', 'Closed', 'Avg days', 'Rooms out', 'Equip. overdue', 'Due &le;14d', 'Cost'],
        prow, aligns, foot), 'Open, late and to-verify are as of now; closed, average days and cost are for %s.' % _e(d['period_short']))

    level_color = {'bad': BAD, 'warn': WARN, 'ok': GOOD, 'info': BLUE}
    alerts = ''.join(
        '<div style="display:flex;gap:10px;align-items:flex-start;padding:9px 0;border-bottom:1px solid #F1F3F5;font-size:13px;">'
        '<span style="flex:0 0 8px;height:8px;margin-top:5px;border-radius:50%%;background:%s;"></span>'
        '<div style="flex:1;color:%s;">%s</div></div>' % (level_color.get(a['level'], QUIET), INK, _link(a['text'], a.get('url')))
        for a in d['alerts'])

    step_labels = ['New', 'Assigned', 'In progress', 'Resolved']
    step_colors = [STEP_COLORS[s] for s in ('new', 'assigned', 'in_progress', 'resolved')]
    age_labels = ['0-2 days', '3-7 days', '8-14 days', '15-30 days', 'Over 30 days']

    eq_rows = [[_link(_e(e['name']), e.get('url')), _e(e['property']), _e(e['due']),
                '<span style="color:%s;font-weight:700;">%s</span>' % (BAD if e['days'] < 0 else WARN, e['days_label']),
                _e(e['ticket_state']), money(e['penalty'], sym) if e['penalty'] else '&ndash;', _e(e['supervisor'])]
               for e in d['equipment_watch']]
    eq_html = _table(['Equipment', 'Property', 'Due', 'Status', 'Service ticket', 'Penalty at risk', 'Supervisor'], eq_rows,
                     ['left', 'left', 'left', 'left', 'left', 'right', 'left']) if eq_rows else \
        '<div style="color:%s;">No equipment overdue or due within 14 days.</div>' % GOOD

    t_rows = [[_link(_e(t['name']), t.get('url')), _e(t['property']), _e(t['room']), _e(t['priority']), _e(t['officer']),
               _e(t['step']), '<span style="color:%s;font-weight:700;">%s</span>%s' % (
                   BAD if t['late'] else INK, t['days_open'],
                   ' <span style="background:#FDECEC;color:%s;font-size:11px;font-weight:700;padding:1px 6px;border-radius:8px;">LATE</span>' % BAD
                   if t['late'] else ''),
               _e(t['external'])] for t in d['oldest']]
    t_html = _table(['Ticket', 'Property', 'Room', 'Priority', 'Officer', 'Step', 'Days open', 'External'], t_rows,
                    ['left', 'left', 'left', 'left', 'left', 'left', 'right', 'left']) if t_rows else \
        '<div style="color:%s;">No open tickets.</div>' % GOOD

    off_rows = [[_e(o['name']), _num(o['assigned']), _num(o['in_progress']), _num(o['resolved'], warn=True),
                 _num(o['late'], bad_if_positive=True), _num(o['closed'])] for o in d['officers']]
    off_html = _table(['Officer', 'Assigned', 'In progress', 'To verify', 'Late', 'Closed'], off_rows,
                      ['left', 'right', 'right', 'right', 'right', 'right']) if off_rows else \
        '<div style="color:%s;">No tickets assigned.</div>' % QUIET

    rooms_html = _table(['Room', 'Property', 'Ticket', 'Days out'], [
        [_e(r['room']), _e(r['property']), _link(_e(r['ticket']), r.get('url')),
         '<span style="color:%s;font-weight:700;">%s</span>' % (BAD if r['days'] > 7 else INK, r['days'])] for r in d['rooms']],
        ['left', 'left', 'left', 'right']) if d['rooms'] else '<div style="color:%s;">No room is blocked for maintenance.</div>' % GOOD

    def grid(cols, *cells):
        return '<div style="display:grid;grid-template-columns:%s;gap:16px;margin-top:16px;align-items:start;">%s</div>' % (
            cols, ''.join(cells))

    def stack(*cards):
        return '<div style="display:flex;flex-direction:column;gap:16px;min-width:0;">%s</div>' % ''.join(cards)

    even = 'minmax(0,1fr) minmax(0,1fr)'
    body = [
        head, tiles_html,
        '<div style="margin-top:16px;">%s</div>' % comparison,
        grid('minmax(0,3fr) minmax(0,2fr)',
             stack(_card('Tickets opened and closed, last 12 weeks', flow_svg(d['weeks']),
                         'When the orange line rises, work is arriving faster than it is closed.'),
                   _card('Open work by step', stacked_rows(d['steps'], step_labels, step_colors),
                         'Where open tickets are waiting, per property.')),
             _card('Needs attention', alerts)),
        grid(even, _card('Open work by age', stacked_rows(d['ages'], age_labels, AGE_COLORS),
                         'How long open tickets have been waiting, per property.'),
             _card('Team workload', off_html, 'Open tickets per officer now; closed in %s.' % _e(d['period_short']))),
        '<div style="margin-top:16px;">%s</div>' % _card('Equipment watch list', eq_html,
                                                        'Overdue, or due for preventive service within 14 days.'),
        '<div style="margin-top:16px;">%s</div>' % _card('Oldest open tickets', t_html, 'The 10 tickets waiting longest.'),
        grid(even, _card('Rooms out of service', rooms_html, 'Rooms blocked for maintenance right now.'),
             _card('Replacement candidates', d['replacement_html'], 'Upkeep has reached 70% of the purchase cost.')),
        grid('repeat(3,minmax(0,1fr))',
             _card('Where the money went', hbars(d['cost_types'], lambda v: money(v, sym), label_width=130),
                   'Maintenance cost logged in %s, by type.' % _e(d['period_short'])),
             _card('Costliest equipment', hbars(d['cost_equipment'], lambda v: money(v, sym), color=ORANGE, label_width=150),
                   'Cost in %s; &#9888; = replacement recommended.' % _e(d['period_short'])),
             _card('Who reports problems', hbars(d['sources'], str, color='#7FA6D9', label_width=150),
                   'Tickets opened in %s, by who raised them.' % _e(d['period_short']))),
        '<div style="color:%s;font-size:11.5px;margin-top:14px;text-align:right;">%s</div>' % (QUIET, _e(d['footer'])),
    ]
    return '<div style="font-family:-apple-system,\'Segoe UI\',Roboto,Arial,sans-serif;background:#F4F6FA;padding:18px;border-radius:12px;">%s</div>' % ''.join(body)


def replacement_table(rows, sym):
    if not rows:
        return '<div style="color:%s;">No equipment has reached the replacement threshold.</div>' % GOOD
    return _table(['Equipment', 'Property', 'Bought for', 'Upkeep', 'Ratio'], [
        [_link(_e(r['name']), r.get('url')), _e(r['property']), money(r['cost'], sym), money(r['upkeep'], sym),
         '<b style="color:%s;">%.0f%%</b>' % (BAD, r['ratio'] * 100)] for r in rows],
        ['left', 'left', 'right', 'right', 'right'])
