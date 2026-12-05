# -*- coding: utf-8 -*-
from odoo import fields, models

LEGACY_CATEGORIES = [
    ('utilities', 'Utilities'),
    ('repairs', 'Repairs'),
    ('supplies', 'Supplies'),
    ('commissions', 'Commissions'),
    ('overhead', 'Overhead'),
    ('other', 'Other'),
]


class NextExpenseCategory(models.Model):
    """Expense line items as they appear on the monthly Administration &
    Operations report (Electricity - Common Areas, Water Treatment, Lift,
    Salaries and Wages...), grouped into report sections. Configurable so
    each property manager can add the lines their buildings actually have."""
    _name = 'next.expense.category'
    _description = 'Expense Category'
    _order = 'section, sequence, name'

    name = fields.Char(required=True, translate=True)
    sequence = fields.Integer(default=10)
    section = fields.Selection([
        ('operations', 'Utilities & Operations'),
        ('payroll', 'Salaries / Wages'),
        ('other', 'Other'),
    ], required=True, default='operations',
        help='Report section this line is listed and sub-totalled under.')
    legacy_category = fields.Selection(
        LEGACY_CATEGORIES, string='Expense Type', required=True, default='other',
        help='Broad type used by the older room-expense reports (Utilities, Repairs, ...).')
    active = fields.Boolean(default=True)
    company_id = fields.Many2one('res.company', help='Leave empty to share across companies.')

    _name_section_uniq = models.Constraint(
        'unique(name, section, company_id)',
        'An expense category with this name already exists in this section.',
    )
