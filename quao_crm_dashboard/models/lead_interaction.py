from odoo import api, fields, models

CHANNELS = [
    ('call', 'Phone call'),
    ('whatsapp', 'WhatsApp'),
    ('email', 'Email'),
    ('sms', 'SMS'),
    ('meeting', 'Meeting / presentation'),
    ('viewing', 'Site viewing'),
    ('other', 'Other'),
]

OUTCOMES = [
    ('reached', 'Reached - spoke with the client'),
    ('replied', 'Client replied'),
    ('completed', 'Held / completed with the client'),
    ('sent', 'Sent - no reply yet'),
    ('no_answer', 'No answer'),
    ('left_message', 'Left message / voicemail'),
    ('wrong_number', 'Wrong / invalid contact'),
    ('done', 'Activity marked done (contact not confirmed)'),
]

# Outcomes that prove a two-way engagement with the prospect.
CONTACT_OUTCOMES = ('reached', 'replied', 'completed')


class QuaoLeadInteraction(models.Model):
    """Every attempt to reach a prospect, with its outcome.

    An attempt (any row) measures response speed; a contact (reached /
    replied / completed) is the "meaningful interaction" management asked
    for. Rows are created manually ("Log Interaction" on the lead), when an
    activity is marked done, and from emails / WhatsApp / SMS posted on the
    lead's chatter.
    """
    _name = 'quao.lead.interaction'
    _description = 'Lead Interaction'
    _order = 'date desc, id desc'
    _rec_name = 'lead_id'

    lead_id = fields.Many2one('crm.lead', required=True, ondelete='cascade', index=True)
    user_id = fields.Many2one('res.users', string='Associate', default=lambda self: self.env.user, index=True)
    date = fields.Datetime(required=True, default=fields.Datetime.now, index=True)
    channel = fields.Selection(CHANNELS, required=True, default='call')
    outcome = fields.Selection(OUTCOMES, required=True, default='reached')
    is_contact = fields.Boolean('Meaningful Contact', compute='_compute_is_contact', store=True, index=True)
    origin = fields.Selection([
        ('manual', 'Logged manually'),
        ('activity', 'Activity marked done'),
        ('message', 'Chatter message'),
    ], default='manual', required=True)
    activity_type_id = fields.Many2one('mail.activity.type', string='Activity Type')
    note = fields.Text()
    project_id = fields.Many2one(related='lead_id.quao_project_id', store=True, string='Development')
    lead_user_id = fields.Many2one(related='lead_id.user_id', string='Salesperson')

    @api.depends('outcome')
    def _compute_is_contact(self):
        for rec in self:
            rec.is_contact = rec.outcome in CONTACT_OUTCOMES

    @api.model_create_multi
    def create(self, vals_list):
        records = super().create(vals_list)
        records._quao_after_change()
        return records

    def write(self, vals):
        res = super().write(vals)
        if {'channel', 'outcome', 'date'} & set(vals):
            self._quao_after_change()
        return res

    def _quao_after_change(self):
        for rec in self:
            lead = rec.lead_id.sudo()
            if rec.channel == 'viewing' and rec.is_contact:
                lead._quao_mark_milestone('viewing', rec.date)
        self.mapped('lead_id').sudo()._quao_refresh_flags()
