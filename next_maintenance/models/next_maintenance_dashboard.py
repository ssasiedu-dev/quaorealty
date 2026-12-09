# -*- coding: utf-8 -*-
from datetime import date, timedelta

from dateutil.relativedelta import relativedelta

from odoo import _, api, fields, models

from .maint_dashboard_render import money, render_dashboard, replacement_table

REQ_ACTION = 'next_maintenance.action_next_maintenance_request'
EQ_ACTION = 'next_maintenance.action_next_equipment_dashboard'
AGE_LIMITS = [2, 7, 14, 30]
STEPS = ('new', 'assigned', 'in_progress', 'resolved')


def _url(xmlid, res_id=None):
    return '/odoo/action-%s%s' % (xmlid, '/%s' % res_id if res_id else '')


class NextMaintenanceDashboard(models.TransientModel):
    """One screen for what is going on in maintenance across the properties:
    open/late/to-verify work, each property side by side, the weekly flow
    of tickets, where work is stuck and for how long, equipment coming due,
    team workload, rooms out of service and what it is costing.
    Rendered server-side (maint_dashboard_render) into a read-only HTML
    field; changing the period or property recomputes it on the spot."""
    _name = 'next.maintenance.dashboard'
    _description = 'Maintenance Dashboard'

    period = fields.Selection([
        ('this_month', 'This month'),
        ('last_month', 'Last month'),
        ('last_90', 'Last 90 days'),
        ('this_year', 'This year'),
    ], string='Period', default='this_month', required=True,
        help='For tickets opened/closed, time to close and cost. Open work is always as of today.')
    property_id = fields.Many2one('next.property', string='Property', help='Leave empty for every property.')
    dashboard_html = fields.Html(compute='_compute_dashboard_html', sanitize=False, string='Dashboard')

    @api.depends('period', 'property_id')
    def _compute_display_name(self):
        for dash in self:
            dash.display_name = _('Maintenance Dashboard')

    @api.depends('period', 'property_id')
    def _compute_dashboard_html(self):
        for dash in self:
            dash.dashboard_html = render_dashboard(dash._dashboard_data())

    # ------------------------------------------------------------------
    # Scope
    # ------------------------------------------------------------------
    def _date_range(self, today=None):
        today = today or fields.Date.context_today(self)
        first = today.replace(day=1)
        if self.period == 'last_month':
            start = first - relativedelta(months=1)
            return start, first - timedelta(days=1), start.strftime('%B %Y')
        if self.period == 'last_90':
            return today - timedelta(days=89), today, _('the last 90 days')
        if self.period == 'this_year':
            return today.replace(month=1, day=1), today, str(today.year)
        return first, today, today.strftime('%B %Y')

    def _base_domain(self):
        domain = [('next_property_id', '!=', False), ('archive', '=', False)]
        if self.property_id:
            domain.append(('next_property_id', '=', self.property_id.id))
        return domain

    def _equipment_domain(self):
        domain = [('next_property_id', '!=', False)]
        if self.property_id:
            domain.append(('next_property_id', '=', self.property_id.id))
        return domain

    # ------------------------------------------------------------------
    # Figures
    # ------------------------------------------------------------------
    def _dashboard_data(self):
        self.ensure_one()
        today = fields.Date.context_today(self)
        date_from, date_to, label = self._date_range(today)
        company = self.env.company
        currency = company._next_currency() if hasattr(company, '_next_currency') else company.currency_id
        sym = (currency.symbol or currency.name or '') + ('' if len(currency.symbol or '') == 1 else ' ')

        Req = self.env['maintenance.request']
        all_req = Req.search(self._base_domain())
        open_req = all_req.filtered(lambda r: r.next_state != 'verified')
        opened = all_req.filtered(lambda r: r.request_date and date_from <= r.request_date <= date_to)
        closed = all_req.filtered(lambda r: r.next_state == 'verified' and r.close_date
                                  and date_from <= r.close_date <= date_to)

        Eq = self.env['maintenance.equipment']
        equipment = Eq.search(self._equipment_domain())
        soon_limit = today + timedelta(days=14)
        eq_overdue = equipment.filtered(lambda e: e.preventive_overdue or (e.next_maintenance_date and e.next_maintenance_date < today))
        eq_soon = equipment.filtered(lambda e: e.next_maintenance_date and today <= e.next_maintenance_date <= soon_limit) - eq_overdue

        costs = self.env['next.equipment.cost.line'].search(
            self._equipment_domain() + [('date', '>=', date_from), ('date', '<=', date_to)])
        # Actual cost of verified tickets with no equipment is not in the
        # equipment cost log; count it here as repair cost.
        loose = closed.filtered(lambda r: not r.equipment_id and r.actual_cost)

        props = self.property_id or (all_req.mapped('next_property_id') | equipment.mapped('next_property_id'))
        props = props.sorted(key=lambda p: (p.name or '').lower())

        def avg_close(recs):
            recs = recs.filtered(lambda r: r.request_date and r.close_date)
            return (sum((r.close_date - r.request_date).days for r in recs) / len(recs)) if recs else None

        def cost_of(prop=None):
            lines = costs if prop is None else costs.filtered(lambda c: c.next_property_id == prop)
            extra = loose if prop is None else loose.filtered(lambda r: r.next_property_id == prop)
            return sum(lines.mapped('amount')) + sum(extra.mapped('actual_cost'))

        blocked = open_req.filtered(lambda r: r.next_room_blocked and r.next_room_id)
        rooms_by_room = {}
        for r in blocked.sorted(lambda r: r.request_date or today):
            rooms_by_room.setdefault(r.next_room_id, r)

        properties, steps, ages = [], [], []
        for prop in props:
            p_open = open_req.filtered(lambda r: r.next_property_id == prop)
            p_closed = closed.filtered(lambda r: r.next_property_id == prop)
            p_eq = equipment.filtered(lambda e: e.next_property_id == prop)
            properties.append({
                'name': prop.name,
                'open': len(p_open),
                'unassigned': len(p_open.filtered(lambda r: r.next_state == 'new')),
                'late': len(p_open.filtered('is_late')),
                'resolved': len(p_open.filtered(lambda r: r.next_state == 'resolved')),
                'closed': len(p_closed),
                'avg_close': avg_close(p_closed),
                'rooms_blocked': len([1 for room in rooms_by_room if room.property_id == prop]),
                'eq_overdue': len(eq_overdue & p_eq),
                'eq_due_soon': len(eq_soon & p_eq),
                'cost': cost_of(prop),
            })
            steps.append({'name': prop.name, 'values': [len(p_open.filtered(lambda r, s=s: r.next_state == s)) for s in STEPS]})
            ages.append({'name': prop.name, 'values': self._age_buckets(p_open)})
        steps = [s for s in steps if sum(s['values'])]
        ages = [a for a in ages if sum(a['values'])]

        kpis = {
            'open': len(open_req),
            'unassigned': len(open_req.filtered(lambda r: r.next_state == 'new')),
            'in_progress': len(open_req.filtered(lambda r: r.next_state == 'in_progress')),
            'late': len(open_req.filtered('is_late')),
            'resolved': len(open_req.filtered(lambda r: r.next_state == 'resolved')),
            'opened': len(opened),
            'closed': len(closed),
            'avg_close': avg_close(closed),
            'eq_overdue': len(eq_overdue),
            'eq_due_soon': len(eq_soon),
            'cost': cost_of(),
            'penalties': sum(costs.filtered(lambda c: c.cost_type == 'overdue_penalty').mapped('amount')),
            'rooms_blocked': len(rooms_by_room),
            'external': len(open_req.filtered('requires_external_team')),
        }

        type_labels = dict(self.env['next.equipment.cost.line']._fields['cost_type'].selection)
        by_type = {}
        for c in costs:
            by_type[c.cost_type] = by_type.get(c.cost_type, 0.0) + c.amount
        if loose:
            by_type['repair'] = by_type.get('repair', 0.0) + sum(loose.mapped('actual_cost'))
        cost_types = [{'label': type_labels.get(t, t), 'value': v,
                       'color': '#C00000' if t == 'overdue_penalty' else None}
                      for t, v in sorted(by_type.items(), key=lambda kv: -kv[1]) if v]
        for c in cost_types:
            if not c['color']:
                del c['color']

        by_eq = {}
        for c in costs:
            by_eq[c.equipment_id] = by_eq.get(c.equipment_id, 0.0) + c.amount
        cost_equipment = [{'label': '%s%s' % ('⚠ ' if e.replacement_recommended else '', e.name), 'value': v}
                          for e, v in sorted(by_eq.items(), key=lambda kv: -kv[1])[:6] if v]

        src_labels = dict(Req._fields['raised_by_type'].selection)
        by_src = {}
        for r in opened:
            by_src[r.raised_by_type] = by_src.get(r.raised_by_type, 0) + 1
        sources = [{'label': src_labels.get(k, k), 'value': v} for k, v in sorted(by_src.items(), key=lambda kv: -kv[1])]

        replacement = [{'name': e.name, 'property': e.next_property_id.name, 'cost': e.cost,
                        'upkeep': e.total_maintenance_cost, 'ratio': e.maintenance_cost_ratio,
                        'url': _url(EQ_ACTION, e.id)}
                       for e in equipment.filtered('replacement_recommended').sorted('maintenance_cost_ratio', reverse=True)]

        scope = self.property_id.name or _('All properties')
        return {
            'sym': sym,
            'scope': scope,
            'period_label': _('%(period)s · %(start)s to %(end)s', period=dict(self._fields['period'].selection)[self.period],
                              start=date_from.strftime('%d %b %Y'), end=date_to.strftime('%d %b %Y')),
            'period_short': label,
            'header_right': '%s<br/>%s' % (
                _('%s properties', len(props)) if not self.property_id else (self.property_id.name or ''),
                _('%(eq)s pieces of equipment · %(n)s open tickets', eq=len(equipment), n=len(open_req))),
            'kpis': kpis,
            'urls': {},
            'properties': properties,
            'weeks': self._weekly_flow(all_req, today),
            'alerts': self._alerts(open_req, eq_overdue, eq_soon, rooms_by_room, replacement, today, sym, costs),
            'steps': steps,
            'ages': ages,
            'equipment_watch': self._equipment_watch(eq_overdue | eq_soon, today),
            'oldest': self._oldest(open_req),
            'officers': self._officers(open_req, closed),
            'rooms': [{'room': room.name, 'property': room.property_id.name, 'ticket': r.name,
                       'days': (today - (r.request_date or today)).days, 'url': _url(REQ_ACTION, r.id)}
                      for room, r in sorted(rooms_by_room.items(), key=lambda kv: kv[1].request_date or today)],
            'cost_types': cost_types,
            'cost_equipment': cost_equipment,
            'sources': sources,
            'replacement_html': replacement_table(replacement, sym),
            'footer': _('Updated %s. Open work is as of today; the period applies to opened, closed, time to close and cost.',
                        fields.Datetime.context_timestamp(self, fields.Datetime.now()).strftime('%d %b %Y %H:%M')),
        }

    def _age_buckets(self, recs):
        today = fields.Date.context_today(self)
        out = [0] * (len(AGE_LIMITS) + 1)
        for r in recs:
            age = (today - (r.request_date or today)).days
            idx = next((i for i, lim in enumerate(AGE_LIMITS) if age <= lim), len(AGE_LIMITS))
            out[idx] += 1
        return out

    def _weekly_flow(self, reqs, today):
        start = today - timedelta(days=today.weekday()) - timedelta(weeks=11)
        weeks = []
        for i in range(12):
            ws = start + timedelta(weeks=i)
            we = ws + timedelta(days=6)
            weeks.append({
                'label': ws.strftime('%d %b'),
                'opened': len(reqs.filtered(lambda r: r.request_date and ws <= r.request_date <= we)),
                'closed': len(reqs.filtered(lambda r: r.next_state == 'verified' and r.close_date and ws <= r.close_date <= we)),
                'backlog': len(reqs.filtered(lambda r: r.request_date and r.request_date <= we and not (
                    r.next_state == 'verified' and r.close_date and r.close_date <= we))),
            })
        return weeks

    def _equipment_watch(self, equipment, today):
        rows = []
        state_labels = dict(self.env['maintenance.request']._fields['next_state'].selection)
        for e in equipment.sorted(lambda e: e.next_maintenance_date or today):
            days = (e.next_maintenance_date - today).days if e.next_maintenance_date else 0
            ticket = e.preventive_request_id
            rows.append({
                'name': e.name, 'url': _url(EQ_ACTION, e.id), 'property': e.next_property_id.name,
                'due': e.next_maintenance_date.strftime('%d %b %Y') if e.next_maintenance_date else '',
                'days': days,
                'days_label': (_('1 day overdue') if days == -1 else _('%s days overdue', -days) if days < 0
                               else _('Due today') if days == 0 else _('Tomorrow') if days == 1 else _('In %s days', days)),
                'ticket_state': state_labels.get(ticket.next_state, '') if ticket and ticket.next_state != 'verified' else _('Not opened yet'),
                'penalty': e.overdue_penalty_amount if days < 0 or e.preventive_overdue else 0.0,
                'supervisor': e.maintenance_supervisor_id.name or '',
            })
        return rows

    def _oldest(self, open_req):
        state_labels = dict(self.env['maintenance.request']._fields['next_state'].selection)
        priority_labels = dict(self.env['maintenance.request']._fields['priority'].selection)
        rows = []
        for r in open_req.sorted(lambda r: (r.request_date or date.max, r.id))[:10]:
            rows.append({
                'name': r.name, 'url': _url(REQ_ACTION, r.id), 'property': r.next_property_id.name or '',
                'room': r.next_room_id.name or _('Property-wide'),
                'priority': priority_labels.get(r.priority, ''),
                'officer': r.assigned_officer_id.name or _('Unassigned'),
                'step': state_labels.get(r.next_state, r.next_state), 'days_open': r.days_open, 'late': r.is_late,
                'external': r.external_contractor_name or (_('Requested') if r.requires_external_team else ''),
            })
        return rows

    def _officers(self, open_req, closed):
        officers = (open_req | closed).mapped('assigned_officer_id')
        rows = []
        for o in officers.sorted(lambda u: u.name or ''):
            mine = open_req.filtered(lambda r: r.assigned_officer_id == o)
            rows.append({
                'name': o.name,
                'assigned': len(mine.filtered(lambda r: r.next_state == 'assigned')),
                'in_progress': len(mine.filtered(lambda r: r.next_state == 'in_progress')),
                'resolved': len(mine.filtered(lambda r: r.next_state == 'resolved')),
                'late': len(mine.filtered('is_late')),
                'closed': len(closed.filtered(lambda r: r.assigned_officer_id == o)),
            })
        rows.sort(key=lambda r: -(r['assigned'] + r['in_progress'] + r['resolved']))
        return rows

    def _alerts(self, open_req, eq_overdue, eq_soon, rooms, replacement, today, sym, costs):
        alerts = []
        urgent = open_req.filtered(lambda r: r.priority == '3')
        if urgent:
            alerts.append({'level': 'bad', 'url': _url(REQ_ACTION, urgent[0].id) if len(urgent) == 1 else _url(REQ_ACTION),
                           'text': _('%s high-priority ticket(s) still open.', len(urgent))})
        late = open_req.filtered('is_late')
        if late:
            worst = late.sorted('days_open', reverse=True)[0]
            alerts.append({'level': 'bad', 'url': _url(REQ_ACTION, worst.id),
                           'text': _('%(n)s ticket(s) past their scheduled date; oldest: %(t)s (%(d)s days).',
                                     n=len(late), t=worst.name, d=worst.days_open)})
        unassigned = open_req.filtered(lambda r: r.next_state == 'new')
        if unassigned:
            alerts.append({'level': 'warn', 'url': _url(REQ_ACTION),
                           'text': _('%s ticket(s) waiting to be assigned to an officer.', len(unassigned))})
        to_verify = open_req.filtered(lambda r: r.next_state == 'resolved')
        if to_verify:
            alerts.append({'level': 'warn', 'url': _url(REQ_ACTION),
                           'text': _('%s resolved ticket(s) waiting for a supervisor to verify and close.', len(to_verify))})
        for e in eq_overdue.sorted(lambda e: e.next_maintenance_date or today)[:3]:
            alerts.append({'level': 'bad', 'url': _url(EQ_ACTION, e.id),
                           'text': _('%(e)s (%(p)s): preventive service overdue since %(d)s.', e=e.name,
                                     p=e.next_property_id.name, d=e.next_maintenance_date.strftime('%d %b') if e.next_maintenance_date else '?')})
        if len(eq_overdue) > 3:
            alerts.append({'level': 'bad', 'url': _url(EQ_ACTION),
                           'text': _('%s more equipment overdue.', len(eq_overdue) - 3)})
        long_rooms = [(room, r) for room, r in rooms.items() if r.request_date and (today - r.request_date).days > 7]
        if long_rooms:
            alerts.append({'level': 'warn', 'url': _url(REQ_ACTION, long_rooms[0][1].id),
                           'text': _('%(n)s room(s) out of service for over a week (%(rooms)s).', n=len(long_rooms),
                                     rooms=', '.join(room.name for room, _r in long_rooms[:4]))})
        external = open_req.filtered('requires_external_team')
        if external:
            alerts.append({'level': 'info', 'url': _url(REQ_ACTION, external[0].id) if len(external) == 1 else _url(REQ_ACTION),
                           'text': _('%s job(s) waiting on an external contractor.', len(external))})
        if eq_soon:
            alerts.append({'level': 'info', 'url': _url(EQ_ACTION),
                           'text': _('%s equipment item(s) due for preventive service within 14 days.', len(eq_soon))})
        if replacement:
            alerts.append({'level': 'info', 'url': replacement[0]['url'],
                           'text': _('%(n)s item(s) recommended for replacement; top: %(e)s at %(r).0f%% of purchase cost.',
                                     n=len(replacement), e=replacement[0]['name'], r=replacement[0]['ratio'] * 100)})
        penalties = sum(costs.filtered(lambda c: c.cost_type == 'overdue_penalty').mapped('amount'))
        if penalties:
            alerts.append({'level': 'warn', 'url': _url('next_maintenance.action_next_equipment_cost_report'),
                           'text': _('%s in overdue penalties this period.', money(penalties, sym))})
        if not alerts:
            alerts.append({'level': 'ok', 'text': _('Nothing needs attention: no late, unassigned or overdue work.')})
        return alerts

    # ------------------------------------------------------------------
    # Buttons
    # ------------------------------------------------------------------
    def action_refresh(self):
        return {'type': 'ir.actions.act_window', 'res_model': self._name, 'res_id': self.id,
                'view_mode': 'form', 'target': 'current'}

    def _open_requests(self, name, extra):
        self.ensure_one()
        return {'type': 'ir.actions.act_window', 'name': name, 'res_model': 'maintenance.request',
                'view_mode': 'list,kanban,form', 'domain': self._base_domain() + extra,
                'context': {'search_default_next_group_property': 1, 'default_maintenance_type': 'corrective'}}

    def action_open_tickets(self):
        return self._open_requests(_('Open tickets'), [('next_state', '!=', 'verified')])

    def action_open_late(self):
        return self._open_requests(_('Late tickets'), [('is_late', '=', True)])

    def action_open_unassigned(self):
        return self._open_requests(_('Unassigned tickets'), [('next_state', '=', 'new')])

    def action_open_to_verify(self):
        return self._open_requests(_('Awaiting verification'), [('next_state', '=', 'resolved')])

    def action_open_equipment_due(self):
        self.ensure_one()
        limit = fields.Date.context_today(self) + timedelta(days=14)
        domain = self._equipment_domain() + ['|', ('preventive_overdue', '=', True), ('next_maintenance_date', '<=', limit)]
        return {'type': 'ir.actions.act_window', 'name': _('Equipment overdue or due soon'),
                'res_model': 'maintenance.equipment', 'view_mode': 'list,form', 'domain': domain,
                'context': {'next_equipment': True}}

    def action_print_director_report(self):
        return self.env['maintenance.equipment'].action_print_director_report()
