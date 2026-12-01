# -*- coding: utf-8 -*-
from odoo import fields, models


class ResConfigSettings(models.TransientModel):
    _inherit = 'res.config.settings'

    ppt_currency_id = fields.Many2one(related='company_id.ppt_currency_id', readonly=False)
    ppt_grace_days = fields.Integer(related='company_id.ppt_grace_days', readonly=False)
    ppt_accounting_mode = fields.Selection(related='company_id.ppt_accounting_mode', readonly=False)
    ppt_sale_product_id = fields.Many2one(related='company_id.ppt_sale_product_id', readonly=False)
    ppt_advance_account_id = fields.Many2one(related='company_id.ppt_advance_account_id', readonly=False)
    ppt_default_journal_id = fields.Many2one(related='company_id.ppt_default_journal_id', readonly=False)
    ppt_auto_reminder = fields.Boolean(related='company_id.ppt_auto_reminder', readonly=False)
    ppt_reminder_days_before = fields.Integer(related='company_id.ppt_reminder_days_before', readonly=False)
    ppt_remind_on_due_date = fields.Boolean(related='company_id.ppt_remind_on_due_date', readonly=False)
    ppt_overdue_interval = fields.Integer(related='company_id.ppt_overdue_interval', readonly=False)
    ppt_send_receipt_by_email = fields.Boolean(related='company_id.ppt_send_receipt_by_email', readonly=False)
    ppt_director_ids = fields.Many2many(related='company_id.ppt_director_ids', readonly=False)
    ppt_director_report_day = fields.Integer(related='company_id.ppt_director_report_day', readonly=False)
    ppt_director_report_auto = fields.Boolean(related='company_id.ppt_director_report_auto', readonly=False)
