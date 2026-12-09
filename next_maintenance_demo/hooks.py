# -*- coding: utf-8 -*-
"""Sample maintenance data for the CAM sample properties."""
import logging
import random
from datetime import datetime, time, timedelta

from odoo import fields

_logger = logging.getLogger(__name__)

TEAM = [
    ('Kwesi Mensah (sample)', 'sample.maint.supervisor', 'supervisor'),
    ('Ama Owusu (sample)', 'sample.maint.officer1', 'officer'),
    ('Yaw Boateng (sample)', 'sample.maint.officer2', 'officer'),
]

# property, equipment, room, interval days, due in (days from today), penalty, purchase cost
EQUIPMENT = [
    ('The Essence', 'Standby Generator 150kVA', None, 90, -10, 1500, 45000),
    ('The Essence', 'Lift - Block A', None, 30, 5, 800, 60000),
    ('The Essence', 'Swimming Pool Pump', None, 60, 40, 200, 3500),
    ('The Essence', 'Fire Alarm Panel', None, 180, 100, 500, 8000),
    ('233 Boulevard', 'Lift', None, 30, -6, 800, 55000),
    ('233 Boulevard', 'Borehole Pump', None, 90, 12, 300, 4200),
    ('233 Boulevard', 'CCTV System', None, 180, 60, 0, 12000),
    ('233 Boulevard', 'Central Water Heater', None, 120, 3, 250, 2500),
    ('Legacy Square', 'Pool Pump', None, 60, -4, 200, 3000),
    ('Legacy Square', 'Water Treatment Plant', None, 30, 2, 400, 18000),
    ('Legacy Square', 'Split AC Unit', 'LS4', 90, 20, 100, 1200),
    ('Legacy Square', 'Security Gate Motor', None, 180, 150, 0, 2800),
    ('One Elm', 'Generator 100kVA', None, 90, 8, 1200, 38000),
    ('One Elm', 'Lift', None, 30, 25, 800, 52000),
    ('One Elm', 'Water Treatment Plant', None, 30, -1, 400, 15000),
    ('One Elm', 'Borehole Pump', None, 90, 70, 300, 4000),
]

# title, property, room (None = property-wide), raised by, priority, days ago, target state, equipment name, cost
TICKETS = [
    ('Leaking kitchen tap', 'Legacy Square', 'LS2', 'owner', '2', 38, 'verified', None, 120),
    ('AC not cooling', 'Legacy Square', 'LS4', 'guest', '3', 33, 'verified', 'Split AC Unit', 450),
    ('Bathroom light flickering', 'The Essence', 'E07', 'housekeeping', '1', 30, 'verified', None, 60),
    ('Blocked kitchen sink', 'The Essence', 'E12', 'guest', '2', 26, 'verified', None, 90),
    ('Corridor lights out - 3rd floor', 'The Essence', None, 'staff', '2', 21, 'verified', None, 210),
    ('Door lock faulty', '233 Boulevard', 'B03', 'front_desk', '3', 18, 'verified', None, 180),
    ('Low water pressure - Block B', '233 Boulevard', None, 'staff', '2', 15, 'verified', 'Borehole Pump', 650),
    ('Shower mixer broken', 'One Elm', 'O02', 'owner', '2', 12, 'verified', None, 300),
    ('Ceiling stain - possible leak', 'Legacy Square', 'LS10', 'housekeeping', '2', 9, 'resolved', None, 0),
    ('Intercom not working', 'One Elm', 'O13', 'owner', '1', 8, 'resolved', None, 0),
    ('Water heater tripping', '233 Boulevard', None, 'staff', '3', 7, 'resolved', 'Central Water Heater', 900),
    ('Lift stuck between floors', '233 Boulevard', None, 'front_desk', '3', 6, 'in_progress', 'Lift', 0),
    ('Electrical socket sparking', 'The Essence', 'E03', 'guest', '3', 5, 'in_progress', None, 0),
    ('Window will not close', 'Legacy Square', 'LS17', 'owner', '1', 5, 'in_progress', None, 0),
    ('Pool water cloudy', 'Legacy Square', None, 'staff', '2', 4, 'in_progress', 'Pool Pump', 0),
    ('Gate remote not responding', 'Legacy Square', None, 'front_desk', '2', 3, 'assigned', 'Security Gate Motor', 0),
    ('Dripping AC unit', 'One Elm', 'O07', 'guest', '1', 3, 'assigned', None, 0),
    ('Wardrobe door off hinge', 'The Essence', 'E15', 'housekeeping', '0', 2, 'assigned', None, 0),
    ('Toilet running constantly', 'Legacy Square', 'LS6', 'guest', '2', 1, 'new', None, 0),
    ('Balcony door handle loose', 'One Elm', 'O09', 'owner', '1', 1, 'new', None, 0),
    ('Car park light out', '233 Boulevard', None, 'front_desk', '1', 0, 'new', None, 0),
]


def _user(env, name, login, level):
    users = env['res.users'].with_context(no_reset_password=True)
    existing = users.search([('login', '=', login)])
    if existing:
        return existing
    group = env.ref('next_base.group_next_maintenance_%s' % level)
    return users.create({
        'name': name, 'login': login, 'email': False,
        'group_ids': [(6, 0, [env.ref('base.group_user').id, group.id])],
    })


def post_init_hook(env):
    env = env(context=dict(env.context, tracking_disable=True, mail_create_nolog=True, mail_notrack=True))
    if env['maintenance.equipment'].search_count([('name', '=', 'Standby Generator 150kVA')]):
        _logger.info('Maintenance sample data already loaded.')
        return
    props = {p.name: p for p in env['next.property'].search([
        ('name', 'in', ['The Essence', '233 Boulevard', 'Legacy Square', 'One Elm'])])}
    if len(props) < 4:
        _logger.info('Maintenance sample data: CAM sample properties not found, nothing loaded.')
        return
    rnd = random.Random(2026)
    today = fields.Date.context_today(env['res.users'])
    supervisor, officer1, officer2 = [_user(env, *t) for t in TEAM]
    officers = [officer1, officer2]
    Room = env['next.room']

    def room(prop_name, name):
        return Room.search([('property_id', '=', props[prop_name].id), ('name', '=', name)], limit=1) if name else Room

    # ---------------- equipment + cost history ----------------
    equipment = {}
    for prop_name, name, room_name, interval, due_in, penalty, cost in EQUIPMENT:
        eq = env['maintenance.equipment'].create({
            'name': name, 'next_property_id': props[prop_name].id, 'next_room_id': room(prop_name, room_name).id,
            'maintenance_supervisor_id': supervisor.id, 'preventive_interval_days': interval,
            'next_maintenance_date': today + timedelta(days=due_in), 'alert_lead_days': 7,
            'overdue_grace_days': 3, 'overdue_penalty_amount': penalty, 'cost': cost,
            'serial_no': 'SMP-%04d' % rnd.randint(1000, 9999),
        })
        equipment[(prop_name, name)] = eq
        for months_ago in range(1, rnd.randint(2, 4)):
            env['next.equipment.cost.line'].create({
                'equipment_id': eq.id, 'date': today - timedelta(days=30 * months_ago + rnd.randint(0, 20)),
                'cost_type': rnd.choice(['preventive', 'preventive', 'repair']),
                'amount': round(cost * rnd.uniform(0.01, 0.06), 2),
                'description': 'Routine service (sample)',
            })
    # one item whose upkeep is near its purchase price -> replacement recommended
    heater = equipment[('233 Boulevard', 'Central Water Heater')]
    env['next.equipment.cost.line'].create({
        'equipment_id': heater.id, 'date': today - timedelta(days=50), 'cost_type': 'repair',
        'amount': 1750.0, 'description': 'Element and thermostat replaced (sample)'})

    # a guest is in LS6: its ticket must not block the room
    occupied = room('Legacy Square', 'LS6')
    if occupied:
        occupied.sudo().write({'status': 'yellow_occupied'})

    # ---------------- tickets ----------------
    Request = env['maintenance.request']
    for i, (title, prop_name, room_name, raised_by, priority, days_ago, target, eq_name, cost) in enumerate(TICKETS):
        eq = equipment.get((prop_name, eq_name)) if eq_name else env['maintenance.equipment']
        opened = today - timedelta(days=days_ago)
        vals = {
            'name': title, 'description': '%s (sample ticket)' % title,
            'next_property_id': props[prop_name].id, 'next_room_id': room(prop_name, room_name).id,
            'equipment_id': eq.id, 'raised_by_type': raised_by, 'priority': priority,
            'maintenance_type': 'corrective', 'request_date': opened,
            'schedule_date': datetime.combine(opened + timedelta(days=2 if priority in ('2', '3') else 5), time(9)),
            'auto_block_room': bool(room_name),
        }
        if target != 'new':
            vals['assigned_officer_id'] = officers[i % 2].id
        ticket = Request.create(vals)
        if target in ('in_progress', 'resolved', 'verified'):
            ticket.action_start_progress()
        if title == 'Lift stuck between floors':
            ticket.write({'external_contractor_name': 'Otis Ghana (sample)', 'external_contractor_phone': '+233 30 000 0000',
                          'external_request_notes': 'Car stuck at level 2; technician needed with controller key.'})
            ticket.action_request_external_team()
        if target in ('resolved', 'verified'):
            if cost:
                ticket.actual_cost = cost
            ticket.action_resolve()
        if target == 'verified':
            ticket.action_verify()
            ticket.write({'close_date': opened + timedelta(days=rnd.randint(1, 4))})

    # ---------------- preventive cycle ----------------
    # Run the daily check once: opens tickets for what is due within 7 days,
    # flags overdue items and posts their penalty.
    env['maintenance.equipment']._cron_check_preventive_maintenance()
    # Complete one preventive job so its schedule rolls forward.
    water = equipment[('Legacy Square', 'Water Treatment Plant')]
    if water.preventive_request_id:
        prev = water.preventive_request_id
        prev.assigned_officer_id = officer2.id
        prev.action_start_progress()
        prev.actual_cost = 380.0
        prev.action_resolve()
        prev.action_verify()
    _logger.info('Maintenance sample data loaded: %s equipment, %s tickets.',
                 len(equipment), Request.search_count([('next_property_id', 'in', [p.id for p in props.values()])]))
