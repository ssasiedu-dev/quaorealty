# -*- coding: utf-8 -*-
import calendar

from odoo import _, api, fields, models

from .cam_dashboard_render import render_dashboard, money

AGE_LABELS = ['Up to 1 month', '1-3 months', '3-6 months', '6-12 months', 'Over 12 months']
AGE_LIMITS = [1, 3, 6, 12]


def _action_url(xmlid, res_id=None):
    return '/odoo/action-%s%s' % (xmlid, '/%s' % res_id if res_id else '')


class NextCamDashboard(models.TransientModel):
    """Director's one-stop view of CAM fees for a month: portfolio KPIs,
    each property side by side, 12-month trend, arrears ageing, where the
    money went, biggest debtors, latest receipts and what needs attention.
    Rendered server-side (cam_dashboard_render) into a read-only HTML field;
    choosing another month or property recomputes it on the spot."""
    _name = 'next.cam.dashboard'
    _description = 'CAM Fees Dashboard'

    def _default_period(self):
        Period = self.env['next.cam.period']
        return Period.search([('state', '!=', 'draft')], limit=1) or Period.search([], limit=1)

    period_id = fields.Many2one('next.cam.period', string='Month', default=_default_period)
    property_id = fields.Many2one('next.property', string='Property', domain=[('cam_enabled', '=', True)],
                                  help='Leave empty for every CAM property.')
    dashboard_html = fields.Html(compute='_compute_dashboard_html', sanitize=False, string='Dashboard')

    @api.depends('period_id', 'property_id')
    def _compute_display_name(self):
        # Shown in the breadcrumb/title bar instead of "next.cam.dashboard,1".
        for dash in self:
            dash.display_name = _('CAM Dashboard')

    @api.depends('period_id', 'property_id')
    def _compute_dashboard_html(self):
        for dash in self:
            if not dash.period_id:
                dash.dashboard_html = (
                    '<div style="padding:40px;text-align:center;color:#6B7280;font-size:15px;">'
                    'No CAM month yet. Open the first one under <b>CAM Fees &rarr; CAM Periods</b>.</div>')
                continue
            dash.dashboard_html = render_dashboard(dash._dashboard_data())

    # ------------------------------------------------------------------
    # Figures
    # ------------------------------------------------------------------
    def _scope_properties(self, period=None):
        period = period or self.period_id
        if self.property_id:
            return self.property_id
        props = period.property_ids or self.env['next.property'].search([('cam_enabled', '=', True)])
        return props.sorted(key=lambda p: (p.name or '').lower())

    def _month_label(self, period):
        return calendar.month_abbr[period.date_from.month].upper()

    def _property_block(self, period, prop, helper, expenses):
        charges = period.charge_ids.filtered(lambda c: c.charge_type == 'monthly' and c.property_id == prop)
        fig = helper._period_figures(period, prop)
        exp_cam = helper._cam_total(period, expenses)
        exp_local = helper._local_total(period, expenses)
        expected = sum(charges.mapped('amount'))
        return {
            'name': prop.name,
            'units': len(charges),
            'expected': expected,
            'received_month': fig['current'],
            'arrears': fig['arrears'],
            'advance': fig['advance'],
            'received_total': fig['total'],
            'collection_rate': (fig['current'] / expected) if expected else None,
            'expenses': exp_cam,
            'expenses_local': exp_local,
            'surplus_month': fig['current'] - exp_cam,
            'surplus_total': fig['total'] - exp_cam,
            'owing_end': sum(b for b in charges.mapped('closing_balance') if b > 0),
            'credit': -sum(b for b in charges.mapped('closing_balance') if b < 0),
            'units_owing': len(charges.filtered(lambda c: c.closing_balance > 0.005)),
            'waived': sum(charges.mapped('amount_waived')),
            'url': None,
            '_charges': charges,
            '_expenses': expenses,
        }

    def _dashboard_data(self):
        self.ensure_one()
        period = self.period_id
        helper = self.env['next.cam.report.wizard']
        Period = self.env['next.cam.period']
        props = self._scope_properties()
        sym = period.cam_currency_id.symbol or period.cam_currency_id.name
        exp_by_prop = helper._month_expenses(period, props)
        blocks = [self._property_block(period, p, helper, exp_by_prop[p.id]) for p in props]
        blocks = [b for b in blocks if b['units'] or b['received_total'] or b['expenses']] or blocks

        def total(key):
            return sum(b[key] for b in blocks)
        expected, rec_month = total('expected'), total('received_month')
        kpis = {
            'expected': expected, 'received_month': rec_month, 'received_total': total('received_total'),
            'arrears_received': total('arrears'), 'advance_received': total('advance'),
            'collection_rate': (rec_month / expected) if expected else None,
            'expenses': total('expenses'), 'surplus_month': total('surplus_month'), 'surplus_total': total('surplus_total'),
            'owing_end': total('owing_end'), 'credit_held': total('credit'), 'units': total('units'),
            'units_owing': total('units_owing'), 'waived': total('waived'),
        }

        prev = Period.search([('company_id', '=', period.company_id.id), ('date_from', '<', period.date_from)],
                             order='date_from desc', limit=1)
        prev_label = None
        if prev:
            prev_props = props
            p_charges = prev.charge_ids.filtered(lambda c: c.charge_type == 'monthly' and c.property_id in prev_props)
            p_expected = sum(p_charges.mapped('amount'))
            p_current = sum(helper._period_figures(prev, p)['current'] for p in prev_props)
            kpis['prev_collection_rate'] = (p_current / p_expected) if p_expected else None
            prev_label = calendar.month_name[prev.date_from.month]
        else:
            kpis['prev_collection_rate'] = None

        # 12-month trend, ending at this month
        trend_periods = Period.search([('company_id', '=', period.company_id.id),
                                       ('date_from', '<=', period.date_from)], order='date_from desc', limit=12)
        trend = []
        years = set(tp.date_from.year for tp in trend_periods)
        for tp in trend_periods.sorted('date_from'):
            exps = helper._month_expenses(tp, props)
            label = self._month_label(tp)
            if len(years) > 1 and (tp.date_from.month == 1 or not trend):
                label += " '%02d" % (tp.date_from.year % 100)
            trend.append({
                'label': label,
                'expected': sum(tp.charge_ids.filtered(
                    lambda c: c.charge_type == 'monthly' and c.property_id in props).mapped('amount')),
                'received': sum(helper._period_figures(tp, p)['total'] for p in props),
                'expenses': sum(helper._cam_total(tp, exps[p.id]) for p in props),
            })

        # arrears ageing: months of fees each unit's balance represents
        ageing = []
        for b in blocks:
            buckets = [0.0] * 5
            for c in b['_charges'].filtered(lambda c: c.closing_balance > 0.005):
                months = c.closing_balance / (c.amount or c.room_id.cam_fee or 1.0)
                idx = next((i for i, lim in enumerate(AGE_LIMITS) if months <= lim + 1e-9), 4)
                buckets[idx] += c.closing_balance
            if sum(buckets):
                ageing.append({'name': b['name'], 'buckets': buckets})
        ageing.sort(key=lambda r: -sum(r['buckets']))

        # where the money went (CAM currency)
        cats = {}
        for b in blocks:
            for exp in b['_expenses']:
                label = exp.category_id.name or dict(exp._fields['category'].selection).get(exp.category, _('Other'))
                cats[label] = cats.get(label, 0.0) + exp._cam_amounts(period)[1]
        ranked = sorted(cats.items(), key=lambda kv: -kv[1])
        expense_cats = [{'label': k, 'value': v} for k, v in ranked[:8]]
        if len(ranked) > 8:
            expense_cats.append({'label': _('Other (%s categories)', len(ranked) - 8),
                                 'value': sum(v for _k, v in ranked[8:])})

        # biggest balances owing
        owing = self.env['next.cam.charge']
        for b in blocks:
            owing |= b['_charges'].filtered(lambda c: c.closing_balance > 0.005)
        Payment = self.env['next.cam.payment']
        debtors = []
        for c in owing.sorted(key=lambda c: -c.closing_balance)[:10]:
            last = Payment.search([('room_id', '=', c.room_id.id), ('state', '=', 'posted'),
                                   ('date', '<=', period.date_to)], order='date desc', limit=1)
            debtors.append({
                'unit': c.room_id.name, 'property': c.property_id.name, 'owner': c.partner_id.name or '',
                'owing': c.closing_balance, 'months': c.closing_balance / (c.amount or 1.0),
                'last_paid': last.date.strftime('%b %d, %Y') if last else None, 'comment': c.comment or '',
            })

        # latest receipts of the month
        receipts = []
        for pay in Payment.search([('property_id', 'in', props.ids), ('state', '=', 'posted'),
                                   ('date', '>=', period.date_from), ('date', '<=', period.date_to)],
                                  order='date desc, id desc', limit=10):
            split = ' &middot; '.join('%s %s' % (lbl, money(v, sym)) for lbl, v in (
                ('month', pay.amount_current), ('arrears', pay.amount_arrears), ('advance', pay.amount_advance)) if v)
            receipts.append({'date': pay.date.strftime('%b %d, %Y'), 'unit': pay.room_id.name,
                             'property': pay.property_id.name, 'owner': pay.partner_id.name or '',
                             'amount': pay.amount, 'split': split})

        data = {
            'sym': sym, 'ccy_name': period.cam_currency_id.name,
            'scope': self.property_id.name or _('All properties'),
            'month_label': '%s · %s' % (period.name, dict(period._fields['state'].selection).get(period.state)),
            'header_right': '%s &middot; %s units<br>1 %s = %s %s<br>Updated %s' % (
                _('1 property') if len(props) == 1 else _('%s properties', len(props)), kpis['units'],
                period.cam_currency_id.name, '{:,.2f}'.format(period.exchange_rate), period.local_currency_id.name,
                fields.Datetime.context_timestamp(self, fields.Datetime.now()).strftime('%d %b %Y %H:%M')),
            'kpis': kpis, 'prev_label': prev_label,
            'local_total_label': '%s %s' % (period.local_currency_id.name, '{:,.2f}'.format(total('expenses_local'))),
            'rate_label': '1 %s = %s %s' % (period.cam_currency_id.name,
                                            ('%.4f' % period.exchange_rate).rstrip('0').rstrip('.'),
                                            period.local_currency_id.name),
            'properties': [{k: v for k, v in b.items() if not k.startswith('_')} for b in blocks],
            'trend': trend, 'ageing': ageing, 'ageing_labels': AGE_LABELS,
            'expense_cats': expense_cats, 'debtors': debtors, 'receipts': receipts,
            'alerts': self._alerts(period, props, blocks, kpis, sym),
            'footer': _('Figures from posted receipts, approved waivers and expenses counted against CAM. Amounts in %s.',
                        period.cam_currency_id.name),
        }
        return data

    def _alerts(self, period, props, blocks, kpis, sym):
        alerts = []
        if period.state == 'draft':
            alerts.append({'level': 'bad', 'text': _('CAM charges have not been raised for %s yet', period.name),
                           'url': _action_url('next_cam_fee.action_next_cam_period', period.id)})
        if kpis['units_owing']:
            worst = max(blocks, key=lambda b: b['owing_end'])
            alerts.append({'level': 'bad', 'url': _action_url('next_cam_fee.action_next_cam_defaulters'),
                           'text': _('%(n)s units owe <b>%(amt)s</b> at month end (%(w)s at %(p)s)',
                                     n=kpis['units_owing'], amt=money(kpis['owing_end'], sym),
                                     w=worst['units_owing'], p=worst['name'])})
        waivers = self.env['next.cam.waiver'].search([('property_id', 'in', props.ids), ('state', '=', 'draft')])
        if waivers:
            alerts.append({'level': 'warn', 'url': _action_url('next_cam_fee.action_next_cam_waiver'),
                           'text': _('%(n)s waiver(s) waiting for approval (%(amt)s)', n=len(waivers),
                                     amt=money(sum(waivers.mapped('amount')), sym))})
        drafts = self.env['next.cam.payment'].search([('property_id', 'in', props.ids), ('state', '=', 'draft')])
        if drafts:
            alerts.append({'level': 'warn', 'url': _action_url('next_cam_fee.action_next_cam_payment'),
                           'text': _('%(n)s draft receipt(s) not yet posted (%(amt)s)', n=len(drafts),
                                     amt=money(sum(drafts.mapped('amount')), sym))})
        no_receipt = sum(len(b['_expenses'].filtered(lambda e: not e.has_receipt)) for b in blocks)
        if no_receipt:
            alerts.append({'level': 'warn', 'url': _action_url('next_owner_portal.action_next_property_expense'),
                           'text': _('%s expense(s) this month have no receipt attached', no_receipt)})
        not_charged = self.env['next.room']
        no_owner = 0
        for b in blocks:
            no_owner += len(b['_charges'].filtered(lambda c: not c.partner_id))
        for prop in props:
            billable = prop.room_ids.filtered(lambda r: r.active and r.cam_billable and r.cam_fee > 0)
            charged = period.charge_ids.filtered(lambda c: c.charge_type == 'monthly').mapped('room_id')
            not_charged |= billable - charged
        if not_charged and period.state != 'draft':
            alerts.append({'level': 'warn', 'url': _action_url('next_cam_fee.action_next_cam_period', period.id),
                           'text': _('%s billable unit(s) not charged for %s - use Charge New Units',
                                     len(not_charged), period.name)})
        if no_owner:
            alerts.append({'level': 'info', 'url': _action_url('next_cam_fee.action_next_cam_charge'),
                           'text': _('%s charged unit(s) have no homeowner set', no_owner)})
        open_old = self.env['next.cam.period'].search([('company_id', '=', period.company_id.id),
                                                       ('date_from', '<', period.date_from), ('state', '!=', 'closed')])
        if open_old:
            alerts.append({'level': 'info', 'url': _action_url('next_cam_fee.action_next_cam_period'),
                           'text': _('%s earlier month(s) still open: %s', len(open_old),
                                     ', '.join(open_old.sorted('date_from').mapped('name')))})
        if not alerts:
            alerts.append({'level': 'ok', 'text': _('Everything is up to date for %s', period.name)})
        return alerts

    # ------------------------------------------------------------------
    # Buttons
    # ------------------------------------------------------------------
    def action_refresh(self):
        self.ensure_one()
        return {'type': 'ir.actions.act_window', 'res_model': self._name, 'view_mode': 'form', 'target': 'current',
                'name': _('CAM Dashboard'),
                'context': {'default_period_id': self.period_id.id, 'default_property_id': self.property_id.id}}

    def action_open_report(self):
        self.ensure_one()
        return {'type': 'ir.actions.act_window', 'name': _('CAM Monthly Report'), 'res_model': 'next.cam.report.wizard',
                'view_mode': 'form', 'target': 'new',
                'context': {'default_period_id': self.period_id.id,
                            'default_property_ids': self.property_id.ids}}

    def action_open_defaulters(self):
        self.ensure_one()
        domain = [('period_id', '=', self.period_id.id), ('charge_type', '=', 'monthly'), ('closing_balance', '>', 0)]
        if self.property_id:
            domain.append(('property_id', '=', self.property_id.id))
        return {'type': 'ir.actions.act_window', 'name': _('Defaulters - %s', self.period_id.name),
                'res_model': 'next.cam.charge', 'view_mode': 'list,form', 'domain': domain,
                'context': {'search_default_group_property': 1, 'create': False}}

    def action_open_receipts(self):
        self.ensure_one()
        domain = [('date', '>=', self.period_id.date_from), ('date', '<=', self.period_id.date_to)]
        if self.property_id:
            domain.append(('property_id', '=', self.property_id.id))
        return {'type': 'ir.actions.act_window', 'name': _('Receipts - %s', self.period_id.name),
                'res_model': 'next.cam.payment', 'view_mode': 'list,form', 'domain': domain}

    def action_open_expenses(self):
        self.ensure_one()
        p = self.period_id
        domain = [('include_in_cam', '=', True), ('period_month', '=', str(p.date_from.month)),
                  ('period_year', '=', str(p.date_from.year))]
        if self.property_id:
            domain.append(('property_id', '=', self.property_id.id))
        return {'type': 'ir.actions.act_window', 'name': _('CAM Expenses - %s', p.name),
                'res_model': 'next.room.expense', 'view_mode': 'list,pivot,form', 'domain': domain,
                'context': {'search_default_group_property': 1}}
