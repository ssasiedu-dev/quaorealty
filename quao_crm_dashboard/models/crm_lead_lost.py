from odoo import models
from odoo.exceptions import UserError


class CrmLeadLost(models.TransientModel):
    _inherit = 'crm.lead.lost'

    def action_lost_reason_apply(self):
        required = self.env['ir.config_parameter'].sudo().get_param(
            'quao_crm_dashboard.require_lost_reason', 'True')
        if required not in ('False', 'false', '0') and not self.lost_reason_id:
            raise UserError('Please select a Lost Reason. Management reporting does not '
                            'accept leads marked Lost without an explanation.')
        return super().action_lost_reason_apply()
