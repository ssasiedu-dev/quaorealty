from odoo import fields, models

ASSIGN_METHODS = [
    ('create', 'Assigned on creation'),
    ('manual', 'Manual'),
    ('bulk', 'Bulk assignment'),
    ('auto', 'Automatic rule'),
    ('reassign', 'Management reassignment'),
    ('import', 'Historical (before tracking)'),
]


class QuaoLeadAssignment(models.Model):
    """One row per allocation event. Unlike crm.lead.date_open (which Odoo
    overwrites on every reassignment), this keeps the full history."""
    _name = 'quao.lead.assignment'
    _description = 'Lead Allocation Log'
    _order = 'date desc, id desc'
    _rec_name = 'lead_id'

    lead_id = fields.Many2one('crm.lead', required=True, ondelete='cascade', index=True)
    date = fields.Datetime(required=True, default=fields.Datetime.now, index=True)
    from_user_id = fields.Many2one('res.users', string='From', index=True)
    to_user_id = fields.Many2one('res.users', string='To', index=True,
                                 help='Empty when the lead was returned to the unassigned pool.')
    assigned_by_id = fields.Many2one('res.users', string='Done By', default=lambda self: self.env.user)
    method = fields.Selection(ASSIGN_METHODS, required=True, default='manual')
    reason_id = fields.Many2one('quao.reassign.reason', string='Reason')
    note = fields.Char()
    is_first_allocation = fields.Boolean('First Allocation', index=True)
    is_reassignment = fields.Boolean('Reassignment', index=True)
    is_unassignment = fields.Boolean('Returned to Pool', index=True)
    project_id = fields.Many2one(related='lead_id.quao_project_id', store=True, string='Development')
    source_id = fields.Many2one(related='lead_id.quao_original_source_id', store=True, string='Source')
