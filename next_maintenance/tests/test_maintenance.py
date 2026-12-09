# -*- coding: utf-8 -*-
from datetime import timedelta

from odoo import fields
from odoo.tests import TransactionCase, tagged


@tagged('post_install', '-at_install')
class TestNextMaintenance(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.prop = cls.env['next.property'].create({'name': 'Maintenance Test Property'})
        rtype = cls.env['next.room.type'].create({'name': 'Std', 'property_id': cls.prop.id, 'list_price': 0})
        Room = cls.env['next.room']
        cls.free = Room.create({'name': 'MT1', 'property_id': cls.prop.id, 'room_type_id': rtype.id})
        cls.occupied = Room.create({'name': 'MT2', 'property_id': cls.prop.id, 'room_type_id': rtype.id})
        cls.dirty = Room.create({'name': 'MT3', 'property_id': cls.prop.id, 'room_type_id': rtype.id})
        cls.occupied.status = 'yellow_occupied'
        cls.dirty.status = 'red_pending_checkout'
        Users = cls.env['res.users'].with_context(no_reset_password=True)
        cls.officer = Users.create({
            'name': 'Test Officer', 'login': 'test_next_officer',
            'group_ids': [(6, 0, [cls.env.ref('base.group_user').id,
                                  cls.env.ref('next_base.group_next_maintenance_officer').id])]})
        cls.supervisor = Users.create({
            'name': 'Test Supervisor', 'login': 'test_next_supervisor',
            'group_ids': [(6, 0, [cls.env.ref('base.group_user').id,
                                  cls.env.ref('next_base.group_next_maintenance_supervisor').id])]})

    def _ticket(self, room, **kw):
        vals = {'name': 'Test ticket', 'next_room_id': room.id}
        vals.update(kw)
        return self.env['maintenance.request'].create(vals)

    def test_01_occupied_room_is_not_blocked(self):
        ticket = self._ticket(self.occupied)
        self.assertEqual(self.occupied.status, 'yellow_occupied')
        self.assertFalse(ticket.next_room_blocked)
        ticket.action_start_progress()
        ticket.action_resolve()
        ticket.action_verify()
        self.assertEqual(self.occupied.status, 'yellow_occupied')

    def test_02_dirty_room_goes_back_to_dirty(self):
        ticket = self._ticket(self.dirty)
        self.assertEqual(self.dirty.status, 'grey_blocked')
        ticket.action_start_progress()
        ticket.action_resolve()
        self.assertEqual(self.dirty.status, 'grey_blocked', 'resolved is not closed: room stays blocked')
        ticket.action_verify()
        self.assertEqual(ticket.next_state, 'verified')
        self.assertEqual(self.dirty.status, 'red_pending_checkout')

    def test_03_officer_and_supervisor_flow(self):
        ticket = self.env['maintenance.request'].with_user(self.officer).create({
            'name': 'Officer ticket', 'next_room_id': self.free.id, 'assigned_officer_id': self.officer.id})
        self.assertEqual(ticket.next_state, 'assigned')
        self.assertEqual(self.free.status, 'grey_blocked')
        ticket.with_user(self.officer).action_start_progress()
        ticket.with_user(self.officer).action_resolve()
        # the officer sees what is assigned to them; the supervisor sees everything
        self.assertIn(ticket, self.env['maintenance.request'].with_user(self.officer).search(
            [('assigned_officer_id', '=', self.officer.id)]))
        self.assertIn(ticket, self.env['maintenance.request'].with_user(self.supervisor).search([]))
        ticket.with_user(self.supervisor).action_verify()
        self.assertEqual(self.free.status, 'green_ready')

    def test_04_two_tickets_share_the_hold(self):
        t1 = self._ticket(self.free)
        t2 = self._ticket(self.free, name='Second')
        self.assertTrue(t1.next_room_blocked and t2.next_room_blocked)
        t1.action_verify()
        self.assertEqual(self.free.status, 'grey_blocked', 'still held by the second ticket')
        t2.action_verify()
        self.assertEqual(self.free.status, 'green_ready')

    def test_05_cancel_and_delete_release_the_room(self):
        ticket = self._ticket(self.free)
        ticket.archive_equipment_request()
        self.assertEqual(self.free.status, 'green_ready')
        ticket = self._ticket(self.free)
        ticket.unlink()
        self.assertEqual(self.free.status, 'green_ready')

    def test_06_one_off_equipment_not_reopened_daily(self):
        today = fields.Date.context_today(self.env.user)
        eq = self.env['maintenance.equipment'].create({
            'name': 'One-off test pump', 'next_property_id': self.prop.id, 'preventive_interval_days': 0,
            'next_maintenance_date': today - timedelta(days=1), 'maintenance_supervisor_id': self.supervisor.id})
        Equipment = self.env['maintenance.equipment']
        Equipment._cron_check_preventive_maintenance()
        ticket = eq.preventive_request_id
        self.assertTrue(ticket)
        ticket.action_verify()
        self.assertFalse(eq.next_maintenance_date)
        Equipment._cron_check_preventive_maintenance()
        self.assertEqual(self.env['maintenance.request'].search_count([('equipment_id', '=', eq.id)]), 1)

    def test_07_recurring_equipment_rolls_forward(self):
        today = fields.Date.context_today(self.env.user)
        eq = self.env['maintenance.equipment'].create({
            'name': 'Quarterly test generator', 'next_property_id': self.prop.id, 'preventive_interval_days': 90,
            'next_maintenance_date': today + timedelta(days=3)})
        self.env['maintenance.equipment']._cron_check_preventive_maintenance()
        ticket = eq.preventive_request_id
        ticket.actual_cost = 250.0
        ticket.action_verify()
        self.assertEqual(eq.next_maintenance_date, today + timedelta(days=93))
        self.assertAlmostEqual(eq.total_maintenance_cost, 250.0)

    def test_08_late_and_age(self):
        ticket = self._ticket(self.free, schedule_date=fields.Datetime.now() - timedelta(days=2),
                              request_date=fields.Date.context_today(self.env.user) - timedelta(days=5))
        self.assertTrue(ticket.is_late)
        self.assertEqual(ticket.days_open, 5)
        self.assertIn(ticket, self.env['maintenance.request'].search([('is_late', '=', True)]))

    def test_09_dashboard(self):
        today = fields.Date.context_today(self.env['maintenance.request'])
        late = self._ticket(self.free, name='Dash late', priority='3',
                            schedule_date=fields.Datetime.now() - timedelta(days=2))
        self._ticket(self.dirty, name='Dash unassigned')
        done = self._ticket(self.occupied, name='Dash done', assigned_officer_id=self.officer.id)
        done.action_verify()
        eq = self.env['maintenance.equipment'].create({
            'name': 'Dash Generator', 'next_property_id': self.prop.id, 'cost': 1000,
            'next_maintenance_date': today - timedelta(days=5)})
        self.env['next.equipment.cost.line'].create({
            'equipment_id': eq.id, 'cost_type': 'repair', 'amount': 800, 'date': today})
        dash = self.env['next.maintenance.dashboard'].with_user(self.supervisor).create({'property_id': self.prop.id})
        data = dash._dashboard_data()
        k = data['kpis']
        self.assertEqual(k['open'], 2)
        self.assertEqual(k['unassigned'], 2)
        self.assertEqual(k['late'], 1)
        self.assertEqual(k['closed'], 1)
        self.assertEqual(k['rooms_blocked'], 2)
        self.assertEqual(k['eq_overdue'], 1)
        self.assertAlmostEqual(k['cost'], 800)
        self.assertEqual(data['properties'][0]['open'], 2)
        self.assertTrue(any('high-priority' in a['text'] for a in data['alerts']))
        self.assertEqual(data['replacement_html'].count('Dash Generator'), 1, '80% of cost: replacement candidate')
        self.assertEqual(dash.display_name, 'Maintenance Dashboard')
        self.assertIn('Property by property', dash.dashboard_html)
        for name in ('action_open_tickets', 'action_open_late', 'action_open_unassigned',
                     'action_open_to_verify', 'action_open_equipment_due'):
            action = getattr(dash, name)()
            self.assertEqual(action['type'], 'ir.actions.act_window')
        late_ids = self.env['maintenance.request'].search(dash.action_open_late()['domain']).ids
        self.assertEqual(late_ids, late.ids)
