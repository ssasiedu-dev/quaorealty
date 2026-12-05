# -*- coding: utf-8 -*-
import calendar
import re

from odoo import _, api, fields, models
from odoo.exceptions import UserError


def _natural_key(text):
    return [int(t) if t.isdigit() else t.lower() for t in re.split(r'(\d+)', text or '')]


class NextCamReportWizard(models.TransientModel):
    """Monthly CAM report, laid out like the management deck:

    1. CAM fee receipts analysis   - for the month / arrears / advance / total
    2. CAM fee to expenses made    - surplus or deficit per property
    3. Administration & Operations - expenses by category, local currency + CAM currency
    4. Defaulters per property     - owing at start, paid, owing at end, comments
    5. CAM fees waived off         - approved waivers in the month
    6. CAM analysis year to date   - per property, month by month"""
    _name = 'next.cam.report.wizard'
    _description = 'CAM Monthly Report'

    period_id = fields.Many2one('next.cam.period', string='Month', required=True,
                                default=lambda self: self.env['next.cam.period'].search([], limit=1))
    company_id = fields.Many2one(related='period_id.company_id')
    property_ids = fields.Many2many('next.property', string='Properties',
                                    domain=[('cam_enabled', '=', True)],
                                    help='Leave empty for every property of the period.')
    show_receipts = fields.Boolean(string='CAM Fee Receipts Analysis', default=True)
    show_cam_vs_expenses = fields.Boolean(string='CAM Fee to Expenses', default=True)
    show_admin_ops = fields.Boolean(string='Administration & Operations Report', default=True)
    show_defaulters = fields.Boolean(string='Defaulters per Property', default=True)
    defaulters_only_owing = fields.Boolean(
        string='Only Units Owing', default=False,
        help='List only apartments with a balance owing at month end (otherwise every unit, '
             'with the full month totals).')
    show_waivers = fields.Boolean(string='CAM Fees Waived', default=True)
    show_ytd = fields.Boolean(string='Year-to-Date CAM Analysis', default=True)

    @api.onchange('period_id')
    def _onchange_period_id(self):
        if self.period_id and not self.property_ids:
            self.property_ids = self.period_id.property_ids

    def _get_properties(self):
        self.ensure_one()
        props = self.property_ids or self.period_id.property_ids
        return props.sorted(key=lambda p: (p.name or '').lower())

    # ------------------------------------------------------------------
    # Helpers used by the QWeb template
    # ------------------------------------------------------------------
    @api.model
    def fmt(self, value, blank_zero=True):
        value = value or 0.0
        if blank_zero and abs(value) < 0.005:
            return '-'
        text = '{:,.2f}'.format(abs(value))
        return '(%s)' % text if value < 0 else text

    def _month_expenses(self, period, properties):
        """Expenses counting against CAM for `period`, in local currency,
        as {property_id: [expense, ...]}."""
        expenses = self.env['next.room.expense'].search([
            ('include_in_cam', '=', True),
            ('property_id', 'in', properties.ids),
            ('period_month', '=', str(period.date_from.month)),
            ('period_year', '=', str(period.date_from.year)),
        ])
        result = {p.id: self.env['next.room.expense'] for p in properties}
        for exp in expenses:
            result[exp.property_id.id] |= exp
        return result

    def _to_cam(self, period, local_amount):
        if period.cam_currency_id == period.local_currency_id or not period.exchange_rate:
            return local_amount
        return local_amount / period.exchange_rate

    def _local_total(self, period, expenses):
        return sum(exp._cam_amounts(period)[0] for exp in expenses)

    def _cam_total(self, period, expenses):
        return sum(exp._cam_amounts(period)[1] for exp in expenses)

    def _period_figures(self, period, prop):
        charges = period.charge_ids.filtered(
            lambda c: c.charge_type == 'monthly' and c.property_id == prop)
        payments = self.env['next.cam.payment'].search([
            ('property_id', '=', prop.id), ('state', '=', 'posted'),
            ('date', '>=', period.date_from), ('date', '<=', period.date_to)])
        return {
            'expected': sum(charges.mapped('amount')),
            'current': sum(payments.mapped('amount_current')),
            'arrears': sum(payments.mapped('amount_arrears')),
            'advance': sum(payments.mapped('amount_advance')),
            'total': sum(payments.mapped('amount')),
        }

    # ------------------------------------------------------------------
    # Report data
    # ------------------------------------------------------------------
    def _get_report_data(self):
        self.ensure_one()
        period = self.period_id
        if not period:
            raise UserError(_('Choose a CAM period.'))
        props = self._get_properties()
        month_label = period.name.upper() if period.name else ''

        figures = {p.id: self._period_figures(period, p) for p in props}
        expenses_by_prop = self._month_expenses(period, props)
        expenses_local = {pid: self._local_total(period, exps) for pid, exps in expenses_by_prop.items()}
        expenses_cam = {pid: self._cam_total(period, exps) for pid, exps in expenses_by_prop.items()}

        cam_vs_exp = {}
        for p in props:
            f = figures[p.id]
            cam_vs_exp[p.id] = {
                'expected': f['expected'],
                'received_current': f['current'],
                'received_total': f['total'],
                'expenses': expenses_cam[p.id],
                'surplus_current': f['current'] - expenses_cam[p.id],
                'surplus_total': f['total'] - expenses_cam[p.id],
            }

        # --- Administration & Operations matrix ---
        Category = self.env['next.expense.category']
        section_labels = dict(Category._fields['section'].selection)
        rows = {}
        for pid, exps in expenses_by_prop.items():
            for exp in exps:
                cat = exp.category_id
                key = ('cat', cat.id) if cat else ('legacy', exp.category)
                if key not in rows:
                    if cat:
                        rows[key] = {'label': cat.name, 'section': cat.section,
                                     'sort': (cat.sequence, cat.name), 'values': {}}
                    else:
                        legacy = dict(exp._fields['category'].selection).get(exp.category, _('Other'))
                        rows[key] = {'label': legacy, 'section': 'other', 'sort': (999, legacy), 'values': {}}
                rows[key]['values'][pid] = rows[key]['values'].get(pid, 0.0) + exp._cam_amounts(period)[0]
        # also list every active category so the report keeps its familiar shape
        for cat in Category.search([('section', '!=', 'other')]):
            rows.setdefault(('cat', cat.id), {'label': cat.name, 'section': cat.section,
                                              'sort': (cat.sequence, cat.name), 'values': {}})
        sections = []
        for section_key in ('operations', 'payroll', 'other'):
            section_rows = sorted((r for r in rows.values() if r['section'] == section_key),
                                  key=lambda r: r['sort'])
            if not section_rows:
                continue
            subtotal = {p.id: sum(r['values'].get(p.id, 0.0) for r in section_rows) for p in props}
            if section_key == 'other' and not any(subtotal.values()):
                continue
            sections.append({'label': section_labels.get(section_key, section_key), 'rows': section_rows,
                             'subtotal': subtotal})

        # --- Defaulters / unit statements ---
        defaulters = []
        for p in props:
            lines = period.charge_ids.filtered(lambda c: c.charge_type == 'monthly' and c.property_id == p)
            totals = {
                'amount': sum(lines.mapped('amount')),
                'opening': sum(lines.mapped('opening_balance')),
                'paid': sum(lines.mapped('amount_paid')),
                'waived': sum(lines.mapped('amount_waived')),
                'closing': sum(lines.mapped('closing_balance')),
            }
            shown = lines.filtered(lambda c: c.closing_balance > 0.005) if self.defaulters_only_owing else lines
            if not lines:
                continue
            defaulters.append({
                'property': p,
                'lines': shown.sorted(key=lambda c: _natural_key(c.room_id.name)),
                'totals': totals,
                'owing_count': len(lines.filtered(lambda c: c.closing_balance > 0.005)),
                'any_waived': any(lines.mapped('amount_waived')),
                'any_adjusted': any(lines.mapped('amount_adjusted')),
            })

        # --- Waivers ---
        waivers = []
        Waiver = self.env['next.cam.waiver']
        for p in props:
            recs = Waiver.search([('property_id', '=', p.id), ('state', '=', 'approved'),
                                  ('date', '>=', period.date_from), ('date', '<=', period.date_to)])
            if recs:
                waivers.append({'property': p,
                                'lines': recs.sorted(key=lambda w: _natural_key(w.room_id.name)),
                                'total': sum(recs.mapped('amount'))})

        # --- Year to date ---
        ytd = []
        year_periods = self.env['next.cam.period'].search([
            ('company_id', '=', period.company_id.id),
            ('date_from', '>=', period.date_from.replace(month=1, day=1)),
            ('date_from', '<=', period.date_from)], order='date_from')
        if self.show_ytd:
            for p in props:
                months = []
                for yp in year_periods:
                    f = self._period_figures(yp, p)
                    exp_cam = self._cam_total(yp, self._month_expenses(yp, p)[p.id])
                    months.append({
                        'label': calendar.month_name[yp.date_from.month].upper(),
                        'expected': f['expected'], 'expenses': exp_cam,
                        'received': f['total'], 'received_current': f['current'],
                        'diff_expected': f['expected'] - exp_cam,
                        'diff_received': f['total'] - exp_cam,
                        'diff_actual': f['current'] - exp_cam,
                    })
                if any(m['expected'] or m['expenses'] or m['received'] for m in months):
                    ytd.append({'property': p, 'months': months})

        pages = []
        if self.show_receipts:
            pages.append({'kind': 'receipts'})
        if self.show_cam_vs_expenses:
            pages.append({'kind': 'cam_vs_exp'})
        if self.show_admin_ops:
            pages.append({'kind': 'admin_ops'})
        if self.show_defaulters:
            pages += [{'kind': 'defaulters', 'block': b} for b in defaulters]
        if self.show_waivers:
            pages += [{'kind': 'waivers', 'block': b} for b in waivers]
        if self.show_ytd:
            pages += [{'kind': 'ytd', 'block': b} for b in ytd]

        return {
            'pages': pages,
            'period': period,
            'month_label': month_label,
            'month_short': calendar.month_name[period.date_from.month].upper(),
            'year': period.date_from.year,
            'properties': props,
            'cam_currency': period.cam_currency_id,
            'local_currency': period.local_currency_id,
            'rate': period.exchange_rate,
            'figures': figures,
            'cam_vs_exp': cam_vs_exp,
            'admin_ops': {
                'sections': sections,
                'total_local': expenses_local,
                'total_cam': expenses_cam,
            },
            'defaulters': defaulters,
            'waivers': waivers,
            'ytd': ytd,
        }

    def action_print(self):
        self.ensure_one()
        return self.env.ref('next_cam_fee.action_report_next_cam_monthly').report_action(self)

    def action_preview(self):
        self.ensure_one()
        return self.env.ref('next_cam_fee.action_report_next_cam_monthly_html').report_action(self)
