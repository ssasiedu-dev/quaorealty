# -*- coding: utf-8 -*-
from datetime import date

from odoo.tests import TransactionCase, tagged


@tagged('post_install', '-at_install')
class TestCamFee(TransactionCase):
    """Replays a few Legacy Square lines of the October 2026 deck (dated 2031 so the
    tests never clash with real or sample CAM periods)."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.usd = cls.env.ref('base.USD')
        cls.prop = cls.env['next.property'].create({
            'name': 'Legacy Square Test', 'cam_enabled': True, 'cam_currency_id': cls.usd.id,
            'cam_allocation_order': 'current_first',
        })
        RoomType = cls.env['next.room.type']
        cls.studio = RoomType.create({'name': 'Studio', 'property_id': cls.prop.id, 'list_price': 0, 'cam_fee': 180})
        cls.three = RoomType.create({'name': 'Three Bed', 'property_id': cls.prop.id, 'list_price': 0, 'cam_fee': 250})
        Partner = cls.env['res.partner']
        cls.kotey = Partner.create({'name': 'Nii Kotey (test)', 'is_property_owner': True})
        cls.quaye = Partner.create({'name': 'Sydney Quaye (test)', 'is_property_owner': True})
        Room = cls.env['next.room']
        cls.ls1 = Room.create({'name': 'LS1', 'property_id': cls.prop.id, 'room_type_id': cls.three.id,
                               'owner_id': cls.kotey.id})
        cls.ls4 = Room.create({'name': 'LS4', 'property_id': cls.prop.id, 'room_type_id': cls.studio.id,
                               'owner_id': cls.quaye.id})
        cls.ls9 = Room.create({'name': 'LS9', 'property_id': cls.prop.id, 'room_type_id': cls.studio.id,
                               'cam_billable': False})
        Charge = cls.env['next.cam.charge']
        Charge.create({'charge_type': 'opening', 'date': date(2031, 9, 30), 'room_id': cls.ls1.id, 'amount': 11132.5})
        Charge.create({'charge_type': 'opening', 'date': date(2031, 9, 30), 'room_id': cls.ls4.id, 'amount': 400})
        cls.period = cls.env['next.cam.period'].create({
            'date_from': date(2031, 10, 14), 'exchange_rate': 12.0, 'property_ids': [(6, 0, cls.prop.ids)],
            'cam_currency_id': cls.usd.id,
        })

    def _pay(self, room, amount, day):
        pay = self.env['next.cam.payment'].create({'room_id': room.id, 'amount': amount, 'date': date(2031, 10, day)})
        pay.action_post()
        return pay

    def _line(self, room):
        return self.period.charge_ids.filtered(lambda c: c.room_id == room)

    def test_01_period_and_charges(self):
        self.assertEqual(self.period.date_from, date(2031, 10, 1))
        self.assertEqual(self.period.name, 'October 2031')
        self.period.action_generate_charges()
        self.assertEqual(self.period.state, 'open')
        self.assertEqual(self.period.charge_ids.mapped('room_id'), self.ls1 | self.ls4)  # LS9 not billable
        self.assertEqual(self._line(self.ls1).amount, 250)
        self.assertEqual(self._line(self.ls1).partner_id, self.kotey)
        # running again does not double-charge
        self.period.action_generate_charges()
        self.assertEqual(len(self.period.charge_ids), 2)

    def test_02_receipt_split_and_statement(self):
        self.period.action_generate_charges()
        pay = self._pay(self.ls4, 300, 15)  # LS4: owed 400, fee 180, paid 300
        self.assertAlmostEqual(pay.amount_current, 180)
        self.assertAlmostEqual(pay.amount_arrears, 120)
        self.assertAlmostEqual(pay.amount_advance, 0)
        line = self._line(self.ls4)
        self.assertAlmostEqual(line.opening_balance, 400)
        self.assertAlmostEqual(line.amount_paid, 300)
        self.assertAlmostEqual(line.closing_balance, 280)
        self.assertEqual(line.status, 'partial')
        # LS1 never paid: 11132.5 + 250
        self.assertAlmostEqual(self._line(self.ls1).closing_balance, 11382.5)
        self.assertEqual(self._line(self.ls1).status, 'owing')
        # a second part-payment in the same month doesn't claim the month's fee again
        pay2 = self._pay(self.ls4, 400, 20)
        self.assertAlmostEqual(pay2.amount_current, 0)
        self.assertAlmostEqual(pay2.amount_arrears, 280)
        self.assertAlmostEqual(pay2.amount_advance, 120)
        self.assertAlmostEqual(self._line(self.ls4).closing_balance, -120)
        self.assertEqual(self._line(self.ls4).status, 'credit')
        self.assertAlmostEqual(self.ls4.cam_balance, -120)

    def test_03_waiver_and_cancel(self):
        self.period.action_generate_charges()
        waiver = self.env['next.cam.waiver'].create({
            'room_id': self.ls1.id, 'amount': 382.5, 'date': date(2031, 10, 25), 'reason': 'Agreed discount'})
        self.assertAlmostEqual(self._line(self.ls1).closing_balance, 11382.5)  # not approved yet
        waiver.action_approve()
        self.assertAlmostEqual(self._line(self.ls1).amount_waived, 382.5)
        self.assertAlmostEqual(self._line(self.ls1).closing_balance, 11000)
        pay = self._pay(self.ls1, 1000, 26)
        self.assertAlmostEqual(self._line(self.ls1).closing_balance, 10000)
        pay.action_cancel()
        self.assertAlmostEqual(self._line(self.ls1).closing_balance, 11000)

    def test_04_report(self):
        self.period.action_generate_charges()
        self._pay(self.ls4, 300, 15)
        self.env['next.room.expense'].create({
            'scope': 'property', 'property_id': self.prop.id, 'amount': 1200.0,
            'date': date(2031, 10, 5), 'period_month': '10', 'period_year': '2031',
            'currency_id': self.env.company.currency_id.id,
            'category_id': self.env.ref('next_owner_portal.expense_category_electricity').id,
        })
        wiz = self.env['next.cam.report.wizard'].create({'period_id': self.period.id,
                                                         'property_ids': [(6, 0, self.prop.ids)]})
        data = wiz._get_report_data()
        fig = data['figures'][self.prop.id]
        self.assertAlmostEqual(fig['expected'], 430)
        self.assertAlmostEqual(fig['current'], 180)
        self.assertAlmostEqual(fig['arrears'], 120)
        self.assertAlmostEqual(fig['total'], 300)
        expected_exp = wiz._to_cam(self.period, 1200.0)
        self.assertAlmostEqual(data['cam_vs_exp'][self.prop.id]['expenses'], expected_exp)
        self.assertAlmostEqual(data['cam_vs_exp'][self.prop.id]['surplus_current'], 180 - expected_exp)
        self.assertEqual(len(data['defaulters']), 1)
        self.assertEqual(data['defaulters'][0]['lines'].mapped('room_id.name'), ['LS1', 'LS4'])
        self.assertTrue(data['ytd'])
        html, _fmt = self.env['ir.actions.report']._render_qweb_html(
            'next_cam_fee.report_cam_monthly', wiz.ids)
        html = html.decode() if isinstance(html, bytes) else html
        self.assertIn('CAM FEE RECEIPTS ANALYSIS OCTOBER 2031', html)
        self.assertIn('LS4', html)

    def test_05_shared_expense(self):
        other = self.env['next.property'].create({'name': 'One Elm Test', 'cam_enabled': True})
        shared = self.env['next.cam.shared.expense'].create({
            'name': 'General staff salary', 'date': date(2031, 10, 31), 'period_month': '10',
            'period_year': '2031', 'amount_total': 100.0,
            'category_id': self.env.ref('next_owner_portal.expense_category_general_salary').id,
            'property_ids': [(6, 0, (self.prop | other).ids)],
        })
        shared.action_allocate()
        self.assertEqual(len(shared.expense_ids), 2)
        self.assertAlmostEqual(sum(shared.expense_ids.mapped('amount')), 100.0)
        self.assertTrue(all(shared.expense_ids.mapped('include_in_cam')))
        shared.action_reset()
        self.assertFalse(shared.expense_ids)

    def test_06_suite_currency_setting(self):
        eur = self.env.ref('base.EUR')
        self.env.company.next_currency_id = eur
        self.assertEqual(self.env.company._next_currency(), eur)
        prop = self.env['next.property'].create({'name': 'Currency Test Property'})
        self.assertEqual(prop.currency_id, eur)
        self.assertEqual(prop.cam_currency_id, eur)
        expense = self.env['next.room.expense'].create({
            'scope': 'property', 'property_id': prop.id, 'amount': 10.0, 'date': date(2031, 10, 5)})
        self.assertEqual(expense.currency_id, eur)
        self.assertAlmostEqual(self.env.company._next_convert(10.0, eur), 10.0)
        self.env.company.next_currency_id = False
        self.assertEqual(self.env.company._next_currency(), self.env.company.currency_id)

    def test_07_dashboard(self):
        self.period.action_generate_charges()
        self._pay(self.ls4, 300, 15)
        dash = self.env['next.cam.dashboard'].create({'period_id': self.period.id, 'property_id': self.prop.id})
        html = str(dash.dashboard_html)
        self.assertIn('Property performance', html)
        self.assertIn('Legacy Square Test', html)
        self.assertIn('LS1', html)  # largest balance owing
        data = dash._dashboard_data()
        self.assertAlmostEqual(data['kpis']['expected'], 430)
        self.assertAlmostEqual(data['kpis']['received_month'], 180)
        self.assertAlmostEqual(data['kpis']['owing_end'], 11382.5 + 280)
        self.assertEqual(data['kpis']['units_owing'], 2)
        for action in (dash.action_open_defaulters(), dash.action_open_receipts(), dash.action_open_expenses(),
                       dash.action_open_report(), dash.action_refresh()):
            self.assertEqual(action['type'], 'ir.actions.act_window')
