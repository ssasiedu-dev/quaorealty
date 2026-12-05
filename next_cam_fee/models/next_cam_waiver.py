# -*- coding: utf-8 -*-
from odoo import _, api, fields, models
from odoo.exceptions import UserError, ValidationError


class NextCamWaiver(models.Model):
    """CAM fees written off for a homeowner (e.g. a discount agreed by
    management, or fees waived as part of a settlement). Only an approved
    waiver reduces what the unit owes; it is listed on the monthly report's
    "CAM fees waived off" page for the month it is dated in."""
    _name = 'next.cam.waiver'
    _description = 'CAM Fee Waiver'
    _inherit = ['mail.thread', 'mail.activity.mixin']
    _order = 'date desc, id desc'

    name = fields.Char(string='Reference', default='/', readonly=True, copy=False)
    date = fields.Date(required=True, default=fields.Date.context_today, tracking=True)
    room_id = fields.Many2one('next.room', string='Apartment', required=True, tracking=True,
                              domain=[('property_id.cam_enabled', '=', True)])
    property_id = fields.Many2one(related='room_id.property_id', store=True, index=True)
    room_type_id = fields.Many2one(related='room_id.room_type_id', store=True, string='Apartment Type')
    company_id = fields.Many2one(related='property_id.company_id', store=True)
    currency_id = fields.Many2one(related='property_id.cam_currency_id', store=True, string='Currency')
    partner_id = fields.Many2one('res.partner', string='Homeowner', compute='_compute_partner_id',
                                 store=True, readonly=False, precompute=True)
    period_id = fields.Many2one('next.cam.period', string='Period', compute='_compute_period_id',
                                store=True, index=True)
    amount = fields.Monetary(required=True, tracking=True)
    reason = fields.Text(required=True)
    document_file = fields.Binary(string='Approval Document', attachment=True, copy=False)
    document_filename = fields.Char(copy=False)
    state = fields.Selection([
        ('draft', 'To Approve'),
        ('approved', 'Approved'),
        ('cancelled', 'Cancelled'),
    ], default='draft', required=True, tracking=True, copy=False)
    approved_by_id = fields.Many2one('res.users', string='Approved By', readonly=True, copy=False)
    approved_date = fields.Date(readonly=True, copy=False)

    @api.depends('room_id')
    def _compute_partner_id(self):
        for waiver in self:
            if waiver.room_id and not waiver.partner_id:
                waiver.partner_id = waiver.room_id.owner_id

    @api.depends('date', 'company_id')
    def _compute_period_id(self):
        Period = self.env['next.cam.period']
        for waiver in self:
            waiver.period_id = Period._find_for_date(waiver.date, waiver.company_id or self.env.company)

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get('name', '/') == '/':
                vals['name'] = self.env['ir.sequence'].next_by_code('next.cam.waiver') or '/'
        return super().create(vals_list)

    @api.constrains('amount')
    def _check_amount(self):
        for waiver in self:
            if waiver.amount <= 0:
                raise ValidationError(_('The waived amount must be greater than zero.'))

    def action_approve(self):
        if not self.env.su and not self.env.user.has_group('next_base.group_next_manager'):
            raise UserError(_('Only management can approve a CAM fee waiver.'))
        for waiver in self:
            if waiver.period_id.state == 'closed':
                raise UserError(_('%s is closed.', waiver.period_id.name))
        self.filtered(lambda w: w.state == 'draft').write({
            'state': 'approved', 'approved_by_id': self.env.user.id,
            'approved_date': fields.Date.context_today(self)})
        return True

    def action_cancel(self):
        for waiver in self:
            if waiver.period_id.state == 'closed':
                raise UserError(_('%s is closed.', waiver.period_id.name))
        self.write({'state': 'cancelled'})

    def action_draft(self):
        self.filtered(lambda w: w.state == 'cancelled').write({'state': 'draft'})

    def unlink(self):
        if any(w.state == 'approved' for w in self):
            raise UserError(_('Cancel an approved waiver instead of deleting it.'))
        return super().unlink()
