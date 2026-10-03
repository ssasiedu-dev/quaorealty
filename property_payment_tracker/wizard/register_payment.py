# -*- coding: utf-8 -*-
from odoo import _, api, fields, models
from odoo.exceptions import UserError
from odoo.tools import float_compare


class PropertyPaymentRegister(models.TransientModel):
    _name = 'property.payment.register'
    _description = 'Record a Property Payment'

    plan_id = fields.Many2one('property.payment.plan', required=True, readonly=True)
    company_id = fields.Many2one(related='plan_id.company_id')
    partner_id = fields.Many2one(related='plan_id.partner_id', string="Customer")
    property_id = fields.Many2one(related='plan_id.property_id')
    currency_id = fields.Many2one(related='plan_id.currency_id')
    schedule_line_id = fields.Many2one(
        'property.payment.schedule', string="For Installment",
        domain="[('plan_id', '=', plan_id), ('status', '!=', 'paid')]",
        help="Optional: the installment the customer says this payment is for. "
             "Money is always applied to the oldest unpaid installment first.")

    amount = fields.Monetary(string="Amount Received", required=True)
    payment_date = fields.Date(string="Payment Date", required=True, default=fields.Date.context_today)
    journal_id = fields.Many2one(
        'account.journal', string="Received In", required=True,
        domain="[('type', 'in', ('bank', 'cash')), ('company_id', '=', company_id)]",
        help="Bank or cash journal: decides which bank/cash account is debited.")
    available_method_line_ids = fields.Many2many('account.payment.method.line',
                                                 compute='_compute_available_method_line_ids')
    payment_method_line_id = fields.Many2one(
        'account.payment.method.line', string="Payment Method", required=True,
        domain="[('id', 'in', available_method_line_ids)]")
    payment_reference = fields.Char(string="Reference / Cheque No.",
                                    help="Cheque number, bank transfer or mobile money transaction ID.")
    note = fields.Char(string="Note")
    send_receipt = fields.Boolean(string="Email receipt to customer")

    # Information panel
    amount_contract = fields.Monetary(related='plan_id.contract_amount', string="Contract Amount")
    amount_paid = fields.Monetary(related='plan_id.amount_paid', string="Paid to Date")
    amount_outstanding = fields.Monetary(related='plan_id.amount_outstanding', string="Outstanding")
    amount_due = fields.Monetary(related='plan_id.amount_due', string="Due Now")
    amount_default = fields.Monetary(related='plan_id.amount_default', string="In Default")
    next_due_date = fields.Date(related='plan_id.next_due_date')
    next_due_amount = fields.Monetary(related='plan_id.next_due_amount')
    balance_after = fields.Monetary(compute='_compute_balance_after', string="Balance After Payment")
    allocation_preview = fields.Html(compute='_compute_balance_after')

    @api.model
    def default_get(self, fields_list):
        res = super().default_get(fields_list)
        plan = self.env['property.payment.plan'].browse(res.get('plan_id') or self.env.context.get('active_id'))
        if plan:
            res['plan_id'] = plan.id
            if 'amount' not in res or not res.get('amount'):
                res['amount'] = plan.amount_due or plan.next_due_amount or plan.amount_outstanding
            journal = plan.company_id.ppt_default_journal_id or self.env['account.journal'].search(
                [('type', '=', 'bank'), ('company_id', '=', plan.company_id.id)], limit=1)
            if journal:
                res['journal_id'] = journal.id
            res['send_receipt'] = bool(plan.company_id.ppt_send_receipt_by_email and plan.partner_id.email)
        return res

    @api.depends('journal_id')
    def _compute_available_method_line_ids(self):
        for wiz in self:
            wiz.available_method_line_ids = wiz.journal_id.inbound_payment_method_line_ids

    @api.onchange('journal_id')
    def _onchange_journal_id(self):
        lines = self.journal_id.inbound_payment_method_line_ids
        if self.payment_method_line_id not in lines:
            self.payment_method_line_id = lines[:1]

    @api.onchange('schedule_line_id')
    def _onchange_schedule_line_id(self):
        if self.schedule_line_id:
            self.amount = self.schedule_line_id.amount_residual

    @api.depends('amount', 'plan_id')
    def _compute_balance_after(self):
        for wiz in self:
            plan = wiz.plan_id
            wiz.balance_after = max(plan.amount_outstanding - (wiz.amount or 0.0), 0.0)
            remaining = wiz.amount or 0.0
            rows = []
            for line in plan._get_open_lines():
                if remaining <= 0:
                    break
                applied = min(remaining, line.amount_residual)
                remaining -= applied
                settled = float_compare(applied, line.amount_residual,
                                        precision_rounding=plan.currency_id.rounding or 0.01) >= 0
                rows.append(
                    '<tr><td>%s</td><td class="text-end">%s</td><td>%s</td></tr>' % (
                        line.period_label, plan._fmt(applied),
                        '<span class="badge text-bg-success">%s</span>' % _("Settled") if settled
                        else '<span class="badge text-bg-warning">%s</span>' % _("Part-paid")))
            wiz.allocation_preview = (
                '<table class="table table-sm mb-0"><thead><tr><th>%s</th><th class="text-end">%s</th><th/></tr>'
                '</thead><tbody>%s</tbody></table>' % (_("Installment"), _("Applied"), ''.join(rows))
            ) if rows else False

    def _prepare_payment_vals(self):
        self.ensure_one()
        plan = self.plan_id
        memo = '%s - %s' % (plan.name, plan.property_id.display_name)
        if self.schedule_line_id:
            memo += ' (%s)' % self.schedule_line_id.period_label
        vals = {
            'payment_type': 'inbound',
            'partner_type': 'customer',
            'partner_id': plan.partner_id.id,
            'amount': self.amount,
            'date': self.payment_date,
            'journal_id': self.journal_id.id,
            'payment_method_line_id': self.payment_method_line_id.id,
            'memo': memo,
            'payment_reference': self.payment_reference,
            'property_plan_id': plan.id,
            'ppt_note': self.note,
            'ppt_received_by_id': self.env.user.id,
            'company_id': plan.company_id.id,
        }
        if self.journal_id.currency_id and self.journal_id.currency_id != plan.currency_id:
            vals['currency_id'] = self.journal_id.currency_id.id
            vals['amount'] = plan.currency_id._convert(self.amount, self.journal_id.currency_id,
                                                       plan.company_id, self.payment_date)
        if plan.company_id.ppt_accounting_mode == 'advance' and plan.company_id.ppt_advance_account_id:
            vals['destination_account_id'] = plan.company_id.ppt_advance_account_id.id
        return vals

    def _create_payment(self):
        self.ensure_one()
        plan = self.plan_id
        if self.amount <= 0:
            raise UserError(_("The amount received must be positive."))
        rounding = plan.currency_id.rounding or 0.01
        if float_compare(self.amount, plan.amount_outstanding, precision_rounding=rounding) > 0:
            raise UserError(_(
                "The amount received (%(amount)s) is more than the outstanding balance (%(out)s).",
                amount=plan._fmt(self.amount), out=plan._fmt(plan.amount_outstanding)))
        Payment = self.env['account.payment'].with_company(plan.company_id)
        if not self.payment_method_line_id.payment_account_id:
            # make sure a journal entry is generated so the bank/outstanding account is hit
            Payment = Payment.with_context(force_payment_move=True)
        payment = Payment.create(self._prepare_payment_vals())
        payment.action_post()
        payment.ppt_balance_after = plan.amount_outstanding
        plan.message_post(body=_(
            "Payment of %(amount)s received via %(method)s (%(journal)s). Receipt %(receipt)s. "
            "Outstanding balance: %(balance)s.",
            amount=plan._fmt(self.amount), method=self.payment_method_line_id.name,
            journal=self.journal_id.name, receipt=payment.ppt_receipt_number or payment.name,
            balance=plan._fmt(plan.amount_outstanding)))
        if self.send_receipt and plan.partner_id.email:
            template = self.env.ref('property_payment_tracker.mail_template_ppt_receipt', raise_if_not_found=False)
            if template:
                payment.message_post_with_source(template, subtype_xmlid='mail.mt_comment')
        return payment

    def action_create_payment(self):
        payment = self._create_payment()
        return {
            'type': 'ir.actions.act_window',
            'res_model': 'property.payment.plan',
            'res_id': self.plan_id.id,
            'view_mode': 'form',
            'views': [(False, 'form')],
            'target': 'current',
            'context': {'ppt_last_payment_id': payment.id},
        } if self.env.context.get('ppt_open_plan') else {'type': 'ir.actions.act_window_close'}

    def action_create_payment_print(self):
        payment = self._create_payment()
        return self.env.ref('property_payment_tracker.action_report_ppt_receipt').report_action(payment)
