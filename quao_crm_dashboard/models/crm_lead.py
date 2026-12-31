import logging
from collections import Counter, defaultdict
from datetime import datetime, time, timedelta

import pytz

from odoo import api, fields, models

_logger = logging.getLogger(__name__)

BUDGET_RANGES = [
    ('lt_100k', 'Under $100,000'),
    ('100_250k', '$100,000 - $250,000'),
    ('250_500k', '$250,000 - $500,000'),
    ('500k_1m', '$500,000 - $1,000,000'),
    ('gt_1m', 'Over $1,000,000'),
]
PROPERTY_TYPES = [
    ('studio', 'Studio'),
    ('1bed', '1-bedroom apartment'),
    ('2bed', '2-bedroom apartment'),
    ('3bed', '3-bedroom apartment / more'),
    ('townhouse', 'Townhouse'),
    ('penthouse', 'Penthouse'),
    ('villa', 'Villa / detached house'),
    ('commercial', 'Commercial'),
    ('other', 'Other'),
]
TIMELINES = [
    ('0_3', 'Within 3 months'),
    ('3_6', '3 - 6 months'),
    ('6_12', '6 - 12 months'),
    ('12p', 'Over 12 months'),
    ('unsure', 'Undecided'),
]
DECISION_MAKERS = [
    ('self', 'The enquirer decides'),
    ('joint', 'Joint (spouse / family)'),
    ('company', 'Company / board'),
    ('other', 'Someone else'),
]
AGE_BUCKETS = [
    ('0_7', '0-7 days: new / active'),
    ('8_14', '8-14 days: requires follow-up'),
    ('15_30', '15-30 days: at risk of going dormant'),
    ('31_60', '31-60 days: dormant / requires review'),
    ('61_90', '61-90 days: nurture or reassignment review'),
    ('90p', 'Over 90 days: management decision required'),
]
INACTIVITY_BUCKETS = [
    ('lt7', 'Under 7 days'),
    ('7', '7-13 days'),
    ('14', '14-29 days'),
    ('30', '30-59 days'),
    ('60', '60-89 days'),
    ('90', '90+ days'),
]

MILESTONE_FIELDS = {
    'qualified': 'quao_date_qualified',
    'opportunity': 'quao_date_opportunity',
    'viewing': 'quao_date_viewing',
    'proposal': 'quao_date_proposal',
    'reservation': 'quao_date_reserved',
    'won': 'quao_date_won',
}
# Reaching a milestone implies the earlier ones, so skipped stages do not
# drop a lead out of the funnel. A viewing is never implied: it has to happen.
MILESTONE_IMPLIES = {
    'qualified': [],
    'opportunity': [],
    'viewing': ['opportunity'],
    'proposal': ['qualified', 'opportunity'],
    'negotiation': ['qualified', 'opportunity', 'proposal'],
    'reservation': ['qualified', 'opportunity', 'proposal'],
    'won': ['qualified', 'opportunity', 'proposal', 'reservation'],
}

QUALIFICATION_FIELDS = ['quao_project_id', 'quao_budget_range', 'quao_property_type',
                        'quao_timeline', 'quao_decision_maker']

SYNC_TRIGGERS = {'stage_id', 'type', 'active', 'probability', 'quao_not_suitable'} | set(QUALIFICATION_FIELDS)
FLAG_TRIGGERS = {'user_id', 'active', 'stage_id', 'probability', 'quao_intervention_flag', 'quao_enquiry_date'}

SKIP = 'quao_skip_hooks'


def age_bucket(days):
    if days <= 7:
        return '0_7'
    if days <= 14:
        return '8_14'
    if days <= 30:
        return '15_30'
    if days <= 60:
        return '31_60'
    if days <= 90:
        return '61_90'
    return '90p'


def inactivity_bucket(days):
    if days < 7:
        return 'lt7'
    if days < 14:
        return '7'
    if days < 30:
        return '14'
    if days < 60:
        return '30'
    if days < 90:
        return '60'
    return '90'


class CrmLead(models.Model):
    _inherit = 'crm.lead'

    # ---- Context -------------------------------------------------------
    quao_project_id = fields.Many2one('quao.crm.project', string='Development', index=True, tracking=True)
    quao_enquiry_date = fields.Datetime(
        'Enquiry Date', default=fields.Datetime.now, copy=False, index=True,
        help='When the enquiry was received. Defaults to the creation time; correct it for '
             'imported leads or walk-ins entered later.')
    quao_original_source_id = fields.Many2one(
        'utm.source', string='Original Source', copy=False, index=True,
        help='The channel that first produced this enquiry. Captured from Source when the lead '
             'is created and kept even if Source is changed later. Used by the dashboard.')

    # ---- Allocation ----------------------------------------------------
    quao_allocation_date = fields.Datetime('First Allocation Date', copy=False, readonly=True, index=True)
    quao_first_user_id = fields.Many2one('res.users', string='First Allocated To', copy=False, readonly=True)
    quao_assignment_ids = fields.One2many('quao.lead.assignment', 'lead_id', string='Allocation History')
    quao_reassign_count = fields.Integer('Reassignments', compute='_compute_quao_reassign_count')

    # ---- Interactions --------------------------------------------------
    quao_interaction_ids = fields.One2many('quao.lead.interaction', 'lead_id', string='Interactions')
    quao_first_attempt_date = fields.Datetime(
        'First Attempt', compute='_compute_quao_interaction_dates', store=True, index=True)
    quao_first_contact_date = fields.Datetime(
        'First Contact', compute='_compute_quao_interaction_dates', store=True, index=True)
    quao_last_interaction_date = fields.Datetime(
        'Last Interaction', compute='_compute_quao_interaction_dates', store=True)
    quao_last_meaningful_date = fields.Datetime(
        'Last Meaningful Interaction', compute='_compute_quao_interaction_dates', store=True, index=True)
    quao_response_hours = fields.Float(
        'First Response (working hrs)', compute='_compute_quao_response', store=True,
        help='Working hours between first allocation and the first attempt to reach the client.')
    quao_responded_in_target = fields.Boolean(
        'Responded Within Target', compute='_compute_quao_response', store=True)
    quao_responded_same_day = fields.Boolean(
        'Responded Same Working Day', compute='_compute_quao_response', store=True)

    # ---- Funnel milestones --------------------------------------------
    quao_date_qualified = fields.Datetime('Qualified On', copy=False)
    quao_date_opportunity = fields.Datetime('Became Opportunity On', copy=False)
    quao_date_viewing = fields.Datetime('First Viewing On', copy=False)
    quao_date_proposal = fields.Datetime('Proposal / Schedule On', copy=False)
    quao_date_reserved = fields.Datetime('Reserved On', copy=False)
    quao_date_won = fields.Datetime('Sale Won On', copy=False)
    quao_date_lost = fields.Datetime('Lost On', copy=False)

    # ---- Qualification -------------------------------------------------
    quao_budget_range = fields.Selection(BUDGET_RANGES, string='Budget Range')
    quao_property_type = fields.Selection(PROPERTY_TYPES, string='Property Type Wanted')
    quao_timeline = fields.Selection(TIMELINES, string='Buying Timeline')
    quao_decision_maker = fields.Selection(DECISION_MAKERS, string='Decision-Maker')
    quao_decision_maker_name = fields.Char('Decision-Maker Name')
    quao_not_suitable = fields.Boolean(
        'Not Suitable', help='The enquiry does not fit any QUAO development or product.')
    quao_qualification_score = fields.Integer(
        'Qualification Score', compute='_compute_quao_qualification', store=True,
        help='How many of the 5 qualification facts are known: development, budget, '
             'property type, timeline, decision-maker.')
    quao_is_qualified = fields.Boolean(
        'Meets Qualification Criteria', compute='_compute_quao_qualification', store=True, index=True)

    # ---- Ageing / follow-up flags (refreshed daily) -------------------
    quao_age_bucket = fields.Selection(AGE_BUCKETS, string='Lead Age', copy=False, index=True)
    quao_inactivity_bucket = fields.Selection(
        INACTIVITY_BUCKETS, string='No Meaningful Interaction For', copy=False, index=True)
    quao_overdue_count = fields.Integer('Overdue Follow-ups', copy=False)
    quao_intervention_flag = fields.Boolean('Flag for Management', copy=False, tracking=True)
    quao_intervention_note = fields.Char('Management Note', copy=False)
    quao_needs_intervention = fields.Boolean(
        'Needs Management Intervention', copy=False, index=True,
        help='Flagged manually, or automatically when the lead has 2+ overdue follow-ups or '
             'no meaningful interaction for 30+ days.')

    # ==================================================================
    # Computes
    # ==================================================================
    def _compute_quao_reassign_count(self):
        for lead in self:
            lead.quao_reassign_count = len(lead.quao_assignment_ids.filtered('is_reassignment'))

    @api.depends('quao_interaction_ids.date', 'quao_interaction_ids.is_contact')
    def _compute_quao_interaction_dates(self):
        for lead in self:
            rows = lead.quao_interaction_ids
            dates = rows.mapped('date')
            contact_dates = rows.filtered('is_contact').mapped('date')
            lead.quao_first_attempt_date = min(dates) if dates else False
            lead.quao_last_interaction_date = max(dates) if dates else False
            lead.quao_first_contact_date = min(contact_dates) if contact_dates else False
            lead.quao_last_meaningful_date = max(contact_dates) if contact_dates else False

    @api.depends('quao_allocation_date', 'quao_first_attempt_date')
    def _compute_quao_response(self):
        target = self._quao_response_target()
        for lead in self:
            start, end = lead.quao_allocation_date, lead.quao_first_attempt_date
            if not start or not end:
                lead.quao_response_hours = 0.0
                lead.quao_responded_in_target = False
                lead.quao_responded_same_day = False
                continue
            calendar = lead._quao_calendar()
            hours = lead._quao_work_hours(calendar, start, end)
            lead.quao_response_hours = round(hours, 2)
            lead.quao_responded_in_target = hours <= target
            lead.quao_responded_same_day = lead._quao_same_working_day(calendar, start, end)

    @api.depends(*QUALIFICATION_FIELDS, 'quao_not_suitable')
    def _compute_quao_qualification(self):
        for lead in self:
            score = sum(1 for f in QUALIFICATION_FIELDS if lead[f])
            lead.quao_qualification_score = score
            lead.quao_is_qualified = score == len(QUALIFICATION_FIELDS) and not lead.quao_not_suitable

    # ==================================================================
    # Working-hours helpers
    # ==================================================================
    @api.model
    def _quao_response_target(self):
        param = self.env['ir.config_parameter'].sudo().get_param(
            'quao_crm_dashboard.response_target_hours', '2')
        try:
            return float(param)
        except ValueError:
            return 2.0

    @api.model
    def _quao_tracking_start(self):
        """When interaction tracking began. Leads allocated before this date have no
        logged calls or messages, so follow-up figures do not judge them.
        System parameter quao_crm_dashboard.tracking_start_date (YYYY-MM-DD) wins;
        otherwise the first allocation the module logged itself (not the backfill)."""
        param = (self.env['ir.config_parameter'].sudo().get_param(
            'quao_crm_dashboard.tracking_start_date', '') or '').strip()
        if param:
            try:
                return datetime.strptime(param[:10], '%Y-%m-%d')
            except ValueError:
                _logger.warning('QUAO: invalid tracking_start_date %r, using automatic date', param)
        first = self.env['quao.lead.assignment'].sudo().search(
            [('method', '!=', 'import')], order='date asc', limit=1)
        return first.date if first else False

    def _quao_is_tracked(self, start):
        """True if this lead was allocated on or after the tracking start date."""
        self.ensure_one()
        return not start or bool(self.quao_allocation_date and self.quao_allocation_date >= start)

    def _quao_calendar(self):
        company = self.company_id or self.env.company
        return company.resource_calendar_id or self.env.company.resource_calendar_id

    @staticmethod
    def _quao_utc(dt):
        return pytz.utc.localize(dt) if dt and not dt.tzinfo else dt

    def _quao_work_hours(self, calendar, start, end):
        if end <= start:
            return 0.0
        if not calendar:
            return (end - start).total_seconds() / 3600.0
        try:
            return calendar.get_work_hours_count(
                self._quao_utc(start), self._quao_utc(end), compute_leaves=False)
        except Exception:
            _logger.exception('QUAO: working hours computation failed; using elapsed time')
            return (end - start).total_seconds() / 3600.0

    def _quao_same_working_day(self, calendar, start, end):
        """True when the first attempt happened on the working day the lead was
        allocated, or - if it was allocated after hours - on the next working day."""
        if end <= start:
            return True
        tz = pytz.timezone((calendar and calendar.tz) or self.env.user.tz or 'Africa/Accra')
        local_start = self._quao_utc(start).astimezone(tz)
        local_end = self._quao_utc(end).astimezone(tz)
        effective_day = local_start.date()
        if calendar:
            for offset in range(0, 10):
                day = local_start.date() + timedelta(days=offset)
                day_begin = local_start if offset == 0 else tz.localize(datetime.combine(day, time.min))
                day_close = tz.localize(datetime.combine(day + timedelta(days=1), time.min))
                try:
                    hours = calendar.get_work_hours_count(day_begin, day_close, compute_leaves=False)
                except Exception:
                    hours = 1
                if hours > 0:
                    effective_day = day
                    break
        return local_end.date() <= effective_day

    # ==================================================================
    # ORM overrides
    # ==================================================================
    @api.model_create_multi
    def create(self, vals_list):
        leads = super().create(vals_list)
        if self.env.context.get(SKIP):
            return leads
        sudo_leads = leads.sudo().with_context(**{SKIP: True})
        for lead in sudo_leads:
            vals = {}
            if lead.source_id and not lead.quao_original_source_id:
                vals['quao_original_source_id'] = lead.source_id.id
            if not lead.quao_enquiry_date:
                vals['quao_enquiry_date'] = lead.create_date
            if vals:
                lead.write(vals)
        assigned = leads.filtered('user_id')
        if assigned:
            method = self.env.context.get('quao_assign_method') or 'create'
            assigned.with_context(quao_assign_method=method)._quao_log_assignment({})
        leads._quao_sync_state()
        leads._quao_refresh_flags()
        return leads

    def write(self, vals):
        if self.env.context.get(SKIP):
            return super().write(vals)
        old_users = {lead.id: lead.user_id for lead in self} if 'user_id' in vals else None
        res = super().write(vals)
        if old_users is not None:
            self._quao_log_assignment(old_users)
        if 'source_id' in vals:
            missing = self.filtered(lambda l: l.source_id and not l.quao_original_source_id)
            for lead in missing:
                lead.sudo().with_context(**{SKIP: True}).write(
                    {'quao_original_source_id': lead.source_id.id})
        keys = set(vals)
        if keys & SYNC_TRIGGERS:
            self._quao_sync_state()
        if keys & FLAG_TRIGGERS:
            self._quao_refresh_flags()
        return res

    # ==================================================================
    # Allocation log
    # ==================================================================
    def _quao_log_assignment(self, old_users):
        ctx = self.env.context
        method = ctx.get('quao_assign_method') or ('bulk' if len(self) > 1 else 'manual')
        now = fields.Datetime.now()
        log_vals = []
        for lead in self:
            old = old_users.get(lead.id) or self.env['res.users']
            new = lead.user_id
            if old == new:
                continue
            is_first = bool(new) and not lead.quao_allocation_date
            log_vals.append({
                'lead_id': lead.id,
                'date': now,
                'from_user_id': old.id or False,
                'to_user_id': new.id or False,
                'assigned_by_id': self.env.uid,
                'method': method,
                'reason_id': ctx.get('quao_reassign_reason_id') or False,
                'note': ctx.get('quao_reassign_note') or False,
                'is_first_allocation': is_first,
                'is_reassignment': bool(new) and not is_first,
                'is_unassignment': bool(old) and not new,
            })
            if is_first:
                lead.sudo().with_context(**{SKIP: True}).write({
                    'quao_allocation_date': now,
                    'quao_first_user_id': new.id,
                })
        if log_vals:
            self.env['quao.lead.assignment'].sudo().create(log_vals)

    # ==================================================================
    # Milestones
    # ==================================================================
    def _quao_mark_milestone(self, milestone, when=None):
        when = when or fields.Datetime.now()
        for lead in self:
            vals = {}
            for m in [milestone] + MILESTONE_IMPLIES.get(milestone, []):
                fname = MILESTONE_FIELDS.get(m)
                if fname and not lead[fname] and fname not in vals:
                    vals[fname] = when
            if vals:
                lead.sudo().with_context(**{SKIP: True}).write(vals)

    def _quao_sync_state(self):
        now = fields.Datetime.now()
        for lead in self.sudo().with_context(active_test=False):
            if lead.type == 'opportunity' and not lead.quao_date_opportunity:
                lead.with_context(**{SKIP: True}).write(
                    {'quao_date_opportunity': lead.date_conversion or now})
            milestones = []
            if lead.stage_id.quao_milestone and lead.type == 'opportunity':
                milestones.append(lead.stage_id.quao_milestone)
            if lead.won_status == 'won':
                milestones.append('won')
            if lead.quao_is_qualified:
                milestones.append('qualified')
            for m in milestones:
                lead._quao_mark_milestone(m, now)
            vals = {}
            if lead.won_status == 'lost' and not lead.quao_date_lost:
                vals['quao_date_lost'] = lead.date_closed or now
            elif lead.won_status != 'lost' and lead.quao_date_lost:
                vals['quao_date_lost'] = False
            if lead.won_status != 'won' and lead.quao_date_won:
                vals['quao_date_won'] = False
            if vals:
                lead.with_context(**{SKIP: True}).write(vals)

    # ==================================================================
    # Ageing, inactivity, intervention flags
    # ==================================================================
    def _quao_refresh_flags(self):
        leads = self.sudo().with_context(active_test=False).exists()
        if not leads:
            return
        now = fields.Datetime.now()
        today = fields.Date.context_today(self)
        start = self._quao_tracking_start()
        overdue = Counter()
        open_leads = leads.filtered(lambda l: l.active and l.won_status == 'pending')
        if open_leads:
            activities = self.env['mail.activity'].sudo().search_fetch([
                ('res_model', '=', 'crm.lead'),
                ('res_id', 'in', open_leads.ids),
                ('date_deadline', '<', today),
            ], ['res_id'])
            overdue = Counter(activities.mapped('res_id'))
        groups = defaultdict(list)
        for lead in leads:
            if lead in open_leads:
                enquiry = lead.quao_enquiry_date or lead.create_date or now
                age_days = (now - enquiry).days
                ref = (lead.quao_last_meaningful_date or lead.quao_allocation_date
                       or lead.quao_enquiry_date or lead.create_date or now)
                if start and ref < start:
                    ref = start  # nothing could be logged before tracking began
                idle_days = (now - ref).days
                n_overdue = overdue.get(lead.id, 0)
                tracked = lead._quao_is_tracked(start)
                needs = bool(lead.user_id) and (
                    lead.quao_intervention_flag or n_overdue >= 2 or (tracked and idle_days >= 30))
                key = (age_bucket(age_days), inactivity_bucket(idle_days), n_overdue, needs)
            else:
                key = (False, False, 0, False)
            current = (lead.quao_age_bucket, lead.quao_inactivity_bucket,
                       lead.quao_overdue_count, lead.quao_needs_intervention)
            if current != key:
                groups[key].append(lead.id)
        for (age, idle, n_overdue, needs), ids in groups.items():
            self.browse(ids).sudo().with_context(**{SKIP: True}).write({
                'quao_age_bucket': age,
                'quao_inactivity_bucket': idle,
                'quao_overdue_count': n_overdue,
                'quao_needs_intervention': needs,
            })

    @api.model
    def _cron_quao_refresh(self, batch_size=2000):
        Lead = self.sudo().with_context(active_test=False)
        ids = Lead.search(['|', ('won_status', '=', 'pending'), '|',
                           ('quao_age_bucket', '!=', False),
                           ('quao_needs_intervention', '=', True)]).ids
        for i in range(0, len(ids), batch_size):
            Lead.browse(ids[i:i + batch_size])._quao_refresh_flags()

    # ==================================================================
    # Chatter: emails / WhatsApp / SMS become interactions
    # ==================================================================
    def _message_post_after_hook(self, message, msg_vals):
        res = super()._message_post_after_hook(message, msg_vals)
        if len(self) == 1 and message and not self.env.context.get(SKIP):
            try:
                with self.env.cr.savepoint():
                    self._quao_log_message(message)
            except Exception:
                _logger.exception('QUAO: could not log chatter interaction on lead %s', self.id)
        return res

    def _quao_log_message(self, message):
        lead = self.sudo()
        mtype = message.message_type
        author_user = message.author_id.user_ids[:1]
        internal = bool(author_user) and not author_user.share
        comment_subtype = self.env.ref('mail.mt_comment', raise_if_not_found=False)
        vals = None
        if internal and mtype in ('comment', 'email_outgoing') and comment_subtype \
                and message.subtype_id == comment_subtype:
            vals = {'channel': 'email', 'outcome': 'sent', 'user_id': author_user.id}
        elif mtype == 'whatsapp_message':
            if internal:
                vals = {'channel': 'whatsapp', 'outcome': 'sent', 'user_id': author_user.id}
            elif lead.quao_first_attempt_date:
                vals = {'channel': 'whatsapp', 'outcome': 'replied', 'user_id': lead.user_id.id or False}
        elif mtype == 'sms' and internal:
            vals = {'channel': 'sms', 'outcome': 'sent', 'user_id': author_user.id}
        elif mtype == 'email' and not internal and lead.quao_first_attempt_date:
            # Only a reply once we have reached out; the enquiry email itself is not a contact.
            vals = {'channel': 'email', 'outcome': 'replied', 'user_id': lead.user_id.id or False}
        if vals:
            vals.update({'lead_id': lead.id, 'origin': 'message', 'date': message.date or fields.Datetime.now()})
            self.env['quao.lead.interaction'].sudo().create(vals)

    # ==================================================================
    # Buttons
    # ==================================================================
    def action_quao_log_interaction(self):
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window',
            'name': 'Log Interaction',
            'res_model': 'quao.lead.interaction',
            'view_mode': 'form',
            'views': [(self.env.ref('quao_crm_dashboard.quao_lead_interaction_view_form_quick').id, 'form')],
            'target': 'new',
            'context': {'default_lead_id': self.id, 'default_user_id': self.env.uid},
        }

    def action_quao_reassign(self):
        return {
            'type': 'ir.actions.act_window',
            'name': 'Reassign Lead',
            'res_model': 'quao.lead.reassign',
            'view_mode': 'form',
            'target': 'new',
            'context': {'default_lead_ids': self.ids},
        }
