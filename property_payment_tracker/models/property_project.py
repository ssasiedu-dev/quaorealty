# -*- coding: utf-8 -*-
from odoo import fields, models


class PropertyProject(models.Model):
    _name = 'property.project'
    _description = 'Property Project / Estate'
    _inherit = ['mail.thread', 'image.mixin']
    _order = 'name'

    name = fields.Char(required=True, tracking=True)
    code = fields.Char(string="Code")
    location = fields.Char()
    description = fields.Html()
    color = fields.Integer()
    active = fields.Boolean(default=True)
    company_id = fields.Many2one('res.company', required=True, default=lambda self: self.env.company)
    property_ids = fields.One2many('property.property', 'project_id', string="Properties")
    property_count = fields.Integer(compute='_compute_counts')
    available_count = fields.Integer(compute='_compute_counts')
    sold_count = fields.Integer(compute='_compute_counts')

    def _compute_counts(self):
        data = self.env['property.property']._read_group(
            [('project_id', 'in', self.ids)], ['project_id', 'state'], ['__count'])
        counts = {}
        for project, state, count in data:
            counts.setdefault(project.id, {})[state] = count
        for project in self:
            c = counts.get(project.id, {})
            project.property_count = sum(c.values())
            project.available_count = c.get('available', 0)
            project.sold_count = c.get('sold', 0)

    def action_view_properties(self):
        self.ensure_one()
        action = self.env['ir.actions.act_window']._for_xml_id(
            'property_payment_tracker.action_property_property')
        action['domain'] = [('project_id', '=', self.id)]
        action['context'] = {'default_project_id': self.id}
        return action


class PropertyType(models.Model):
    _name = 'property.type'
    _description = 'Property Type'
    _order = 'sequence, name'

    name = fields.Char(required=True, translate=True)
    sequence = fields.Integer(default=10)
    color = fields.Integer()
    active = fields.Boolean(default=True)

    _name_uniq = models.Constraint('unique (name)', "This property type already exists.")
