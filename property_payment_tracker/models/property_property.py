# -*- coding: utf-8 -*-
from odoo import _, api, fields, models
from odoo.exceptions import ValidationError



class PropertyProperty(models.Model):
    _name = 'property.property'
    _description = 'Property'
    _inherit = ['mail.thread', 'mail.activity.mixin', 'image.mixin']
    _order = 'project_id, name'
    _rec_names_search = ['name', 'code', 'project_id.name']

    name = fields.Char(string="Property", required=True, tracking=True,
                       help="e.g. Block A - House 12")
    code = fields.Char(string="Reference", copy=False, readonly=True, default=lambda self: _('New'))
    project_id = fields.Many2one('property.project', string="Project / Estate", tracking=True, index=True)
    type_id = fields.Many2one('property.type', string="Type", tracking=True)
    company_id = fields.Many2one('res.company', required=True, default=lambda self: self.env.company)
    currency_id = fields.Many2one(
        'res.currency', string="Currency", required=True, tracking=True,
        compute='_compute_currency_id', store=True, readonly=False, precompute=True,
        help="Currency the property is priced in (e.g. USD), even if the company books in GHS.")
    selling_price = fields.Monetary(string="Selling Price", required=True, tracking=True)
    partner_id = fields.Many2one(
        'res.partner', string="Assigned Customer", tracking=True, index=True,
        help="The customer this property has been assigned / sold to.")
    sales_manager_id = fields.Many2one('res.users', string="Sales Manager", tracking=True)
    state = fields.Selection(
        [('available', "Available"), ('reserved', "Reserved"), ('sold', "Sold")],
        default='available', required=True, tracking=True, string="Availability")
    size = fields.Float(string="Size")
    size_uom = fields.Selection(
        [('sqm', "m²"), ('sqft', "ft²"), ('plot', "Plot(s)"), ('acre', "Acre(s)")],
        default='sqm', string="Unit")
    bedrooms = fields.Integer()
    bathrooms = fields.Integer()
    address = fields.Char(string="Location / Address")
    description = fields.Html()
    color = fields.Integer()
    active = fields.Boolean(default=True)

    plan_ids = fields.One2many('property.payment.plan', 'property_id', string="Payment Plans")
    active_plan_id = fields.Many2one('property.payment.plan', compute='_compute_active_plan',
                                     string="Current Payment Plan", store=True)
    plan_currency_id = fields.Many2one(related='active_plan_id.currency_id', string="Plan Currency")
    amount_paid = fields.Monetary(related='active_plan_id.amount_paid', string="Paid to Date",
                                  currency_field='plan_currency_id')
    amount_outstanding = fields.Monetary(related='active_plan_id.amount_outstanding', string="Outstanding",
                                         currency_field='plan_currency_id')
    amount_default = fields.Monetary(related='active_plan_id.amount_default', string="In Default",
                                     currency_field='plan_currency_id')
    payment_progress = fields.Float(related='active_plan_id.payment_progress', string="Progress")
    payment_status = fields.Selection(related='active_plan_id.payment_status', string="Payment Status")
    plan_count = fields.Integer(compute='_compute_plan_count')

    _code_uniq = models.Constraint('unique (code, company_id)', "The property reference must be unique.")

    @api.depends('company_id')
    def _compute_currency_id(self):
        for prop in self:
            if not prop.currency_id:
                prop.currency_id = (prop.company_id or self.env.company)._ppt_currency()

    @api.depends('plan_ids.state')
    def _compute_active_plan(self):
        for prop in self:
            plans = prop.plan_ids.filtered(lambda p: p.state in ('running', 'completed', 'draft'))
            prop.active_plan_id = plans.sorted(
                lambda p: ({'running': 0, 'completed': 1, 'draft': 2}[p.state], -(p._origin.id or 0)))[:1]

    def _compute_plan_count(self):
        for prop in self:
            prop.plan_count = len(prop.plan_ids)

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if not vals.get('code') or vals.get('code') == _('New'):
                vals['code'] = self.env['ir.sequence'].next_by_code('property.property') or _('New')
        return super().create(vals_list)

    @api.depends('name', 'code', 'project_id')
    def _compute_display_name(self):
        for prop in self:
            parts = [prop.name or '']
            if prop.project_id:
                parts.insert(0, prop.project_id.name)
            prop.display_name = ' / '.join(parts)

    @api.constrains('selling_price')
    def _check_selling_price(self):
        for prop in self:
            if prop.selling_price < 0:
                raise ValidationError(_("The selling price cannot be negative."))

    def action_view_plans(self):
        self.ensure_one()
        action = self.env['ir.actions.act_window']._for_xml_id(
            'property_payment_tracker.action_property_payment_plan')
        action['domain'] = [('property_id', '=', self.id)]
        action['context'] = {
            'default_property_id': self.id,
            'default_partner_id': self.partner_id.id,
        }
        if len(self.plan_ids) == 1:
            action.update(view_mode='form', views=[(False, 'form')], res_id=self.plan_ids.id)
        return action

    def action_create_plan(self):
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window',
            'res_model': 'property.payment.plan',
            'view_mode': 'form',
            'views': [(False, 'form')],
            'target': 'current',
            'context': {
                'default_property_id': self.id,
                'default_partner_id': self.partner_id.id,
                'default_sales_manager_id': (self.sales_manager_id or self.env.user).id,
            },
        }
