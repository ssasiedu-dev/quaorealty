from odoo import api, fields, models
from odoo.exceptions import UserError


class CrmLeadBulkAssign(models.TransientModel):
    _name = 'crm.lead.bulk.assign'
    _description = 'Bulk Assign Leads to a Salesperson'

    lead_ids = fields.Many2many(
        'crm.lead', string='Leads', default=lambda self: self._default_lead_ids(),
    )
    lead_count = fields.Integer(string='Lead Count', compute='_compute_lead_count')
    user_id = fields.Many2one(
        'res.users', string='Salesperson', required=True,
        domain="[('share', '=', False)]",
        help='All selected leads will be assigned to this salesperson.',
    )

    @api.model
    def _default_lead_ids(self):
        return self.env.context.get('active_ids', [])

    @api.depends('lead_ids')
    def _compute_lead_count(self):
        for rec in self:
            rec.lead_count = len(rec.lead_ids)

    def action_assign(self):
        self.ensure_one()
        if not self.lead_ids:
            raise UserError('No leads were selected to assign.')
        self.lead_ids.write({'user_id': self.user_id.id})
        return {'type': 'ir.actions.act_window_close'}
