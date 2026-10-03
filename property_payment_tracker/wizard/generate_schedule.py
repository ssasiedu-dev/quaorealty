# -*- coding: utf-8 -*-
from dateutil.relativedelta import relativedelta

from odoo import _, api, Command, fields, models
from odoo.exceptions import UserError
from odoo.tools import format_date

FREQUENCIES = [
    ('1', "Monthly"),
    ('2', "Every 2 months"),
    ('3', "Quarterly"),
    ('6', "Every 6 months"),
    ('12', "Yearly"),
]


class PropertyScheduleGenerate(models.TransientModel):
    _name = 'property.schedule.generate'
    _description = 'Generate Payment Installments'

    plan_id = fields.Many2one('property.payment.plan', required=True)
    currency_id = fields.Many2one(related='plan_id.currency_id')
    contract_amount = fields.Monetary(related='plan_id.contract_amount')
    deposit_amount = fields.Monetary(string="Initial Deposit")
    deposit_date = fields.Date(string="Deposit Due On", default=fields.Date.context_today)
    first_date = fields.Date(string="First Installment On", required=True,
                             default=lambda self: fields.Date.context_today(self) + relativedelta(months=1))
    frequency = fields.Selection(FREQUENCIES, default='1', required=True)
    installments = fields.Integer(string="Number of Installments", default=12, required=True)
    round_to = fields.Selection([('0', "No rounding"), ('1', "Whole units"), ('10', "Tens"),
                                 ('100', "Hundreds")], default='1', required=True,
                                string="Round Installments To",
                                help="The rounding difference goes to the last installment.")
    replace = fields.Boolean(string="Replace existing schedule", default=True)
    preview = fields.Html(compute='_compute_preview')

    def _compute_lines(self):
        self.ensure_one()
        if self.installments <= 0:
            return []
        base = self.contract_amount
        if not self.replace:
            base -= sum(self.plan_id.line_ids.mapped('amount'))
        rest = base - (self.deposit_amount or 0.0)
        if rest < 0:
            return []
        step = float(self.round_to or '0')
        each = rest / self.installments
        if step:
            each = (each // step) * step
        each = self.currency_id.round(each) if self.currency_id else each
        lines = []
        if self.deposit_amount:
            lines.append((self.deposit_date or self.first_date, self.deposit_amount, _("Deposit")))
        months = int(self.frequency)
        allocated = 0.0
        for i in range(self.installments):
            due = self.first_date + relativedelta(months=months * i)
            amount = each if i < self.installments - 1 else rest - allocated
            allocated += amount
            lines.append((due, amount, _("Installment %(i)s of %(n)s", i=i + 1, n=self.installments)))
        return lines

    @api.depends('deposit_amount', 'deposit_date', 'first_date', 'frequency', 'installments', 'round_to',
                 'replace', 'plan_id')
    def _compute_preview(self):
        for wiz in self:
            lines = wiz._compute_lines() if wiz.plan_id and wiz.first_date else []
            if not lines:
                wiz.preview = '<p class="text-muted">%s</p>' % _("Nothing to generate with these settings.")
                continue
            rows = ''.join(
                '<tr><td>%s</td><td>%s</td><td class="text-end">%s</td></tr>' % (
                    format_date(self.env, d), label, wiz.plan_id._fmt(a)) for d, a, label in lines[:60])
            more = '<tr><td colspan="3" class="text-muted">…</td></tr>' if len(lines) > 60 else ''
            wiz.preview = (
                '<table class="table table-sm table-striped mb-0"><thead><tr><th>%s</th><th>%s</th>'
                '<th class="text-end">%s</th></tr></thead><tbody>%s%s</tbody></table>'
                % (_("Due Date"), _("Description"), _("Amount"), rows, more))

    def action_generate(self):
        self.ensure_one()
        lines = self._compute_lines()
        if not lines:
            raise UserError(_("Check the deposit and number of installments: nothing can be generated."))
        plan = self.plan_id
        if self.replace:
            paid_lines = plan.line_ids.filtered(lambda l: l.amount_paid > 0)
            if paid_lines and plan.state != 'draft':
                raise UserError(_("Some installments already received payments. Untick 'Replace existing "
                                  "schedule' to add installments for the remaining balance instead."))
        commands = [Command.clear()] if self.replace else []
        commands += [Command.create({'due_date': d, 'amount': a, 'description': label, 'sequence': 10 + i})
                     for i, (d, a, label) in enumerate(lines)]
        plan.line_ids = commands
        plan.message_post(body=_("%(n)s installments generated (%(freq)s from %(date)s).",
                                 n=len(lines), freq=dict(FREQUENCIES)[self.frequency],
                                 date=format_date(self.env, self.first_date)))
        return {'type': 'ir.actions.act_window_close'}
