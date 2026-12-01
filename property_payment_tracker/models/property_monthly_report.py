# -*- coding: utf-8 -*-
import calendar
from datetime import timedelta

from odoo import _, api, fields, models
from odoo.exceptions import UserError

VALID_PAYMENT_STATES = ('in_process', 'paid')


def _month_bounds(day):
    first = day.replace(day=1)
    last = day.replace(day=calendar.monthrange(day.year, day.month)[1])
    return first, last


class PropertyMonthlyReport(models.Model):
    _name = 'property.monthly.report'
    _description = 'Monthly Director Report'
    _inherit = ['mail.thread']
    _order = 'date_from desc, id desc'

    name = fields.Char(compute='_compute_name', store=True)
    company_id = fields.Many2one('res.company', required=True, default=lambda self: self.env.company)
    currency_id = fields.Many2one(
        'res.currency', string="Report Currency", required=True,
        default=lambda self: self.env.company._ppt_currency(),
        help="All totals are converted into this currency (plans in other currencies at today's rate, "
             "payments at the rate used when they were received).")
    period = fields.Date(string="Month", required=True,
                         default=lambda self: fields.Date.context_today(self).replace(day=1),
                         help="Any date in the month being reported.")
    date_from = fields.Date(compute='_compute_dates', store=True)
    date_to = fields.Date(compute='_compute_dates', store=True)
    next_from = fields.Date(compute='_compute_dates', store=True, string="Next Month Start")
    next_to = fields.Date(compute='_compute_dates', store=True, string="Next Month End")
    state = fields.Selection([('draft', "Draft"), ('sent', "Sent")], default='draft', tracking=True)
    sent_date = fields.Datetime(readonly=True)
    recipient_ids = fields.Many2many('res.partner', string="Recipients",
                                     default=lambda self: self.env.company.ppt_director_ids)
    auto_generated = fields.Boolean(readonly=True)

    # Snapshot figures (refreshed on demand and when sent)
    expected_this_month = fields.Monetary(readonly=True)
    collected_this_month = fields.Monetary(readonly=True)
    collection_rate = fields.Float(readonly=True)
    total_default = fields.Monetary(readonly=True)
    defaulter_count = fields.Integer(readonly=True)
    expected_next_month = fields.Monetary(readonly=True)
    expected_next_count = fields.Integer(readonly=True)
    portfolio_outstanding = fields.Monetary(readonly=True)
    report_attachment_id = fields.Many2one('ir.attachment', readonly=True)

    @api.depends('date_from')
    def _compute_name(self):
        for rec in self:
            rec.name = _("Director Report - %s", rec.date_from.strftime('%B %Y')) if rec.date_from else _("New")

    @api.depends('period')
    def _compute_dates(self):
        for rec in self:
            if not rec.period:
                rec.date_from = rec.date_to = rec.next_from = rec.next_to = False
                continue
            rec.date_from, rec.date_to = _month_bounds(rec.period)
            rec.next_from, rec.next_to = _month_bounds(rec.date_to + timedelta(days=1))

    # ------------------------------------------------------------------
    # Data
    # ------------------------------------------------------------------
    def _plans(self):
        return self.env['property.payment.plan'].search([
            ('company_id', '=', self.company_id.id), ('state', 'in', ('running', 'completed'))])

    def _get_defaulters(self):
        """One row per plan currently in default, largest default first."""
        self.ensure_one()
        rows = []
        cur = self.currency_id
        plans = self._plans().filtered(lambda p: p.payment_status == 'default')
        for plan in plans:
            lines = plan._get_default_lines()
            this_month = lines.filtered(lambda l: self.date_from <= l.due_date <= self.date_to)
            rows.append({
                'plan': plan,
                'partner': plan.partner_id,
                'property': plan.property_id,
                'installments': len(lines),
                'amount': plan._ppt_convert(plan.amount_default, cur),
                'amount_plan_ccy': plan.amount_default,
                'plan_currency': plan.currency_id,
                'this_month': plan._ppt_convert(sum(this_month.mapped('amount_residual')), cur),
                'new_this_month': bool(this_month) and len(this_month) == len(lines),
                'oldest': plan.oldest_default_date,
                'days': plan.days_in_default,
                'last_payment': plan.last_payment_date,
                'outstanding': plan._ppt_convert(plan.amount_outstanding, cur),
                'manager': plan.sales_manager_id,
            })
        rows.sort(key=lambda r: r['amount'], reverse=True)
        return rows

    def _get_expected_next_month(self):
        self.ensure_one()
        lines = self.env['property.payment.schedule'].search([
            ('company_id', '=', self.company_id.id), ('plan_state', '=', 'running'),
            ('due_date', '>=', self.next_from), ('due_date', '<=', self.next_to),
            ('status', '!=', 'paid'),
        ], order='due_date asc, id asc')
        return [{
            'line': line, 'plan': line.plan_id, 'partner': line.partner_id, 'property': line.property_id,
            'due_date': line.due_date, 'amount': line.plan_id._ppt_convert(line.amount_residual, self.currency_id),
            'amount_plan_ccy': line.amount_residual, 'plan_currency': line.currency_id,
            'plan_status': line.plan_id.payment_status, 'manager': line.sales_manager_id,
        } for line in lines]

    def _get_this_month_figures(self):
        self.ensure_one()
        plans = self._plans()
        lines = self.env['property.payment.schedule'].search([
            ('plan_id', 'in', plans.ids), ('due_date', '>=', self.date_from), ('due_date', '<=', self.date_to)])
        payments = self.env['account.payment'].search([
            ('property_plan_id', 'in', plans.ids), ('state', 'in', VALID_PAYMENT_STATES),
            ('date', '>=', self.date_from), ('date', '<=', self.date_to)])
        currency = self.currency_id
        collected = sum(p.property_plan_id._ppt_convert(p.ppt_plan_amount, currency, p.date) for p in payments)
        expected = sum(l.plan_id._ppt_convert(l.amount, currency) for l in lines)
        return {
            'expected': expected,
            'collected': collected,
            'rate': (100.0 * collected / expected) if expected else 0.0,
            'payments': payments.sorted(lambda p: (p.date, p.id)),
            'outstanding': plans._ppt_sum('amount_outstanding', currency),
            'contract': plans._ppt_sum('contract_amount', currency),
            'paid': plans._ppt_sum('amount_paid', currency),
            'plans': plans,
            'multi_currency': bool(plans.currency_id - currency),
        }

    def action_refresh(self):
        for rec in self:
            fig = rec._get_this_month_figures()
            defaulters = rec._get_defaulters()
            expected = rec._get_expected_next_month()
            rec.write({
                'expected_this_month': fig['expected'],
                'collected_this_month': fig['collected'],
                'collection_rate': fig['rate'],
                'portfolio_outstanding': fig['outstanding'],
                'total_default': sum(r['amount'] for r in defaulters),
                'defaulter_count': len(defaulters),
                'expected_next_month': sum(r['amount'] for r in expected),
                'expected_next_count': len(expected),
            })
        return True

    def write(self, vals):
        res = super().write(vals)
        if 'currency_id' in vals:
            self.action_refresh()  # snapshot figures are stored in the report currency
        return res

    # ------------------------------------------------------------------
    # Actions
    # ------------------------------------------------------------------
    def action_print(self):
        self.action_refresh()
        return self.env.ref('property_payment_tracker.action_report_ppt_director').report_action(self)

    def _render_pdf_attachment(self):
        self.ensure_one()
        pdf, _fmt = self.env['ir.actions.report']._render_qweb_pdf(
            'property_payment_tracker.action_report_ppt_director', self.ids)
        filename = '%s.pdf' % self.name
        attachment = self.env['ir.attachment'].create({
            'name': filename, 'type': 'binary', 'raw': pdf, 'mimetype': 'application/pdf',
            'res_model': self._name, 'res_id': self.id,
        })
        self.report_attachment_id = attachment
        return attachment

    def action_send(self):
        template = self.env.ref('property_payment_tracker.mail_template_ppt_director')
        for rec in self:
            if not rec.recipient_ids:
                raise UserError(_("Add at least one recipient (Settings → Property Payments → Director report)."))
            rec.action_refresh()
            attachment = rec._render_pdf_attachment()
            rec.message_post_with_source(
                template, subtype_xmlid='mail.mt_comment',
                attachment_ids=attachment.ids,
                partner_ids=rec.recipient_ids.ids,
            )
            rec.write({'state': 'sent', 'sent_date': fields.Datetime.now()})
        return True

    @api.model
    def _cron_send_director_report(self):
        today = fields.Date.context_today(self)
        last_day = calendar.monthrange(today.year, today.month)[1]
        for company in self.env['res.company'].search([('ppt_director_report_auto', '=', True)]):
            send_day = min(max(company.ppt_director_report_day or 25, 1), last_day)
            if today.day != send_day or not company.ppt_director_ids:
                continue
            first, _last = _month_bounds(today)
            already = self.search_count([('company_id', '=', company.id), ('date_from', '=', first),
                                         ('state', '=', 'sent')])
            if already:
                continue
            report = self.with_company(company).create({
                'company_id': company.id, 'period': today, 'auto_generated': True,
                'currency_id': company._ppt_currency().id,
                'recipient_ids': [(6, 0, company.ppt_director_ids.ids)],
            })
            report.action_send()
        return True
