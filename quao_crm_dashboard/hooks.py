import logging

_logger = logging.getLogger(__name__)

LOST_REASONS = [
    'Price too high',
    'Budget constraints',
    'Location not suitable',
    'Purchased from another developer',
    'Project or unit type not suitable',
    'No response after repeated follow-ups',
    'Client postponed purchase',
    'Financing or mortgage challenges',
    'Other',
]

STAGE_KEYWORDS = [
    ('reserv', 'reservation'),
    ('negotiat', 'negotiation'),
    ('propos', 'proposal'),
    ('viewing', 'viewing'),
    ('site visit', 'viewing'),
    ('presentation', 'viewing'),
    ('qualif', 'qualified'),
]

DEFAULT_STUCK_DAYS = {
    'qualified': 14,
    'viewing': 14,
    'proposal': 21,
    'negotiation': 21,
    'reservation': 30,
}


def post_init_hook(env):
    _setup_activity_types(env)
    _setup_stages(env)
    _setup_lost_reasons(env)
    _backfill_leads(env)


def _setup_activity_types(env):
    mapping = {
        'mail.mail_activity_data_call': ('call', False),
        'mail.mail_activity_data_email': ('email', False),
        'mail.mail_activity_data_meeting': ('meeting', True),
        'mail.mail_activity_data_todo': ('other', False),
    }
    for xmlid, (channel, contact) in mapping.items():
        atype = env.ref(xmlid, raise_if_not_found=False)
        if atype and not atype.quao_channel:
            atype.write({'quao_channel': channel, 'quao_counts_as_contact': contact})


def _setup_stages(env):
    Stage = env['crm.stage'].sudo()
    stages = Stage.search([], order='sequence, id')
    # Spread sequences so new stages can be slotted in between.
    for i, stage in enumerate(stages):
        stage.sequence = (i + 1) * 10
    for stage in stages:
        if stage.quao_milestone:
            continue
        if stage.is_won:
            stage.quao_milestone = 'won'
            continue
        name = (stage.name or '').lower()
        for keyword, milestone in STAGE_KEYWORDS:
            if keyword in name:
                stage.quao_milestone = milestone
                break

    def find(milestone):
        return stages.filtered(lambda s: s.quao_milestone == milestone)[:1]

    qualified, proposal, won = find('qualified'), find('proposal'), find('won')
    if not find('viewing'):
        seq = (qualified.sequence + 5) if qualified else ((proposal.sequence - 5) if proposal else 25)
        Stage.create({'name': 'Site Viewing', 'sequence': seq, 'quao_milestone': 'viewing'})
        _logger.info('QUAO: created stage "Site Viewing"')
    if not find('reservation'):
        seq = (won.sequence - 5) if won else 85
        Stage.create({'name': 'Reservation', 'sequence': seq, 'quao_milestone': 'reservation'})
        _logger.info('QUAO: created stage "Reservation"')
    for stage in Stage.search([('quao_milestone', 'in', list(DEFAULT_STUCK_DAYS))]):
        if not stage.rotting_threshold_days:
            stage.rotting_threshold_days = DEFAULT_STUCK_DAYS[stage.quao_milestone]


def _setup_lost_reasons(env):
    Reason = env['crm.lost.reason'].sudo().with_context(active_test=False)
    existing = {(r.name or '').strip().lower() for r in Reason.search([])}
    for name in LOST_REASONS:
        if name.lower() not in existing:
            Reason.create({'name': name})


def _backfill_leads(env):
    """Give existing leads the dates the dashboard needs. Response times and
    interactions cannot be recovered for history: they start from install."""
    Lead = env['crm.lead'].sudo().with_context(active_test=False, quao_skip_hooks=True)
    Assignment = env['quao.lead.assignment'].sudo()
    leads = Lead.search([])
    _logger.info('QUAO: backfilling %s leads', len(leads))
    log_vals = []
    for lead in leads:
        vals = {
            'quao_enquiry_date': lead.create_date,
        }
        if lead.source_id:
            vals['quao_original_source_id'] = lead.source_id.id
        if lead.user_id:
            alloc = lead.date_open or lead.create_date
            vals.update({'quao_allocation_date': alloc, 'quao_first_user_id': lead.user_id.id})
            log_vals.append({
                'lead_id': lead.id,
                'date': alloc,
                'to_user_id': lead.user_id.id,
                'assigned_by_id': False,
                'method': 'import',
                'is_first_allocation': True,
            })
        stage_date = lead.date_last_stage_update or lead.write_date
        if lead.type == 'opportunity':
            vals['quao_date_opportunity'] = lead.date_conversion or lead.create_date
        if lead.won_status == 'won':
            vals['quao_date_won'] = lead.date_closed or stage_date
        elif lead.won_status == 'lost':
            vals['quao_date_lost'] = lead.date_closed or lead.write_date
        lead.write(vals)
        milestone = lead.stage_id.quao_milestone if lead.type == 'opportunity' else False
        if lead.won_status == 'won':
            milestone = 'won'
        if milestone:
            lead._quao_mark_milestone(milestone, stage_date)
    if log_vals:
        Assignment.create(log_vals)
    leads._quao_refresh_flags()
