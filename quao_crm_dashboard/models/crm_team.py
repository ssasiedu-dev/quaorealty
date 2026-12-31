from odoo import models


class CrmTeam(models.Model):
    _inherit = 'crm.team'

    def _action_assign_leads(self, *args, **kwargs):
        # 1. Fold repeat enquiries into their original lead first, so a client who
        #    enquired twice is never distributed twice.
        self.env['crm.lead']._quao_merge_pending_duplicates()
        # 2. Mark allocations made by Odoo's rule-based assignment as "auto" in the log.
        return super(CrmTeam, self.with_context(quao_assign_method='auto'))._action_assign_leads(*args, **kwargs)

    def _get_lead_to_assign_domain(self):
        # Safety net: a lead still linked as a duplicate (e.g. auto-merge switched
        # off) is never handed to a salesperson by the assignment rules.
        return super()._get_lead_to_assign_domain() + [('quao_duplicate_of_id', '=', False)]
