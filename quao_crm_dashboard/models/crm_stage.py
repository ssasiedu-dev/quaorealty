from odoo import fields, models

STAGE_MILESTONES = [
    ('qualified', 'Qualified'),
    ('viewing', 'Viewing / presentation'),
    ('proposal', 'Proposal / payment schedule'),
    ('negotiation', 'Negotiation'),
    ('reservation', 'Reservation'),
    ('won', 'Sale (won)'),
]


class CrmStage(models.Model):
    _inherit = 'crm.stage'

    quao_milestone = fields.Selection(
        STAGE_MILESTONES, string='Funnel Milestone',
        help='Which funnel milestone a lead has reached when it enters this stage. '
             'Used by the management dashboard; earlier milestones are filled in '
             'automatically when a stage is skipped.')
