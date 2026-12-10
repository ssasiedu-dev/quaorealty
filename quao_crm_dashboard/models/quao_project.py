from odoo import fields, models


class QuaoCrmProject(models.Model):
    _name = 'quao.crm.project'
    _description = 'QUAO Development (CRM project)'
    _order = 'sequence, name'

    name = fields.Char(required=True)
    code = fields.Char()
    sequence = fields.Integer(default=10)
    color = fields.Integer()
    active = fields.Boolean(default=True)
    lead_ids = fields.One2many('crm.lead', 'quao_project_id', string='Leads')


class QuaoReassignReason(models.Model):
    _name = 'quao.reassign.reason'
    _description = 'Lead Reassignment Reason'
    _order = 'sequence, name'

    name = fields.Char(required=True)
    sequence = fields.Integer(default=10)
    active = fields.Boolean(default=True)
