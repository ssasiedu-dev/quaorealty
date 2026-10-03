# -*- coding: utf-8 -*-
from odoo import fields, models


class AccountMove(models.Model):
    _inherit = 'account.move'

    property_plan_id = fields.Many2one('property.payment.plan', string="Property Payment Plan",
                                       index='btree_not_null', copy=False, readonly=True)
