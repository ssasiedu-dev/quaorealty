# -*- coding: utf-8 -*-
from odoo import _, api, fields, models
from odoo.exceptions import UserError
from odoo.tools import float_compare, format_amount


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

    payment_currency_id = fields.Many2one(
        'res.currency', string="Paid In", required=True,
        compute='_compute_payment_currency_id', store=True, readonly=False, precompute=True,
        domain="[('active', '=', True)]",
        help="Currency the customer actually paid in (e.g. GHS for a property priced in USD).")
    prev_currency_id = fields.Many2one('res.currency', help="Technical: currency the amount was last typed in.")
    journal_currency_id = fields.Many2one(related='journal_id.currency_id', string="Journal Currency")
    plan_currency_name = fields.Char(related='currency_id.name', string="Plan Currency Code")
    payment_currency_name = fields.Char(related='payment_currency_id.name', string="Paid In Code")
    is_foreign = fields.Boolean(compute='_compute_is_foreign')
    amount = fields.Monetary(string="Amount Received", required=True, currency_field='payment_currency_id')
    payment_date = fields.Date(string="Payment Date", required=True, default=fields.Date.context_today)
    exchange_rate = fields.Float(
        string="Exchange Rate", digits=(12, 6),
        compute='_compute_exchange_rate', store=True, readonly=False, precompute=True,
        help="Units of the currency received for one unit of the plan currency "
             "(e.g. 1 USD = 15.50 GHS). Defaults to Odoo's rate for the payment date; "
             "change it to the rate agreed with the customer.")
    odoo_rate = fields.Float(string="Odoo Rate", digits=(12, 6), compute='_compute_odoo_rate')
    amount_plan = fields.Monetary(string="Credited to Plan", compute='_compute_amount_plan',
                                  currency_field='currency_id',
                                  help="Amount counted towards the payment plan, in the plan currency.")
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
            journal = plan.company_id.ppt_default_journal_id or self.env['account.journal'].search(
                [('type', '=', 'bank'), ('company_id', '=', plan.company_id.id)], limit=1)
            if journal:
                res['journal_id'] = journal.id
            if not res.get('amount'):
                # suggest the amount due, expressed in the currency the money will be received in
                due = plan.amount_due or plan.next_due_amount or plan.amount_outstanding
                pay_ccy = self._ppt_default_payment_currency(plan, journal)
                rate = self._ppt_odoo_rate(plan, pay_ccy, res.get('payment_date') or fields.Date.context_today(self))
                res['amount'] = pay_ccy.round(due * rate) if pay_ccy else due
                res['prev_currency_id'] = pay_ccy.id
            res['send_receipt'] = bool(plan.company_id.ppt_send_receipt_by_email and plan.partner_id.email)
        return res

    # ------------------------------------------------------------------
    # Currency
    # ------------------------------------------------------------------
    @api.model
    def _ppt_default_payment_currency(self, plan, journal):
        """Money lands in the journal's bank/cash account: default to its currency."""
        return journal.currency_id or plan.company_id.currency_id or plan.currency_id

    @api.model
    def _ppt_odoo_rate(self, plan, pay_currency, date):
        if not plan or not pay_currency or pay_currency == plan.currency_id:
            return 1.0
        return self.env['res.currency']._get_conversion_rate(
            plan.currency_id, pay_currency, plan.company_id, date or fields.Date.context_today(self))

    @api.depends('journal_id', 'plan_id')
    def _compute_payment_currency_id(self):
        for wiz in self:
            if wiz.journal_id.currency_id:
                wiz.payment_currency_id = wiz.journal_id.currency_id
            elif not wiz.payment_currency_id and wiz.plan_id:
                wiz.payment_currency_id = wiz._ppt_default_payment_currency(wiz.plan_id, wiz.journal_id)

    @api.depends('payment_currency_id', 'currency_id')
    def _compute_is_foreign(self):
        for wiz in self:
            wiz.is_foreign = bool(wiz.payment_currency_id and wiz.currency_id
                                  and wiz.payment_currency_id != wiz.currency_id)

    @api.depends('payment_currency_id', 'payment_date', 'plan_id')
    def _compute_odoo_rate(self):
        for wiz in self:
            wiz.odoo_rate = wiz._ppt_odoo_rate(wiz.plan_id, wiz.payment_currency_id, wiz.payment_date)

    @api.depends('payment_currency_id', 'payment_date', 'plan_id')
    def _compute_exchange_rate(self):
        for wiz in self:
            wiz.exchange_rate = wiz._ppt_odoo_rate(wiz.plan_id, wiz.payment_currency_id, wiz.payment_date)

    @api.depends('amount', 'exchange_rate', 'payment_currency_id', 'currency_id')
    def _compute_amount_plan(self):
        for wiz in self:
            if not wiz.is_foreign:
                wiz.amount_plan = wiz.amount or 0.0
            elif wiz.exchange_rate > 0:
                wiz.amount_plan = wiz.currency_id.round((wiz.amount or 0.0) / wiz.exchange_rate)
            else:
                wiz.amount_plan = 0.0

    @api.onchange('payment_currency_id')
    def _onchange_payment_currency_id(self):
        """Keep the same value when switching currency (e.g. USD 1,000 -> GHS 15,500)."""
        old = self.prev_currency_id
        new = self.payment_currency_id
        if self.amount and old and new and old != new:
            plan_value = self.amount / (self._ppt_odoo_rate(self.plan_id, old, self.payment_date) or 1.0)
            self.amount = new.round(plan_value * self._ppt_odoo_rate(self.plan_id, new, self.payment_date))
        self.prev_currency_id = new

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
            residual = self.schedule_line_id.amount_residual
            if self.is_foreign and self.exchange_rate:
                self.amount = self.payment_currency_id.round(residual * self.exchange_rate)
            else:
                self.amount = residual

    @api.depends('amount_plan', 'plan_id')
    def _compute_balance_after(self):
        for wiz in self:
            plan = wiz.plan_id
            wiz.balance_after = max(plan.amount_outstanding - (wiz.amount_plan or 0.0), 0.0)
            remaining = wiz.amount_plan or 0.0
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
            'currency_id': self.payment_currency_id.id,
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
        if self.is_foreign:
            # Keep the rate agreed at the counter only when it differs from Odoo's rate,
            # otherwise let the payment follow Odoo's rate for its date.
            if float_compare(self.exchange_rate, self.odoo_rate, precision_digits=6) != 0:
                vals['ppt_manual_rate'] = self.exchange_rate
        if plan.company_id.ppt_accounting_mode == 'advance' and plan.company_id.ppt_advance_account_id:
            vals['destination_account_id'] = plan.company_id.ppt_advance_account_id.id
        return vals

    def _create_payment(self):
        self.ensure_one()
        plan = self.plan_id
        if self.amount <= 0:
            raise UserError(_("The amount received must be positive."))
        if self.is_foreign and self.exchange_rate <= 0:
            raise UserError(_("Enter the exchange rate between %(plan)s and %(paid)s (e.g. 1 %(plan)s = 15.50 %(paid)s).",
                              plan=plan.currency_id.name, paid=self.payment_currency_id.name))
        if self.journal_id.currency_id and self.journal_id.currency_id != self.payment_currency_id:
            raise UserError(_(
                "The journal %(journal)s only accepts %(ccy)s. Pick another journal or record the payment in %(ccy)s.",
                journal=self.journal_id.name, ccy=self.journal_id.currency_id.name))
        rounding = plan.currency_id.rounding or 0.01
        if float_compare(self.amount_plan, plan.amount_outstanding, precision_rounding=rounding) > 0:
            raise UserError(_(
                "The amount received (%(amount)s) is more than the outstanding balance (%(out)s).",
                amount=self._ppt_amount_text(), out=plan._fmt(plan.amount_outstanding)))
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
            amount=payment._ppt_amount_text(), method=self.payment_method_line_id.name,
            journal=self.journal_id.name, receipt=payment.ppt_receipt_number or payment.name,
            balance=plan._fmt(plan.amount_outstanding)))
        if self.send_receipt and plan.partner_id.email:
            template = self.env.ref('property_payment_tracker.mail_template_ppt_receipt', raise_if_not_found=False)
            if template:
                payment.message_post_with_source(template, subtype_xmlid='mail.mt_comment')
        return payment

    def _ppt_amount_text(self):
        """'GH₵ 15,500.00 (= $ 1,000.00 at 1 USD = 15.5 GHS)' or just the amount."""
        self.ensure_one()
        text = format_amount(self.env, self.amount, self.payment_currency_id)
        if self.is_foreign:
            text += _(" (= %(plan)s at 1 %(pc)s = %(rate)s %(cc)s)",
                      plan=self.plan_id._fmt(self.amount_plan), pc=self.currency_id.name,
                      rate=('%.6f' % self.exchange_rate).rstrip('0').rstrip('.'),
                      cc=self.payment_currency_id.name)
        return text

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
