from odoo import api, fields, models
from odoo.exceptions import UserError


class QuaoLeadReassign(models.TransientModel):
    _name = 'quao.lead.reassign'
    _description = 'Reassign Leads (with reason)'

    lead_ids = fields.Many2many('crm.lead', string='Leads', default=lambda self: self._default_lead_ids())
    lead_count = fields.Integer(compute='_compute_lead_count')
    user_id = fields.Many2one(
        'res.users', string='New Salesperson', domain="[('share', '=', False)]",
        help='Leave empty to return the leads to the unassigned pool.')
    reason_id = fields.Many2one('quao.reassign.reason', string='Reason', required=True)
    note = fields.Char()
    clear_flag = fields.Boolean('Clear Management Flag', default=True)

    @api.model
    def _default_lead_ids(self):
        ctx = self.env.context
        if ctx.get('default_lead_ids'):
            return ctx['default_lead_ids']
        if ctx.get('active_model') == 'crm.lead':
            return ctx.get('active_ids', [])
        return []

    @api.depends('lead_ids')
    def _compute_lead_count(self):
        for rec in self:
            rec.lead_count = len(rec.lead_ids)

    def action_apply(self):
        self.ensure_one()
        if not self.lead_ids:
            raise UserError('No leads selected.')
        leads = self.lead_ids.with_context(
            quao_assign_method='reassign',
            quao_reassign_reason_id=self.reason_id.id,
            quao_reassign_note=self.note or False,
        )
        leads.write({'user_id': self.user_id.id or False})
        if self.clear_flag:
            leads.filtered('quao_intervention_flag').write({'quao_intervention_flag': False})
        return {'type': 'ir.actions.act_window_close'}
