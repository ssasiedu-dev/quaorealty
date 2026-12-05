# -*- coding: utf-8 -*-
from odoo import _, api, fields, models
from odoo.exceptions import UserError, ValidationError


class NextCamSharedExpense(models.Model):
    """A cost incurred once for several properties - e.g. the general staff
    salary paid from head office - split across them as property expenses
    so each property's CAM report carries its share."""
    _name = 'next.cam.shared.expense'
    _description = 'Shared Property Expense'
    _inherit = ['mail.thread']
    _order = 'date desc, id desc'

    name = fields.Char(string='Description', required=True)
    date = fields.Date(required=True, default=fields.Date.context_today)
    period_month = fields.Selection([(str(i), str(i)) for i in range(1, 13)], required=True,
                                    default=lambda self: str(fields.Date.today().month))
    period_year = fields.Char(required=True, default=lambda self: str(fields.Date.today().year))
    category_id = fields.Many2one('next.expense.category', string='Category', required=True)
    company_id = fields.Many2one('res.company', required=True, default=lambda self: self.env.company)
    currency_id = fields.Many2one('res.currency', required=True,
                                  default=lambda self: self.env.company._next_currency())
    amount_total = fields.Monetary(string='Total Amount', required=True)
    property_ids = fields.Many2many('next.property', string='Shared By', required=True,
                                    domain=[('cam_enabled', '=', True)])
    split_method = fields.Selection([
        ('equal', 'Equally per property'),
        ('units', 'In proportion to billable units'),
    ], default='equal', required=True)
    receipt_file = fields.Binary(string='Receipt', attachment=True, copy=False)
    receipt_filename = fields.Char(copy=False)
    expense_ids = fields.One2many('next.room.expense', 'shared_expense_id', string='Property Shares')
    state = fields.Selection([('draft', 'Draft'), ('allocated', 'Allocated')], default='draft',
                             required=True, tracking=True, copy=False)

    @api.onchange('date')
    def _onchange_date(self):
        if self.date:
            self.period_month = str(self.date.month)
            self.period_year = str(self.date.year)

    @api.constrains('amount_total')
    def _check_amount(self):
        for rec in self:
            if rec.amount_total <= 0:
                raise ValidationError(_('The amount must be greater than zero.'))

    def _compute_shares(self):
        self.ensure_one()
        props = self.property_ids
        if self.split_method == 'units':
            weights = {p.id: p.cam_unit_count for p in props}
            if not sum(weights.values()):
                raise UserError(_('None of the selected properties has billable units.'))
        else:
            weights = {p.id: 1 for p in props}
        total_weight = sum(weights.values())
        shares, allocated = {}, 0.0
        for i, prop in enumerate(props):
            if i == len(props) - 1:
                share = self.currency_id.round(self.amount_total - allocated)  # rounding remainder
            else:
                share = self.currency_id.round(self.amount_total * weights[prop.id] / total_weight)
            shares[prop] = share
            allocated += share
        return shares

    def action_allocate(self):
        Expense = self.env['next.room.expense']
        for rec in self:
            if rec.state != 'draft':
                continue
            if not rec.property_ids:
                raise UserError(_('Choose the properties sharing this expense.'))
            vals_list = []
            for prop, share in rec._compute_shares().items():
                if not share:
                    continue
                vals_list.append({
                    'scope': 'property',
                    'property_id': prop.id,
                    'date': rec.date,
                    'period_month': rec.period_month,
                    'period_year': rec.period_year,
                    'category_id': rec.category_id.id,
                    'amount': share,
                    'currency_id': rec.currency_id.id,
                    'description': _('%s (shared)', rec.name),
                    'include_in_cam': True,
                    'shared_expense_id': rec.id,
                    'receipt_file': rec.receipt_file,
                    'receipt_filename': rec.receipt_filename,
                })
            Expense.create(vals_list)
            rec.state = 'allocated'
        return True

    def action_reset(self):
        for rec in self:
            rec.expense_ids.unlink()
            rec.state = 'draft'
        return True
