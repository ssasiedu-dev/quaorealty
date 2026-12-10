import logging

from odoo import fields, models
from odoo.tools import html2plaintext

from .lead_interaction import CHANNELS

_logger = logging.getLogger(__name__)


class MailActivityType(models.Model):
    _inherit = 'mail.activity.type'

    quao_channel = fields.Selection(
        CHANNELS, string='Interaction Channel',
        help='When an activity of this type is marked done on a lead, an interaction '
             'with this channel is logged for the dashboard.')
    quao_counts_as_contact = fields.Boolean(
        'Counts as Meaningful Contact',
        help='Tick for activities that can only be completed with the client present '
             '(meeting, site viewing). Calls, emails and to-dos are logged as attempts: '
             'marking them done does not prove the client was reached.')


class MailActivity(models.Model):
    _inherit = 'mail.activity'

    def _action_done(self, *args, **kwargs):
        feedback = kwargs.get('feedback') if 'feedback' in kwargs else (args[0] if args else False)
        to_log = []
        for activity in self:
            if activity.res_model != 'crm.lead' or not activity.res_id:
                continue
            atype = activity.activity_type_id
            to_log.append({
                'lead_id': activity.res_id,
                'user_id': (activity.user_id or self.env.user).id,
                'channel': atype.quao_channel or 'other',
                'outcome': 'completed' if atype.quao_counts_as_contact else 'done',
                'origin': 'activity',
                'activity_type_id': atype.id,
                'note': html2plaintext(feedback or '').strip() or activity.summary or False,
            })
        res = super()._action_done(*args, **kwargs)
        if to_log:
            try:
                with self.env.cr.savepoint():
                    existing = self.env['crm.lead'].sudo().browse(
                        [v['lead_id'] for v in to_log]).exists().ids
                    vals = [v for v in to_log if v['lead_id'] in existing]
                    if vals:
                        self.env['quao.lead.interaction'].sudo().create(vals)
            except Exception:
                _logger.exception('QUAO: could not log interaction for done activities')
        return res
