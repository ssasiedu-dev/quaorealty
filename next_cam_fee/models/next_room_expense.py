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

    def _amount_in_local(self, company, date=None):
        """Amount in the company (local) currency."""
        self.ensure_one()
        local = company.currency_id
        if not self.currency_id or self.currency_id == local:
            return self.amount
        return self.currency_id._convert(self.amount, local, company, date or self.date or fields.Date.today())
