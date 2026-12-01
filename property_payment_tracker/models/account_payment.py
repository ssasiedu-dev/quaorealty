# -*- coding: utf-8 -*-
import base64
import io
import logging

from odoo import _, api, Command, fields, models
from odoo.tools import format_amount

_logger = logging.getLogger(__name__)


class AccountPayment(models.Model):
    _inherit = 'account.payment'

    property_plan_id = fields.Many2one(
        'property.payment.plan', string="Property Payment Plan", index='btree_not_null',
        copy=False, check_company=True,
        domain="[('partner_id', '=', partner_id), ('state', 'in', ('running', 'completed'))]",
        help="Link this customer payment to a property payment plan so it counts "
             "towards the customer's installments.")
    property_id = fields.Many2one(related='property_plan_id.property_id', store=True, string="Property")
    ppt_receipt_number = fields.Char(string="Receipt No.", copy=False, readonly=True, index='btree_not_null')
    ppt_note = fields.Char(string="Payment Note")
    ppt_received_by_id = fields.Many2one('res.users', string="Received By", copy=False,
                                         default=lambda self: self.env.user)
    ppt_plan_currency_id = fields.Many2one(related='property_plan_id.currency_id', string="Plan Currency")
    ppt_manual_rate = fields.Float(
        string="Agreed Exchange Rate", digits=(12, 6), copy=False,
        help="Rate confirmed with the customer when the money was received: units of the payment "
             "currency for one unit of the plan currency (e.g. 1 USD = 15.50 GHS). "
             "Leave empty to use Odoo's rate on the payment date.")
    ppt_exchange_rate = fields.Float(
        string="Exchange Rate", digits=(12, 6), compute='_compute_ppt_exchange_rate', store=True,
        help="Rate used to credit the plan: units of the payment currency for one unit of the plan currency.")
    ppt_plan_amount = fields.Monetary(
        string="Credited to Plan", currency_field='ppt_plan_currency_id', copy=False,
        compute='_compute_ppt_plan_amount', store=True,
        help="Amount of this payment counted towards the payment plan, in the plan currency.")
    ppt_is_foreign = fields.Boolean(compute='_compute_ppt_plan_amount', store=True,
                                    string="Paid in Another Currency")
    ppt_balance_after = fields.Monetary(string="Balance After Payment", copy=False, readonly=True,
                                        currency_field='ppt_plan_currency_id')

    @api.depends('currency_id', 'date', 'ppt_manual_rate', 'property_plan_id.currency_id', 'company_id')
    def _compute_ppt_exchange_rate(self):
        for pay in self:
            plan_ccy = pay.property_plan_id.currency_id
            if not plan_ccy or not pay.currency_id or plan_ccy == pay.currency_id:
                pay.ppt_exchange_rate = 1.0
            elif pay.ppt_manual_rate > 0:
                pay.ppt_exchange_rate = pay.ppt_manual_rate
            else:
                pay.ppt_exchange_rate = self.env['res.currency']._get_conversion_rate(
                    plan_ccy, pay.currency_id, pay.company_id or self.env.company,
                    pay.date or fields.Date.context_today(pay))

    @api.depends('amount', 'currency_id', 'ppt_exchange_rate', 'property_plan_id.currency_id')
    def _compute_ppt_plan_amount(self):
        for pay in self:
            plan_ccy = pay.property_plan_id.currency_id
            if not plan_ccy:
                pay.ppt_plan_amount = 0.0
                pay.ppt_is_foreign = False
            elif pay.currency_id == plan_ccy:
                pay.ppt_plan_amount = pay.amount
                pay.ppt_is_foreign = False
            else:
                rate = pay.ppt_exchange_rate or 1.0
                pay.ppt_plan_amount = plan_ccy.round(pay.amount / rate)
                pay.ppt_is_foreign = True

    def _ppt_rate_label(self):
        """'1 USD = 15.500000 GHS' style text for receipts and statements."""
        self.ensure_one()
        if not self.ppt_is_foreign:
            return ''
        return '1 %s = %s %s' % (self.ppt_plan_currency_id.name,
                                 ('%.6f' % self.ppt_exchange_rate).rstrip('0').rstrip('.'),
                                 self.currency_id.name)

    def _ppt_amount_text(self):
        """Amount received, plus what it is worth in the plan currency when paid in another currency."""
        self.ensure_one()
        text = format_amount(self.env, self.amount, self.currency_id)
        if self.ppt_is_foreign:
            text += _(" (= %(plan)s at %(rate)s)",
                      plan=format_amount(self.env, self.ppt_plan_amount, self.ppt_plan_currency_id),
                      rate=self._ppt_rate_label())
        return text

    def _ppt_reconcile_with_invoice(self):
        """Match the payment with the plan's invoice so the invoice shows as (partially) paid."""
        for pay in self:
            invoice = pay.property_plan_id.invoice_id
            if not invoice or invoice.state != 'posted' or not pay.move_id:
                continue
            domain = [
                ('parent_state', '=', 'posted'),
                ('account_type', 'in', ('asset_receivable', 'liability_payable')),
                ('reconciled', '=', False),
            ]
            pay_lines = pay.move_id.line_ids.filtered_domain(domain)
            inv_lines = invoice.line_ids.filtered_domain(domain)
            for account in pay_lines.account_id:
                (pay_lines + inv_lines).filtered_domain(
                    [('account_id', '=', account.id), ('reconciled', '=', False)]).reconcile()
            invoice.matched_payment_ids = [Command.link(pay.id)]

    def _ppt_assign_receipt_number(self):
        for pay in self.filtered(lambda p: p.property_plan_id and not p.ppt_receipt_number):
            pay.ppt_receipt_number = self.env['ir.sequence'].with_company(pay.company_id).next_by_code(
                'property.payment.receipt', sequence_date=pay.date) or pay.name

    def write(self, vals):
        plans_before = self.property_plan_id
        res = super().write(vals)
        if {'state', 'amount', 'property_plan_id', 'date', 'currency_id', 'ppt_manual_rate'} & set(vals):
            plans = plans_before | self.property_plan_id
            if plans:
                if vals.get('state') in ('in_process', 'paid'):
                    self._ppt_assign_receipt_number()
                plans._ppt_check_completion()
        return res

    def action_post(self):
        res = super().action_post()
        linked = self.filtered('property_plan_id')
        if linked:
            linked._ppt_assign_receipt_number()
            linked._ppt_reconcile_with_invoice()
            linked.property_plan_id._ppt_check_completion()
        return res

    # ------------------------------------------------------------------
    # Receipt helpers
    # ------------------------------------------------------------------
    def _ppt_amount_in_words(self):
        self.ensure_one()
        try:
            return self.currency_id.with_context(lang=self.partner_id.lang or self.env.lang).amount_to_text(self.amount)
        except Exception:  # noqa: BLE001 - num2words may not support every language
            return self.currency_id.amount_to_text(self.amount)

    def _ppt_receipt_values(self):
        """Figures shown on the receipt, as they stood right after this payment."""
        self.ensure_one()
        plan = self.property_plan_id
        if not plan:
            return {}
        payments = plan._get_posted_payments()
        upto = payments.filtered(lambda p: (p.date, p.id) <= (self.date, self.id))
        paid_to_date = sum(upto.mapped('ppt_plan_amount'))
        balance = max(plan.contract_amount - paid_to_date, 0.0)
        open_lines = plan._get_open_lines()
        nxt = open_lines.filtered(lambda l: l.due_date >= fields.Date.context_today(self))[:1] or open_lines[:1]
        return {
            'plan': plan,
            'paid_to_date': paid_to_date,
            'balance': balance,
            'next_line': nxt,
            'amount_words': self._ppt_amount_in_words(),
            'is_foreign': self.ppt_is_foreign,
            'plan_amount': self.ppt_plan_amount,
            'rate_label': self._ppt_rate_label(),
            'progress': (100.0 * paid_to_date / plan.contract_amount) if plan.contract_amount else 0.0,
        }

    def _ppt_qr_data_uri(self):
        """QR code embedded in the receipt (generated locally, no extra HTTP request)."""
        self.ensure_one()
        text = "%s\nReceipt: %s\nCustomer: %s\nAmount: %s\nDate: %s\nRef: %s" % (
            self.company_id.name, self.ppt_receipt_number or self.name, self.partner_id.name,
            format_amount(self.env, self.amount, self.currency_id), self.date, self.name)
        try:
            import qrcode  # noqa: PLC0415 - part of Odoo's requirements
            img = qrcode.make(text, box_size=6, border=1)
            buf = io.BytesIO()
            img.save(buf, format='PNG')
            return 'data:image/png;base64,%s' % base64.b64encode(buf.getvalue()).decode()
        except Exception:  # noqa: BLE001
            _logger.info("Could not build the receipt QR code locally, falling back to /report/barcode")
            from urllib.parse import quote_plus  # noqa: PLC0415
            return '/report/barcode/?barcode_type=QR&value=%s&width=110&height=110' % quote_plus(text)

    def action_ppt_print_receipt(self):
        return self.env.ref('property_payment_tracker.action_report_ppt_receipt').report_action(self)

    def action_ppt_send_receipt(self):
        self.ensure_one()
        template = self.env.ref('property_payment_tracker.mail_template_ppt_receipt', raise_if_not_found=False)
        return {
            'name': _("Send Receipt"),
            'type': 'ir.actions.act_window',
            'res_model': 'mail.compose.message',
            'view_mode': 'form',
            'views': [(False, 'form')],
            'target': 'new',
            'context': {
                'default_model': 'account.payment',
                'default_res_ids': self.ids,
                'default_template_id': template.id if template else False,
                'default_composition_mode': 'comment',
                'force_email': True,
            },
        }
