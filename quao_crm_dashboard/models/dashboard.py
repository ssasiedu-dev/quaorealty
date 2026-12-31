from collections import Counter, defaultdict
from datetime import datetime, time, timedelta

import pytz
from dateutil.relativedelta import relativedelta

from odoo import api, fields, models

from .crm_lead import AGE_BUCKETS, BUDGET_RANGES, INACTIVITY_BUCKETS, age_bucket, inactivity_bucket
from .lead_interaction import CHANNELS

PERIODS = [
    ('week', 'This week'),
    ('month', 'This month'),
    ('3m', 'Last 3 months'),
    ('6m', 'Last 6 months'),
    ('9m', 'Last 9 months'),
    ('12m', 'Last 12 months'),
    ('custom', 'Custom range'),
]
STATUSES = [
    ('all', 'All statuses'),
    ('new', 'New (not yet contacted)'),
    ('qualified', 'Qualified'),
    ('active', 'Active (open)'),
    ('won', 'Won'),
    ('lost', 'Lost'),
]
STALE_DAYS = 14
INTERVENTION_IDLE_DAYS = 30

LEAD = 'crm.lead'
INTERACTION = 'quao.lead.interaction'
ASSIGNMENT = 'quao.lead.assignment'
ACTIVITY = 'mail.activity'
REPEAT = 'quao.lead.repeat'


# ---------------------------------------------------------------------------
# Cell helpers. A cell is {'v': value, 'f': format, 'd': domain, 'm': model}.
# Cells with a domain are clickable in the dashboard and open the records.
# ---------------------------------------------------------------------------
def _ids(recs):
    if isinstance(recs, (set, list, tuple)):
        return sorted(recs)
    return recs.ids


def cnt(recs, model=LEAD):
    ids = _ids(recs)
    return {'v': len(ids), 'f': 'int', 'd': [['id', 'in', ids]], 'm': model}


def pct(num, den):
    return {'v': round(100.0 * num / den, 1) if den else 0.0, 'f': 'pct'}


def num(value, fmt='num'):
    return {'v': value, 'f': fmt}


def text(value):
    return {'v': value, 'f': 'text'}


def kpi(label, cell, sub=''):
    return {'label': label, 'sub': sub, 'cell': cell}


def table(title, columns, rows, note=''):
    return {'type': 'table', 'title': title, 'columns': columns, 'rows': rows, 'note': note}


def row(label, cells):
    return {'label': label, 'cells': cells}


def bars(title, items, note=''):
    """items: list of (label, cell)."""
    top = max([i[1]['v'] for i in items] + [0])
    return {'type': 'bars', 'title': title, 'note': note, 'max': top,
            'items': [{'label': lbl, 'cell': c} for lbl, c in items]}


def kpis(items, title=''):
    return {'type': 'kpis', 'title': title, 'items': items}


def heading(title, note=''):
    return {'type': 'heading', 'title': title, 'note': note}


class QuaoCrmDashboard(models.AbstractModel):
    _name = 'quao.crm.dashboard'
    _description = 'QUAO CRM Management Dashboard'

    # ======================================================================
    # Filters
    # ======================================================================
    @api.model
    def get_filter_options(self):
        Lead = self.env[LEAD].with_context(active_test=False)
        users = self.env['res.users']
        for (user,) in Lead._read_group([('user_id', '!=', False)], ['user_id']):
            users |= user
        users |= self.env['crm.team.member'].search([]).mapped('user_id')
        sources = self.env['utm.source']
        for (source,) in Lead._read_group([('quao_original_source_id', '!=', False)],
                                          ['quao_original_source_id']):
            sources |= source
        priority_sel = Lead._fields['priority']._description_selection(self.env)
        return {
            'periods': PERIODS,
            'statuses': STATUSES,
            'users': [[u.id, u.name] for u in users.sorted('name')],
            'projects': [[p.id, p.name] for p in self.env['quao.crm.project'].search([])],
            'sources': [[s.id, s.name] for s in sources.sorted('name')],
            'priorities': [[k, v] for k, v in priority_sel],
        }

    def _period(self, f):
        tz = pytz.timezone(self.env.user.tz or 'Africa/Accra')
        today = datetime.now(tz).date()
        period = f.get('period') or 'month'
        months = {'3m': 3, '6m': 6, '9m': 9, '12m': 12}
        start, end = today.replace(day=1), today
        if period == 'week':
            start = today - timedelta(days=today.weekday())
        elif period in months:
            start = today - relativedelta(months=months[period]) + timedelta(days=1)
        elif period == 'custom':
            start = fields.Date.to_date(f.get('date_from')) or start
            end = fields.Date.to_date(f.get('date_to')) or end
            if end < start:
                start, end = end, start

        def to_utc(d, t):
            return tz.localize(datetime.combine(d, t)).astimezone(pytz.utc).replace(tzinfo=None)

        label = '%s - %s' % (start.strftime('%d %b %Y'), end.strftime('%d %b %Y'))
        return to_utc(start, time.min), to_utc(end, time.max), label

    @staticmethod
    def _status_ok(lead, status):
        if status == 'new':
            return lead.won_status == 'pending' and lead.active and not lead.quao_first_attempt_date
        if status == 'qualified':
            return lead.quao_is_qualified
        if status == 'active':
            return lead.won_status == 'pending' and lead.active
        if status == 'won':
            return lead.won_status == 'won'
        if status == 'lost':
            return lead.won_status == 'lost'
        return True

    # ======================================================================
    # Reporting currency
    # ======================================================================
    @api.model
    def _report_currency(self):
        """Currency the dashboard reports money in (system parameter
        quao_crm_dashboard.currency, default USD)."""
        code = self.env['ir.config_parameter'].sudo().get_param('quao_crm_dashboard.currency', 'USD')
        currency = self.env['res.currency'].with_context(active_test=False).search([('name', '=', code)], limit=1)
        return currency or self.env.company.currency_id

    @api.model
    def _convert_amounts(self):
        """False (default): Expected Revenue is already typed in the reporting currency
        (QUAO prices in USD), so amounts are shown as entered.
        True: amounts are in the company currency and are converted at today's rate."""
        value = self.env['ir.config_parameter'].sudo().get_param(
            'quao_crm_dashboard.convert_from_company_currency', 'False')
        return value not in ('False', 'false', '0', '')

    def _money(self, recs, field='expected_revenue'):
        total = sum(recs.mapped(field))
        if self.env.context.get('quao_convert') and total:
            company = self.env.company
            total = company.currency_id._convert(
                total, self._report_currency(), company, fields.Date.context_today(self))
        return {'v': round(total, 2), 'f': 'money', 'd': [['id', 'in', recs.ids]], 'm': LEAD}

    # ======================================================================
    # Main entry point
    # ======================================================================
    @api.model
    def get_dashboard_data(self, filters=None):
        f = filters or {}
        self = self.with_context(quao_convert=self._convert_amounts())
        currency = self._report_currency()
        start, end, period_label = self._period(f)
        now = fields.Datetime.now()
        today = fields.Date.context_today(self)

        Lead = self.env[LEAD].with_context(active_test=False)
        domain = []
        if f.get('project_id'):
            domain.append(('quao_project_id', '=', int(f['project_id'])))
        if f.get('source_id'):
            domain.append(('quao_original_source_id', '=', int(f['source_id'])))
        if f.get('priority'):
            domain.append(('priority', '=', f['priority']))
        lead_scope_filtered = bool(domain) or (f.get('status') or 'all') != 'all'
        # Repeat enquiries still waiting to be merged are not separate enquiries.
        all_leads = Lead.search(domain + [('quao_duplicate_of_id', '=', False)])
        status = f.get('status') or 'all'
        if status != 'all':
            all_leads = all_leads.filtered(lambda l: self._status_ok(l, status))
        uid = int(f['user_id']) if f.get('user_id') else False
        leads = all_leads.filtered(lambda l: l.user_id.id == uid) if uid else all_leads

        def in_period(dt):
            return bool(dt) and start <= dt <= end

        def is_open(lead):
            return lead.active and lead.won_status == 'pending'

        ctx = {
            'f': f, 'start': start, 'end': end, 'now': now, 'today': today, 'uid': uid,
            'all_leads': all_leads, 'leads': leads, 'in_period': in_period, 'is_open': is_open,
            'scoped': lead_scope_filtered,
        }
        ctx['cohort'] = leads.filtered(lambda l: in_period(l.quao_enquiry_date))
        ctx['open_leads'] = leads.filtered(is_open)
        ctx['open_assigned'] = ctx['open_leads'].filtered('user_id')
        # Leads allocated before tracking began have no logged interactions, so
        # follow-up figures only judge leads allocated since then ("tracked").
        track_start = self.env[LEAD]._quao_tracking_start()
        ctx['track_start'] = track_start
        ctx['tracked'] = ctx['open_assigned'].filtered(lambda l: l._quao_is_tracked(track_start))
        ctx['legacy'] = ctx['open_assigned'] - ctx['tracked']
        ctx['overdue'] = self._overdue_activities(ctx['open_leads'], today)

        def idle(lead):
            ref = (lead.quao_last_meaningful_date or lead.quao_allocation_date
                   or lead.quao_enquiry_date or lead.create_date or now)
            if track_start and ref < track_start:
                ref = track_start
            return (now - ref).days
        ctx['idle_days'] = {lead.id: idle(lead) for lead in ctx['open_leads']}

        distribution = self._tab_distribution(ctx)
        response = self._tab_response(ctx)
        conversion = self._tab_conversion(ctx)
        marketing = self._tab_marketing(ctx)

        cohort = ctx['cohort']
        reserved_p = leads.filtered(lambda l: in_period(l.quao_date_reserved))
        won_p = leads.filtered(lambda l: in_period(l.quao_date_won))
        unassigned = all_leads.filtered(lambda l: is_open(l) and not l.user_id)
        overdue_acts = self.env[ACTIVITY].browse(
            [a for ids in ctx['overdue'].values() for a in ids])
        header = [
            kpi('Total enquiries', cnt(cohort), 'Received in selected period'),
            kpi('Unassigned leads', cnt(unassigned), 'Awaiting management allocation'),
            kpi('Overdue follow-ups', cnt(overdue_acts, ACTIVITY), 'Activities past due'),
            kpi('Reservations', cnt(reserved_p), 'Within selected period'),
            kpi('Sales won', cnt(won_p), 'Within selected period'),
            kpi('Sales value', self._money(won_p), 'Won within selected period'),
        ]
        return {
            'period_label': period_label,
            'currency': {
                'name': currency.name,
                'symbol': currency.symbol or currency.name,
                'position': currency.position or 'before',
            },
            'response_target': self.env[LEAD]._quao_response_target(),
            'header': header,
            'tabs': [
                {'key': 'distribution', 'label': '1 · Lead distribution', 'blocks': distribution},
                {'key': 'response', 'label': '2 · Response & follow-up', 'blocks': response},
                {'key': 'conversion', 'label': '3 · Conversion & pipeline', 'blocks': conversion},
                {'key': 'marketing', 'label': '4 · Marketing & performance', 'blocks': marketing},
            ],
        }

    def _overdue_activities(self, leads, today):
        """{lead_id: [activity ids past due]}"""
        result = defaultdict(list)
        if not leads:
            return result
        acts = self.env[ACTIVITY].search_fetch([
            ('res_model', '=', LEAD),
            ('res_id', 'in', leads.ids),
            ('date_deadline', '<', today),
        ], ['res_id'])
        for act in acts:
            result[act.res_id].append(act.id)
        return result

    def _fmt_date(self, dt):
        if not dt:
            return ''
        tz = pytz.timezone(self.env.user.tz or 'Africa/Accra')
        return pytz.utc.localize(dt).astimezone(tz).strftime('%d %b %Y')

    @staticmethod
    def _group(records, key):
        groups = defaultdict(lambda: records.browse())
        for rec in records:
            groups[key(rec)] |= rec
        return groups

    @staticmethod
    def _label(record, empty='Not set'):
        return record.display_name if record else empty

    # ======================================================================
    # View 1 - Lead distribution (section A)
    # ======================================================================
    def _tab_distribution(self, c):
        Assign = self.env[ASSIGNMENT]
        adom = [('date', '>=', c['start']), ('date', '<=', c['end']), ('to_user_id', '!=', False)]
        if c['scoped']:
            adom.append(('lead_id', 'in', c['all_leads'].ids))
        if c['uid']:
            adom.append(('to_user_id', '=', c['uid']))
        logs = Assign.search(adom)
        per_user = defaultdict(set)
        first_per_user = defaultdict(set)
        re_per_user = defaultdict(set)
        for log in logs:
            per_user[log.to_user_id].add(log.lead_id.id)
            (first_per_user if log.is_first_allocation else re_per_user)[log.to_user_id].add(log.lead_id.id)
        allocated_ids = set().union(*per_user.values()) if per_user else set()
        allocated = self.env[LEAD].with_context(active_test=False).browse(sorted(allocated_ids))
        unassigned = c['all_leads'].filtered(lambda l: c['is_open'](l) and not l.user_id)
        rdom = [('date', '>=', c['start']), ('date', '<=', c['end'])]
        if c['scoped']:
            rdom.append(('lead_id', 'in', c['all_leads'].ids))
        if c['uid']:
            rdom.append(('user_id', '=', c['uid']))
        repeats = self.env[REPEAT].search(rdom)
        counts = {u: len(ids) for u, ids in per_user.items()}
        n_users = len(counts)
        avg = round(sum(counts.values()) / n_users, 1) if n_users else 0
        hi = max(counts.items(), key=lambda kv: kv[1]) if counts else None
        lo = min(counts.items(), key=lambda kv: kv[1]) if counts else None

        blocks = [kpis([
            kpi('Leads received', cnt(c['cohort']), 'Enquiry date in period'),
            kpi('Leads allocated', cnt(allocated_ids), 'By allocation date, not enquiry date'),
            kpi('Still unassigned', cnt(unassigned), 'Open leads with no salesperson'),
            kpi('Average per associate', num(avg), '{:,} associate(s) received leads'.format(n_users)),
            kpi('Highest allocation', cnt(per_user[hi[0]]) if hi else num(0), hi[0].name if hi else '-'),
            kpi('Lowest allocation', cnt(per_user[lo[0]]) if lo else num(0), lo[0].name if lo else '-'),
            kpi('Repeat enquiries', cnt(repeats, REPEAT), 'Duplicates kept with the original owner'),
        ])]

        total = sum(counts.values())
        rows = []
        for user, ids in sorted(per_user.items(), key=lambda kv: -len(kv[1])):
            rows.append(row(user.name, [
                cnt(ids),
                cnt(first_per_user.get(user, set())),
                cnt(re_per_user.get(user, set())),
                pct(len(ids), total),
            ]))
        blocks.append(table(
            'Leads allocated per associate',
            ['Leads allocated', 'New allocations', 'Received by reassignment', 'Share'],
            rows,
            'Counted on the date management (or the assignment rule) allocated the lead.'))

        by_project = self._group(allocated, lambda l: l.quao_project_id)
        blocks.append(bars('Allocated by development', [
            (self._label(p), cnt(recs)) for p, recs in sorted(by_project.items(), key=lambda kv: -len(kv[1]))]))
        by_source = self._group(allocated, lambda l: l.quao_original_source_id)
        blocks.append(bars('Allocated by source', [
            (self._label(s, 'Not recorded'), cnt(recs)) for s, recs in sorted(by_source.items(), key=lambda kv: -len(kv[1]))]))
        by_method = defaultdict(set)
        method_labels = dict(Assign._fields['method']._description_selection(self.env))
        for log in logs:
            by_method[method_labels.get(log.method, log.method)].add(log.id)
        blocks.append(bars('How leads were allocated', [
            (lbl, cnt(ids, ASSIGNMENT)) for lbl, ids in sorted(by_method.items(), key=lambda kv: -len(kv[1]))]))
        return blocks

    # ======================================================================
    # View 2 - Response & follow-up (sections B, E)
    # ======================================================================
    def _tab_response(self, c):
        now = c['now']
        target = self.env[LEAD]._quao_response_target()
        open_assigned = c['tracked']
        legacy = c['legacy']
        since = self._fmt_date(c['track_start'])
        awaiting = open_assigned.filtered(lambda l: not l.quao_first_attempt_date)
        not_reached = open_assigned.filtered(lambda l: l.quao_first_attempt_date and not l.quao_first_contact_date)
        no_next = open_assigned.filtered(lambda l: not l.activity_ids)
        overdue_map = c['overdue']
        overdue_leads = c['open_leads'].filtered(lambda l: l.id in overdue_map)
        overdue_acts = [a for ids in overdue_map.values() for a in ids]
        stale_cut = now - timedelta(days=STALE_DAYS)
        stale = open_assigned.filtered(
            lambda l: not l.quao_last_meaningful_date or l.quao_last_meaningful_date < stale_cut)

        base = c['all_leads']
        if c['uid']:
            base = base.filtered(lambda l: l.quao_first_user_id.id == c['uid'])
        track_start = c['track_start']
        alloc_cohort = base.filtered(
            lambda l: c['in_period'](l.quao_allocation_date)
            and (not track_start or l.quao_allocation_date >= track_start))
        responded = alloc_cohort.filtered('quao_first_attempt_date')
        in_target = alloc_cohort.filtered('quao_responded_in_target')
        same_day = alloc_cohort.filtered('quao_responded_same_day')
        avg_hours = round(sum(responded.mapped('quao_response_hours')) / len(responded), 2) if responded else 0.0

        blocks = [kpis([
            kpi('Awaiting first contact', cnt(awaiting), 'Assigned, no attempt recorded'),
            kpi('Attempted, not yet reached', cnt(not_reached), 'No successful contact yet'),
            kpi('No next activity', cnt(no_next), 'No follow-up scheduled'),
            kpi('Leads with overdue activities', cnt(overdue_leads), '{:,} activities past due'.format(len(overdue_acts))),
            kpi('No meaningful interaction', cnt(stale), 'In the last %s days' % STALE_DAYS),
            kpi('Older open leads', cnt(legacy), 'Allocated before %s; not counted here' % since if since else 'None'),
        ], ('Right now (open leads allocated since tracking began on %s)' % since) if since
           else 'Right now (open leads)'), kpis([
            kpi('Average first response', num(avg_hours, 'hours'), 'Working hours, allocation to first attempt'),
            kpi('Contacted within %g hrs' % target, pct(len(in_target), len(alloc_cohort)),
                '{:,} of {:,} leads allocated in period'.format(len(in_target), len(alloc_cohort))),
            kpi('Contacted same working day', pct(len(same_day), len(alloc_cohort)),
                '{:,} of {:,} leads'.format(len(same_day), len(alloc_cohort))),
            kpi('Leads allocated in period', cnt(alloc_cohort),
                ('First allocated on or after %s' % since) if since else 'First allocation date'),
        ], 'Response speed (leads first allocated in the period)')]

        # Per associate
        by_first = self._group(alloc_cohort, lambda l: l.quao_first_user_id)
        by_current = self._group(open_assigned, lambda l: l.user_id)
        all_by_current = self._group(c['open_assigned'], lambda l: l.user_id)
        users = sorted(set(by_first) | set(by_current), key=lambda u: u.name or '')
        rows = []
        for user in users:
            coh = by_first.get(user, self.env[LEAD])
            cur = by_current.get(user, self.env[LEAD])
            resp = coh.filtered('quao_first_attempt_date')
            rows.append(row(user.name, [
                cnt(coh),
                num(round(sum(resp.mapped('quao_response_hours')) / len(resp), 2) if resp else 0.0, 'hours'),
                pct(len(coh.filtered('quao_responded_in_target')), len(coh)),
                pct(len(coh.filtered('quao_responded_same_day')), len(coh)),
                cnt(cur.filtered(lambda l: not l.quao_first_attempt_date)),
                cnt(cur.filtered(lambda l: not l.activity_ids)),
                cnt(all_by_current.get(user, self.env[LEAD]).filtered(lambda l: l.id in overdue_map)),
            ]))
        blocks.append(table(
            'Response and follow-up by associate',
            ['Allocated in period', 'Avg response', 'Within %g hrs' % target, 'Same day',
             'Awaiting contact (now)', 'No next activity (now)', 'Overdue (now)'],
            rows,
            'Response figures are credited to the associate who first received the lead. '
            '"Now" columns show the current salesperson\'s open leads.'))

        # Inactivity and ageing (section E)
        idle = c['idle_days']
        labels = dict(INACTIVITY_BUCKETS)
        by_idle = defaultdict(list)
        for lead in open_assigned:
            by_idle[inactivity_bucket(idle[lead.id])].append(lead.id)
        blocks.append(bars('Time since last meaningful interaction (open, assigned leads since tracking began)', [
            (labels[key], cnt(by_idle.get(key, []))) for key, _ in INACTIVITY_BUCKETS],
            'Counted from the last reached / replied / held interaction, or from allocation if there is none.'))

        by_age = defaultdict(list)
        for lead in c['open_leads']:
            enquiry = lead.quao_enquiry_date or lead.create_date or c['now']
            by_age[age_bucket((c['now'] - enquiry).days)].append(lead.id)
        rows = []
        for key, label in AGE_BUCKETS:
            age, meaning = label.split(': ', 1)
            rows.append(row(age, [cnt(by_age.get(key, [])), text(meaning.capitalize())]))
        blocks.append(table('Lead ageing (open leads, by enquiry date)', ['Leads', 'Management interpretation'], rows,
                            'Age is not the same as neglect: compare with the interaction chart above.'))
        return blocks

    # ======================================================================
    # View 3 - Conversion & pipeline (sections C, F, G)
    # ======================================================================
    @staticmethod
    def _contacted(lead):
        return bool(lead.quao_first_contact_date or lead.quao_date_qualified or lead.quao_date_viewing
                    or lead.quao_date_proposal or lead.quao_date_reserved or lead.quao_date_won)

    def _funnel(self, leads):
        allocated = leads.filtered(lambda l: l.quao_allocation_date or l.user_id)
        return {
            'received': leads,
            'allocated': allocated,
            'contacted': leads.filtered(self._contacted),
            'qualified': leads.filtered('quao_date_qualified'),
            'opportunity': leads.filtered('quao_date_opportunity'),
            'viewing': leads.filtered('quao_date_viewing'),
            'proposal': leads.filtered('quao_date_proposal'),
            'reservation': leads.filtered('quao_date_reserved'),
            'won': leads.filtered('quao_date_won'),
        }

    def _tab_conversion(self, c):
        cohort = c['cohort']
        fn = self._funnel(cohort)
        steps = [
            ('received', 'Received'), ('allocated', 'Allocated'), ('contacted', 'Successfully contacted'),
            ('qualified', 'Qualified'), ('opportunity', 'Progressed to opportunity'),
            ('viewing', 'Viewing / presentation'), ('proposal', 'Proposal / payment schedule'),
            ('reservation', 'Reservation'), ('won', 'Sale won'),
        ]
        n = {k: len(v) for k, v in fn.items()}
        blocks = [kpis([
            kpi('Contact rate', pct(n['contacted'], n['allocated']), 'Contacted ÷ allocated'),
            kpi('Qualification rate', pct(n['qualified'], n['contacted']), 'Qualified ÷ contacted'),
            kpi('Viewing rate', pct(n['viewing'], n['qualified']), 'Viewings ÷ qualified'),
            kpi('Reservation rate', pct(n['reservation'], n['allocated']), 'Reservations ÷ allocated'),
            kpi('Sales conversion', pct(n['won'], n['allocated']), 'Won ÷ allocated'),
        ], 'Conversion of leads received in the period (cohort)')]

        rows, prev = [], None
        for key, label in steps:
            rows.append(row(label, [cnt(fn[key]), pct(n[key], n['received']),
                                    pct(n[key], n[prev]) if prev else num('', 'text')]))
            prev = key
        blocks.append(table(
            'Sales funnel', ['Leads', '% of received', '% of previous step'], rows,
            'Each lead is counted at every milestone it has reached so far, even if a stage was skipped.'))

        # Per associate
        rows = []
        by_user = self._group(cohort, lambda l: l.user_id)
        for user, recs in sorted(by_user.items(), key=lambda kv: -len(kv[1])):
            u = self._funnel(recs)
            rows.append(row(self._label(user, 'Unassigned'), [
                cnt(u['allocated']), cnt(u['contacted']), cnt(u['qualified']), cnt(u['viewing']),
                cnt(u['reservation']), cnt(u['won']),
                pct(len(u['contacted']), len(u['allocated'])),
                pct(len(u['reservation']), len(u['allocated'])),
                pct(len(u['won']), len(u['allocated'])),
            ]))
        blocks.append(table(
            'Conversion by associate',
            ['Allocated', 'Contacted', 'Qualified', 'Viewings', 'Reservations', 'Won',
             'Contact rate', 'Reservation rate', 'Conversion'],
            rows, 'Volume alone does not show performance: compare the rates.'))

        # Qualification quality (section F)
        q = cohort
        blocks.append(bars('Lead quality (leads received in the period)', [
            ('Development confirmed', cnt(q.filtered('quao_project_id'))),
            ('Budget known', cnt(q.filtered('quao_budget_range'))),
            ('Property type confirmed', cnt(q.filtered('quao_property_type'))),
            ('Buying timeline known', cnt(q.filtered('quao_timeline'))),
            ('Decision-maker identified', cnt(q.filtered('quao_decision_maker'))),
            ('Meets all qualification criteria', cnt(q.filtered('quao_is_qualified'))),
            ('Not suitable', cnt(q.filtered('quao_not_suitable'))),
        ], 'Out of {:,} leads received.'.format(len(q))))

        # Pipeline (section G) - current snapshot
        opps = c['open_leads'].filtered(lambda l: l.type == 'opportunity')
        milestone = lambda l: l.stage_id.quao_milestone  # noqa: E731
        awaiting_prop = opps.filtered(lambda l: milestone(l) in (False, 'qualified', 'viewing'))
        negotiation = opps.filtered(lambda l: milestone(l) == 'negotiation')
        awaiting_res = opps.filtered(lambda l: milestone(l) in ('proposal', 'negotiation'))
        stuck = opps.filtered('is_rotting')
        blocks.append(kpis([
            kpi('Active opportunities', cnt(opps), 'Open, right now'),
            kpi('Potential sales value', self._money(opps), 'Expected revenue'),
            kpi('Weighted value', self._money(opps, 'prorated_revenue'), 'Expected revenue × probability'),
            kpi('Awaiting proposal', cnt(awaiting_prop), 'Before proposal stage'),
            kpi('Under negotiation', cnt(negotiation), 'Negotiation stage'),
            kpi('Awaiting reservation', cnt(awaiting_res), 'Proposal sent / negotiating'),
            kpi('Stuck in stage too long', cnt(stuck), 'Past the stage\'s day limit'),
        ], 'Opportunity pipeline (right now)'))

        by_stage = self._group(opps, lambda l: l.stage_id)
        blocks.append(table('Pipeline by stage', ['Opportunities', 'Potential value', 'Stuck'], [
            row(self._label(stage), [cnt(recs), self._money(recs), cnt(recs.filtered('is_rotting'))])
            for stage, recs in sorted(by_stage.items(), key=lambda kv: (kv[0].sequence, kv[0].id))]))
        by_user = self._group(opps, lambda l: l.user_id)
        blocks.append(table('Pipeline by associate', ['Opportunities', 'Potential value', 'Weighted value'], [
            row(self._label(user, 'Unassigned'), [cnt(recs), self._money(recs), self._money(recs, 'prorated_revenue')])
            for user, recs in sorted(by_user.items(), key=lambda kv: -sum(kv[1].mapped('expected_revenue')))]))
        by_project = self._group(opps, lambda l: l.quao_project_id)
        blocks.append(table('Pipeline by development', ['Opportunities', 'Potential value', 'Weighted value'], [
            row(self._label(p), [cnt(recs), self._money(recs), self._money(recs, 'prorated_revenue')])
            for p, recs in sorted(by_project.items(), key=lambda kv: -sum(kv[1].mapped('expected_revenue')))]))
        return blocks

    # ======================================================================
    # View 4 - Marketing & performance (sections D, H, I, J, K)
    # ======================================================================
    def _performance_table(self, title, groups, empty_label, note=''):
        rows = []
        for key, recs in sorted(groups.items(), key=lambda kv: -len(kv[1])):
            fn = self._funnel(recs)
            won = fn['won']
            rows.append(row(self._label(key, empty_label), [
                cnt(recs), cnt(fn['contacted']), cnt(fn['qualified']), cnt(fn['viewing']),
                cnt(fn['reservation']), cnt(won), self._money(won),
                pct(len(fn['reservation']), len(recs)), pct(len(won), len(recs)),
            ]))
        return table(title, ['Leads received', 'Contacted', 'Qualified', 'Viewings', 'Reservations',
                             'Won', 'Sales value', 'Reservation rate', 'Conversion'], rows, note)

    def _tab_marketing(self, c):
        cohort = c['cohort']
        blocks = [heading('Lead source and development performance',
                          'Leads received in the period, followed to today. Source is the original source.')]
        blocks.append(self._performance_table(
            'Performance by lead source', self._group(cohort, lambda l: l.quao_original_source_id),
            'Not recorded', 'Do not judge a channel by enquiry volume alone: compare reservation and conversion rates.'))
        blocks.append(self._performance_table(
            'Performance by development', self._group(cohort, lambda l: l.quao_project_id), 'Not set'))

        # Lost leads (section H)
        lost = c['leads'].filtered(lambda l: l.won_status == 'lost' and c['in_period'](l.quao_date_lost))
        no_reason = lost.filtered(lambda l: not l.lost_reason_id)
        blocks.append(heading('Lost leads', 'Leads marked Lost during the period.'))
        blocks.append(kpis([
            kpi('Lost leads', cnt(lost), 'In selected period'),
            kpi('Lost without a reason', cnt(no_reason), 'Incomplete records'),
            kpi('% without a reason', pct(len(no_reason), len(lost)), 'Should be 0%'),
        ]))
        budget_labels = dict(BUDGET_RANGES)
        for title, key, empty in [
            ('Lost by reason', lambda l: l.lost_reason_id, 'No reason recorded'),
            ('Lost by associate', lambda l: l.user_id, 'Unassigned'),
            ('Lost by development', lambda l: l.quao_project_id, 'Not set'),
            ('Lost by source', lambda l: l.quao_original_source_id, 'Not recorded'),
        ]:
            groups = self._group(lost, key)
            blocks.append(bars(title, [(self._label(k, empty), cnt(recs))
                                       for k, recs in sorted(groups.items(), key=lambda kv: -len(kv[1]))]))
        by_budget = defaultdict(list)
        for lead in lost:
            by_budget[budget_labels.get(lead.quao_budget_range, 'Budget not known')].append(lead.id)
        blocks.append(bars('Lost by budget range', [(lbl, cnt(ids)) for lbl, ids in
                                                    sorted(by_budget.items(), key=lambda kv: -len(kv[1]))]))

        # Associate activity (section I)
        Inter = self.env[INTERACTION]
        idom = [('date', '>=', c['start']), ('date', '<=', c['end'])]
        if c['scoped']:
            idom.append(('lead_id', 'in', c['all_leads'].ids))
        if c['uid']:
            idom.append(('user_id', '=', c['uid']))
        inters = Inter.search(idom)
        by_user = self._group(inters, lambda i: i.user_id)
        open_by_user = self._group(c['tracked'], lambda l: l.user_id)
        channel_keys = ['call', 'whatsapp', 'email', 'sms', 'meeting', 'viewing']
        channel_labels = dict(CHANNELS)
        rows = []
        for user in sorted(set(by_user) | set(open_by_user), key=lambda u: u.name or ''):
            recs = by_user.get(user, Inter)
            cur = open_by_user.get(user, self.env[LEAD])
            cells = [cnt(recs.filtered(lambda i, ch=ch: i.channel == ch), INTERACTION) for ch in channel_keys]
            cells += [
                cnt(recs.filtered(lambda i: i.origin == 'activity'), INTERACTION),
                cnt(recs.filtered('is_contact'), INTERACTION),
                cnt(set(recs.mapped('lead_id').ids)),
                cnt(cur.filtered(lambda l: l.id in c['overdue'])),
                cnt(cur.filtered(lambda l: not l.activity_ids)),
            ]
            rows.append(row(self._label(user, 'Unknown'), cells))
        blocks.append(heading('Associate activity and productivity',
                              'Recorded interactions in the period. Unrecorded calls or WhatsApp messages cannot be counted.'))
        blocks.append(table('Activity by associate',
                            [channel_labels[ch] for ch in channel_keys] +
                            ['Activities completed', 'Meaningful contacts', 'Leads worked',
                             'Overdue (now)', 'No next action (now)'],
                            rows, 'This is about consistent engagement, not a call-count competition.'))

        # Reassignment and intervention (section J)
        Assign = self.env[ASSIGNMENT]
        rdom = [('date', '>=', c['start']), ('date', '<=', c['end']),
                '|', ('is_reassignment', '=', True), ('is_unassignment', '=', True)]
        if c['scoped']:
            rdom.append(('lead_id', 'in', c['all_leads'].ids))
        if c['uid']:
            rdom += ['|', ('from_user_id', '=', c['uid']), ('to_user_id', '=', c['uid'])]
        rlogs = Assign.search(rdom)
        reassigned = rlogs.filtered('is_reassignment')
        pooled = rlogs.filtered('is_unassignment')
        idle = c['idle_days']
        overdue = c['overdue']
        tracked_ids = set(c['tracked'].ids)
        missed = c['open_assigned'].filtered(lambda l: len(overdue.get(l.id, [])) >= 2)
        needs = c['open_assigned'].filtered(
            lambda l: l.quao_intervention_flag or len(overdue.get(l.id, [])) >= 2
            or (l.id in tracked_ids and idle[l.id] >= INTERVENTION_IDLE_DAYS))
        no_progress = c['open_leads'].filtered('is_rotting')
        blocks.append(heading('Reassignment and management intervention'))
        blocks.append(kpis([
            kpi('Reassignments', cnt(reassigned, ASSIGNMENT), 'In selected period'),
            kpi('Returned to pool', cnt(pooled, ASSIGNMENT), 'In selected period'),
            kpi('Awaiting intervention', cnt(needs), 'Flagged, 2+ overdue, or idle %s+ days' % INTERVENTION_IDLE_DAYS),
            kpi('Repeated missed follow-ups', cnt(missed), '2 or more overdue activities'),
            kpi('No progress in stage', cnt(no_progress), 'Past the stage\'s day limit'),
            kpi('Flagged by management', cnt(c['open_leads'].filtered('quao_intervention_flag')), 'Manual flag'),
        ]))
        by_reason = self._group(rlogs, lambda a: a.reason_id)
        blocks.append(bars('Reassignments by reason', [
            (self._label(r, 'No reason given'), cnt(recs, ASSIGNMENT))
            for r, recs in sorted(by_reason.items(), key=lambda kv: -len(kv[1]))]))
        by_from = self._group(rlogs.filtered('from_user_id'), lambda a: a.from_user_id)
        blocks.append(bars('Leads taken away from associate', [
            (self._label(u), cnt(recs, ASSIGNMENT))
            for u, recs in sorted(by_from.items(), key=lambda kv: -len(kv[1]))]))
        return blocks
