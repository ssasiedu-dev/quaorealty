# -*- coding: utf-8 -*-
from odoo import api, fields, models


class NextRoomExpense(models.Model):
    _inherit = 'next.room.expense'

    include_in_cam = fields.Boolean(
        string='Counts Against CAM Fees', compute='_compute_include_in_cam', store=True, readonly=False,
        precompute=True,
        help='Include this expense in the CAM reports (CAM fee vs expenses, Administration & '
             'Operations). On by default for property expenses, off for room expenses.')
    shared_expense_id = fields.Many2one('next.cam.shared.expense', string='Shared Expense',
                                        readonly=True, ondelete='cascade', index=True)

    @api.depends('scope')
    def _compute_include_in_cam(self):
        for exp in self:
            exp.include_in_cam = exp.scope == 'property'

    def _cam_amounts(self, period):
        """(local currency amount, CAM currency amount) of this expense for a
        CAM period. Local <-> CAM uses the period's own exchange rate (the rate
        on the report); any other currency goes through Odoo's rates to local
        first."""
        self.ensure_one()
        company = period.company_id
        local, cam, rate = period.local_currency_id, period.cam_currency_id, period.exchange_rate or 1.0
        cur = self.currency_id or local
        amount = self.amount or 0.0
        if cam == local:
            value = amount if cur == local else cur._convert(amount, local, company, self.date or period.date_from)
            return value, value
        if cur == cam:
            return amount * rate, amount
        if cur == local:
            return amount, amount / rate
        value = cur._convert(amount, local, company, self.date or period.date_from)
        return value, value / rate
