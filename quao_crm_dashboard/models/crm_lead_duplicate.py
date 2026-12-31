"""Duplicate (repeat) enquiry handling for website / advert leads.

Odoo's own rule-based assignment only de-duplicates leads that have no sales
team yet, only by email, and merges silently. QUAO leads arrive from website
forms (usually with a team already set) and adverts (often phone only), so:

1. On creation, a new lead is matched against OPEN leads by normalised email,
   phone (last 9 digits, so 024..., +233 24... and 23324... match) or customer.
2. A match is linked to the original: it gets the original's salesperson and
   team (so it is never distributed to someone else), a Repeat Enquiry record
   is logged, and the original's owner gets a note and a call-back activity.
3. Before every assignment run (and hourly) linked duplicates are merged into
   the original with Odoo's merge, keeping the ORIGINAL as the main lead so its
   owner, allocation date and history stay intact. Interactions move with it.

A match against a lost or won lead (within the look-back window) is not a
duplicate: the new lead is distributed normally and flagged "Returning prospect".
"""
import logging
import re
from datetime import timedelta

from odoo import api, fields, models
from odoo.exceptions import UserError

from .crm_lead import SKIP

_logger = logging.getLogger(__name__)

MATCH_TYPES = [
    ('email', 'Email'),
    ('phone', 'Phone'),
    ('partner', 'Customer'),
]
PARAM = 'quao_crm_dashboard.%s'


def phone_key(phone):
    """Last 9 digits of a phone number: the Ghana national significant number."""
    digits = re.sub(r'\D', '', phone or '')
    return digits[-9:] if len(digits) >= 9 else False


class QuaoLeadRepeat(models.Model):
    _name = 'quao.lead.repeat'
    _description = 'Repeat Enquiry'
    _order = 'date desc, id desc'
    _rec_name = 'name'

    lead_id = fields.Many2one('crm.lead', string='Original Lead', required=True, ondelete='cascade', index=True)
    duplicate_lead_id = fields.Many2one('crm.lead', string='Duplicate Lead', ondelete='set null', index=True)
    date = fields.Datetime(required=True, default=fields.Datetime.now, index=True)
    name = fields.Char('Enquiry')
    contact_name = fields.Char('Contact')
    email = fields.Char()
    phone = fields.Char()
    source_id = fields.Many2one('utm.source', string='Source')
    matched_on = fields.Selection(MATCH_TYPES, string='Matched On')
    merged = fields.Boolean('Merged', index=True)
    user_id = fields.Many2one(related='lead_id.user_id', store=True, string='Salesperson')
    project_id = fields.Many2one(related='lead_id.quao_project_id', store=True, string='Development')


class CrmLead(models.Model):
    _inherit = 'crm.lead'

    quao_phone_key = fields.Char('Phone Match Key', compute='_compute_quao_phone_key', store=True, index=True)
    quao_duplicate_of_id = fields.Many2one(
        'crm.lead', string='Repeat Enquiry Of', copy=False, index=True, readonly=True,
        help='This lead repeats an open enquiry. It is not distributed and is merged into that lead '
             'before the next assignment run.')
    quao_duplicate_match = fields.Selection(MATCH_TYPES, string='Matched On', copy=False, readonly=True)
    quao_previous_lead_id = fields.Many2one(
        'crm.lead', string='Previous Enquiry', copy=False, readonly=True,
        help='This prospect enquired before and that lead was lost or won.')
    quao_repeat_ids = fields.One2many('quao.lead.repeat', 'lead_id', string='Repeat Enquiries')
    quao_repeat_count = fields.Integer('Repeat Enquiries', compute='_compute_quao_repeat', store=True)
    quao_last_repeat_date = fields.Datetime('Last Repeat Enquiry', compute='_compute_quao_repeat', store=True)

    @api.depends('phone')
    def _compute_quao_phone_key(self):
        for lead in self:
            lead.quao_phone_key = phone_key(lead.phone)

    @api.depends('quao_repeat_ids.date')
    def _compute_quao_repeat(self):
        for lead in self:
            dates = lead.quao_repeat_ids.mapped('date')
            lead.quao_repeat_count = len(dates)
            lead.quao_last_repeat_date = max(dates) if dates else False

    # ------------------------------------------------------------------
    # Detection on creation
    # ------------------------------------------------------------------
    @api.model_create_multi
    def create(self, vals_list):
        leads = super().create(vals_list)
        ctx = self.env.context
        if not ctx.get(SKIP) and not ctx.get('quao_skip_dedup'):
            for lead in leads:
                try:
                    with self.env.cr.savepoint():
                        lead._quao_detect_duplicate()
                except Exception:
                    _logger.exception('QUAO: duplicate check failed for lead %s', lead.id)
        return leads

    @api.model
    def _quao_ignored_keys(self):
        """Emails / phones that must never be used to match (e.g. a lead
        generator's own contact details). Comma-separated system parameter."""
        raw = self.env['ir.config_parameter'].sudo().get_param(PARAM % 'duplicate_ignore', '') or ''
        keys = set()
        for item in raw.split(','):
            item = item.strip().lower()
            if not item:
                continue
            keys.add(item)
            if phone_key(item):
                keys.add(phone_key(item))
        return keys

    def _quao_match_domain(self):
        self.ensure_one()
        ignored = self._quao_ignored_keys()
        conds = []
        if self.email_normalized and self.email_normalized.lower() not in ignored:
            conds.append(('email_normalized', '=', self.email_normalized))
        if self.quao_phone_key and self.quao_phone_key not in ignored:
            conds.append(('quao_phone_key', '=', self.quao_phone_key))
        if self.partner_id:
            conds.append(('partner_id', '=', self.partner_id.id))
        if not conds:
            return None
        return ['|'] * (len(conds) - 1) + conds + [('id', '!=', self.id)]

    def _quao_match_type(self, other):
        if self.email_normalized and self.email_normalized == other.email_normalized:
            return 'email'
        if self.quao_phone_key and self.quao_phone_key == other.quao_phone_key:
            return 'phone'
        return 'partner'

    def _quao_detect_duplicate(self):
        self.ensure_one()
        lead = self.sudo()
        if lead.quao_duplicate_of_id or not lead.active or lead.won_status != 'pending':
            return
        domain = lead._quao_match_domain()
        if not domain:
            return
        Lead = self.env['crm.lead'].sudo().with_context(active_test=False)
        original = Lead.search(domain + [
            ('active', '=', True), ('won_status', '=', 'pending'), ('quao_duplicate_of_id', '=', False),
        ], order='id asc', limit=1)
        if original:
            lead._quao_link_duplicate(original)
            return
        days = int(self.env['ir.config_parameter'].sudo().get_param(PARAM % 'duplicate_lookback_days', '365') or 365)
        previous = Lead.search(domain + [
            ('won_status', 'in', ('won', 'lost')),
            ('write_date', '>=', fields.Datetime.now() - timedelta(days=days)),
        ], order='id desc', limit=1)
        if previous:
            lead._quao_flag_returning(previous)

    def _quao_link_duplicate(self, original):
        self.ensure_one()
        match = self._quao_match_type(original)
        vals = {'quao_duplicate_of_id': original.id, 'quao_duplicate_match': match}
        if original.user_id:
            vals['user_id'] = original.user_id.id
        if original.team_id:
            vals['team_id'] = original.team_id.id
        self.with_context(**{SKIP: True}).write(vals)
        self.env['quao.lead.repeat'].sudo().create({
            'lead_id': original.id,
            'duplicate_lead_id': self.id,
            'date': self.create_date or fields.Datetime.now(),
            'name': self.name,
            'contact_name': self.contact_name or self.partner_name,
            'email': self.email_from,
            'phone': self.phone,
            'source_id': self.source_id.id,
            'matched_on': match,
        })
        match_label = dict(MATCH_TYPES)[match].lower()
        source = self.source_id.name or 'an unknown source'
        original.message_post(
            body='Repeat enquiry received from %s (matched on %s): "%s". It will be merged into this lead.'
                 % (source, match_label, self.name or ''),
            subtype_xmlid='mail.mt_note')
        if original.user_id:
            original.activity_schedule(
                'mail.mail_activity_data_call',
                summary='Repeat enquiry - call the client back',
                note='The client enquired again via %s.' % source,
                user_id=original.user_id.id,
                date_deadline=fields.Date.context_today(self))
        self.message_post(
            body='Repeat enquiry of an open lead (matched on %s). Not distributed; it will be merged '
                 'into the original at the next assignment run.' % match_label,
            subtype_xmlid='mail.mt_note')

    def _quao_flag_returning(self, previous):
        self.ensure_one()
        self.with_context(**{SKIP: True}).write({'quao_previous_lead_id': previous.id})
        if previous.won_status == 'won':
            text = 'Existing customer: this contact bought before (won lead "%s").' % previous.name
        else:
            reason = previous.lost_reason_id.name or 'no reason recorded'
            text = 'Returning prospect: an earlier enquiry "%s" was lost (%s).' % (previous.name, reason)
        self.message_post(body=text, subtype_xmlid='mail.mt_note')

    # ------------------------------------------------------------------
    # Merging
    # ------------------------------------------------------------------
    @api.model
    def _quao_merge_pending_duplicates(self, limit=500):
        auto = self.env['ir.config_parameter'].sudo().get_param(PARAM % 'duplicate_auto_merge', 'True')
        if auto in ('False', 'false', '0'):
            return 0
        dups = self.sudo().search([
            ('quao_duplicate_of_id', '!=', False), ('active', '=', True), ('won_status', '=', 'pending'),
        ], order='id asc', limit=limit)
        merged = 0
        for dup in dups:
            try:
                with self.env.cr.savepoint():
                    if dup._quao_merge_into_original():
                        merged += 1
            except Exception:
                _logger.exception('QUAO: could not merge duplicate lead %s', dup.id)
        if merged:
            _logger.info('QUAO: merged %s repeat enquiries into their original leads', merged)
        return merged

    def _quao_merge_into_original(self):
        """Merge self into its original lead, keeping the original as the main record.
        Returns the original, or False when the link was dropped."""
        self.ensure_one()
        dup = self.sudo()
        original = dup.quao_duplicate_of_id
        if not original.exists() or not original.active or original.won_status != 'pending':
            # The original was closed meanwhile: treat this lead as a fresh enquiry.
            dup.with_context(**{SKIP: True}).write({'quao_duplicate_of_id': False, 'quao_duplicate_match': False})
            return False
        self.env['quao.lead.repeat'].sudo().search([('duplicate_lead_id', '=', dup.id)]).write({'merged': True})
        return (original | dup).with_context(quao_merge_master=original.id)._merge_opportunity(
            user_id=original.user_id.id or False,
            team_id=original.team_id.id or False,
            auto_unlink=True,
            max_length=0,
        )

    def _sort_by_confidence_level(self, reverse=False):
        res = super()._sort_by_confidence_level(reverse=reverse)
        master_id = self.env.context.get('quao_merge_master')
        if master_id and reverse and master_id in res.ids:
            master = res.filtered(lambda l: l.id == master_id)
            res = master | (res - master)
        return res

    def _merge_dependences(self, opportunities):
        # Keep QUAO interactions and repeat-enquiry history on the surviving lead
        # (for automatic and manual merges alike).
        tails = (opportunities - self).ids
        if tails:
            self.env['quao.lead.interaction'].sudo().search([('lead_id', 'in', tails)]).write({'lead_id': self.id})
            self.env['quao.lead.repeat'].sudo().search([('lead_id', 'in', tails)]).write({'lead_id': self.id})
        return super()._merge_dependences(opportunities)

    @api.model
    def _cron_quao_merge_duplicates(self):
        self._quao_merge_pending_duplicates()

    # ------------------------------------------------------------------
    # Buttons
    # ------------------------------------------------------------------
    def action_quao_merge_duplicate(self):
        self.ensure_one()
        if not self.quao_duplicate_of_id:
            raise UserError('This lead is not marked as a repeat enquiry.')
        original = self._quao_merge_into_original()
        if not original:
            raise UserError('The original lead is no longer open, so this lead was kept as a new enquiry.')
        return {
            'type': 'ir.actions.act_window',
            'res_model': 'crm.lead',
            'res_id': original.id,
            'view_mode': 'form',
            'views': [(False, 'form')],
            'target': 'current',
        }

    def action_quao_not_duplicate(self):
        for lead in self:
            original = lead.quao_duplicate_of_id
            self.env['quao.lead.repeat'].sudo().search([('duplicate_lead_id', '=', lead.id)]).unlink()
            vals = {'quao_duplicate_of_id': False, 'quao_duplicate_match': False}
            if original and lead.user_id == original.user_id and not lead.quao_allocation_date:
                # it only had the original's owner because it looked like a repeat: release it for assignment
                vals.update({'user_id': False})
            lead.with_context(**{SKIP: True}).write(vals)
            lead.message_post(body='Marked as not a duplicate; it will be assigned as a new enquiry.',
                              subtype_xmlid='mail.mt_note')
        return True
