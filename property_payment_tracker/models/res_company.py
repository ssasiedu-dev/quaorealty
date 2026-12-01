# -*- coding: utf-8 -*-
from odoo import api, fields, models


class ResCompany(models.Model):
    _inherit = 'res.company'

    ppt_currency_id = fields.Many2one(
        'res.currency', string="Property Pricing Currency",
        help="Currency in which properties are priced by default (e.g. USD), and in which the "
             "dashboard, director report and customer totals are shown. Leave empty to use the "
             "company currency. Each property and payment plan can still use its own currency.")
    ppt_grace_days = fields.Integer(
        string="Grace Period (days)", default=0,
        help="Number of days after the due date before an unpaid installment "
             "is flagged as Default.")
    ppt_accounting_mode = fields.Selection(
        [('invoice', "Invoice the selling price when the plan is confirmed"),
         ('advance', "Record installments as customer advances (no invoice)")],
        string="Accounting Mode", default='invoice', required=True)
    ppt_sale_product_id = fields.Many2one(
        'product.product', string="Property Sale Product",
        help="Product used on the customer invoice created when a payment "
             "plan is confirmed. Its income account and taxes are used.")
    ppt_advance_account_id = fields.Many2one(
        'account.account', string="Customer Advance Account",
        help="When installments are recorded as advances, payments are "
             "credited to this account instead of the customer receivable.")
    ppt_default_journal_id = fields.Many2one(
        'account.journal', string="Default Payment Journal",
        domain="[('type', 'in', ('bank', 'cash'))]")
    ppt_auto_reminder = fields.Boolean(string="Automatic Reminders", default=True)
    ppt_reminder_days_before = fields.Integer(
        string="Remind Days Before Due Date", default=7)
    ppt_remind_on_due_date = fields.Boolean(string="Remind on Due Date", default=True)
    ppt_overdue_interval = fields.Integer(
        string="Repeat Default Notice Every (days)", default=7)
    ppt_send_receipt_by_email = fields.Boolean(
        string="Email Receipt Automatically", default=True)
    ppt_director_ids = fields.Many2many(
        'res.partner', 'res_company_ppt_director_rel', 'company_id', 'partner_id',
        string="Report Recipients (Directors)")
    ppt_director_report_day = fields.Integer(
        string="Send Director Report on Day", default=25,
        help="Day of the month on which the monthly director report is sent "
             "automatically (capped to the last day of short months).")
    ppt_director_report_auto = fields.Boolean(
        string="Send Director Report Automatically", default=True)

    def _ppt_currency(self):
        """Pricing / reporting currency of the property module for this company."""
        self.ensure_one()
        return self.ppt_currency_id or self.currency_id

    @api.model
    def _ppt_set_default_sale_product(self):
        product = self.env.ref('property_payment_tracker.product_property_sale', raise_if_not_found=False)
        if product:
            companies = self.sudo().with_context(active_test=False).search([('ppt_sale_product_id', '=', False)])
            companies.write({'ppt_sale_product_id': product.id})
        return True
