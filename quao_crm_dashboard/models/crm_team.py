from odoo import models


class CrmTeam(models.Model):
    _inherit = 'crm.team'

    def _action_assign_leads(self, *args, **kwargs):
        # Mark allocations made by Odoo's rule-based assignment as "auto" in the log.
        return super(CrmTeam, self.with_context(quao_assign_method='auto'))._action_assign_leads(*args, **kwargs)
