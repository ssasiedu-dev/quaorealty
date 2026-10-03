# -*- coding: utf-8 -*-
from datetime import date

from dateutil.relativedelta import relativedelta
from freezegun import freeze_time

from odoo import Command
from odoo.exceptions import UserError
from odoo.tests import tagged
from odoo.addons.account.tests.common import AccountTestInvoicingCommon


@tagged('post_install', '-at_install')
class TestPropertyPaymentTracker(AccountTestInvoicingCommon):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.env.user.group_ids |= cls.env.ref('property_payment_tracker.group_property_manager')
        cls.company = cls.company_data['company']
        cls.company.ppt_grace_days = 0
        cls.company.ppt_accounting_mode = 'invoice'
        cls.bank = cls.company_data['default_journal_bank']
        cls.customer = cls.env['res.partner'].create({'name': 'Ama Test', 'email': 'ama@test.example'})
        cls.prop = cls.env['property.property'].create({
            'name': 'House 12', 'selling_price': 100000.0, 'company_id': cls.company.id,
            'partner_id': cls.customer.id, 'state': 'reserved',
        })

    def _plan(self, lines, **kw):
        vals = {
            'partner_id': self.customer.id,
            'property_id': self.prop.id,
            'company_id': self.company.id,
            'date_agreement': date(2025, 5, 1),
            'line_ids': [Command.create({'due_date': d, 'amount': a}) for d, a in lines],
        }
        vals.update(kw)
        return self.env['property.payment.plan'].create(vals)

    def _pay(self, plan, amount, pay_date):
        wiz = self.env['property.payment.register'].with_context(default_plan_id=plan.id).create({
            'plan_id': plan.id, 'amount': amount, 'payment_date': pay_date,
            'journal_id': self.bank.id,
            'payment_method_line_id': self.bank.inbound_payment_method_line_ids[:1].id,
            'send_receipt': False,
        })
        return wiz._create_payment()

    def _refresh(self):
        self.env['property.payment.schedule']._cron_refresh_status()

    # ------------------------------------------------------------------
    def test_01_irregular_schedule_and_confirmation(self):
        """Non-systematic periods (Jun, then Aug...) and price default from property."""
        plan = self._plan([(date(2025, 6, 15), 40000), (date(2025, 8, 20), 35000), (date(2026, 1, 5), 25000)])
        self.assertEqual(plan.selling_price, 100000.0)
        self.assertEqual(plan.line_ids.mapped('period_label'), ['Jun 2025', 'Aug 2025', 'Jan 2026'])
        plan.action_confirm()
        self.assertEqual(plan.state, 'running')
        self.assertEqual(self.prop.state, 'sold')
        self.assertTrue(plan.invoice_id)
        self.assertEqual(plan.invoice_id.amount_total, 100000.0)
        self.assertEqual(plan.invoice_id.state, 'posted')

    def test_02_schedule_must_match_contract(self):
        plan = self._plan([(date(2025, 6, 15), 40000)])
        with self.assertRaises(UserError):
            plan.action_confirm()

    @freeze_time('2025-09-01')
    def test_03_statuses_payment_and_accounting(self):
        plan = self._plan([(date(2025, 6, 15), 40000), (date(2025, 8, 20), 35000), (date(2025, 10, 5), 25000)])
        plan.action_confirm()
        self._refresh()
        self.assertEqual(plan.line_ids.mapped('status'), ['default', 'default', 'upcoming'])
        self.assertEqual(plan.payment_status, 'default')
        self.assertEqual(plan.amount_default, 75000.0)

        payment = self._pay(plan, 50000, date(2025, 8, 30))
        self._refresh()
        self.assertTrue(payment.ppt_receipt_number)
        self.assertIn(payment.state, ('in_process', 'paid'))
        # FIFO allocation: Jun fully paid, Aug partially
        jun, aug, octo = plan.line_ids.sorted('due_date')
        self.assertEqual((jun.amount_paid, jun.status), (40000.0, 'paid'))
        self.assertEqual((aug.amount_paid, aug.amount_residual, aug.status), (10000.0, 25000.0, 'default'))
        self.assertEqual(octo.status, 'upcoming')
        self.assertEqual(plan.amount_paid, 50000.0)
        self.assertEqual(plan.amount_outstanding, 50000.0)
        self.assertEqual(plan.amount_default, 25000.0)

        # accounting: bank/outstanding debited, receivable credited and matched with the invoice
        receivable = payment.move_id.line_ids.filtered(lambda l: l.account_id.account_type == 'asset_receivable')
        liquidity = payment.move_id.line_ids - receivable
        self.assertEqual(receivable.credit, 50000.0)
        self.assertEqual(liquidity.debit, 50000.0)
        self.assertEqual(liquidity.account_id, self.bank.inbound_payment_method_line_ids[:1].payment_account_id
                         or liquidity.account_id)
        self.assertEqual(plan.invoice_id.amount_residual, 50000.0)
        self.assertEqual(plan.invoice_id.payment_state, 'partial')

        # customer card figures
        self.customer.invalidate_recordset()
        self.assertEqual(self.customer.ppt_selling_price, 100000.0)
        self.assertEqual(self.customer.ppt_paid_to_date, 50000.0)
        self.assertEqual(self.customer.ppt_outstanding, 50000.0)
        self.assertEqual(self.customer.ppt_default_amount, 25000.0)

    @freeze_time('2025-07-01')
    def test_04_partially_paid_upcoming_and_completion(self):
        plan = self._plan([(date(2025, 7, 20), 60000), (date(2025, 9, 20), 40000)])
        plan.action_confirm()
        self._refresh()
        self.assertEqual(plan.payment_status, 'upcoming')
        self._pay(plan, 30000, date(2025, 7, 1))
        self._refresh()
        self.assertEqual(plan.line_ids.sorted('due_date')[0].status, 'partially_paid')
        self.assertEqual(plan.payment_status, 'partially_paid')
        with self.assertRaises(UserError):
            self._pay(plan, 80000, date(2025, 7, 1))  # more than outstanding
        self._pay(plan, 70000, date(2025, 7, 1))
        self._refresh()
        self.assertEqual(plan.payment_status, 'paid')
        self.assertEqual(plan.state, 'completed')
        self.assertEqual(plan.invoice_id.payment_state in ('paid', 'in_payment'), True)

    @freeze_time('2025-07-01')
    def test_05_grace_period(self):
        self.company.ppt_grace_days = 10
        plan = self._plan([(date(2025, 6, 25), 100000)])
        plan.action_confirm()
        self._refresh()
        self.assertEqual(plan.line_ids.status, 'upcoming')  # 6 days late, within grace

    @freeze_time('2025-09-25')
    def test_06_director_report(self):
        self.company.ppt_director_ids = [Command.link(self.env.user.partner_id.id)]
        plan = self._plan([(date(2025, 8, 10), 50000), (date(2025, 10, 10), 50000)])
        plan.action_confirm()
        self._refresh()
        report = self.env['property.monthly.report'].create({'period': date(2025, 9, 25), 'company_id': self.company.id})
        defaulters = report._get_defaulters()
        expected = report._get_expected_next_month()
        self.assertEqual(len(defaulters), 1)
        self.assertEqual(defaulters[0]['amount'], 50000.0)
        self.assertEqual([r['amount'] for r in expected], [50000.0])
        report.action_send()
        self.assertEqual(report.state, 'sent')
        self.assertTrue(report.report_attachment_id)

    @freeze_time('2025-06-03')
    def test_07_reminders_cron(self):
        self.company.ppt_reminder_days_before = 7
        plan = self._plan([(date(2025, 6, 10), 50000), (date(2025, 9, 10), 50000)])
        plan.action_confirm()
        self._refresh()
        count = len(plan.message_ids)
        self.env['property.payment.plan']._cron_send_reminders()
        line = plan.line_ids.sorted('due_date')[0]
        self.assertEqual(line.last_reminder_date, date(2025, 6, 3))
        self.assertGreater(len(plan.message_ids), count)

    def test_08_generate_schedule_wizard(self):
        plan = self._plan([])
        wiz = self.env['property.schedule.generate'].create({
            'plan_id': plan.id, 'deposit_amount': 20000, 'deposit_date': date(2025, 5, 1),
            'first_date': date(2025, 6, 1), 'installments': 3, 'frequency': '2', 'round_to': '100',
        })
        wiz.action_generate()
        self.assertEqual(len(plan.line_ids), 4)
        self.assertAlmostEqual(sum(plan.line_ids.mapped('amount')), 100000.0)
        self.assertEqual(plan.line_ids.sorted('due_date').mapped('due_date')[-1], date(2025, 10, 1))
        plan.action_confirm()
        self.assertEqual(plan.state, 'running')

    @freeze_time('2025-09-01')
    def test_09_reports_render(self):
        plan = self._plan([(date(2025, 6, 15), 40000), (date(2025, 12, 15), 60000)])
        plan.action_confirm()
        payment = self._pay(plan, 40000, date(2025, 6, 14))
        Report = self.env['ir.actions.report']
        for ref, ids in [
            ('property_payment_tracker.action_report_ppt_receipt', payment.ids),
            ('property_payment_tracker.action_report_ppt_statement', plan.ids),
            ('property_payment_tracker.action_report_ppt_plan', plan.ids),
            ('property_payment_tracker.action_report_ppt_partner_statement', self.customer.ids),
        ]:
            html = Report._render_qweb_html(ref, ids)[0]
            self.assertTrue(html)
        self.assertIn(b'OFFICIAL RECEIPT', Report._render_qweb_html(
            'property_payment_tracker.action_report_ppt_receipt', payment.ids)[0])
        self.assertTrue(payment._ppt_receipt_values()['amount_words'])

    def test_10_single_active_plan_per_property(self):
        self._plan([(date(2025, 6, 15), 100000)])
        with self.assertRaises(Exception):
            self._plan([(date(2025, 6, 15), 100000)])

    @freeze_time('2025-09-01')
    def test_11_dashboard_data(self):
        plan = self._plan([(date(2025, 6, 15), 40000), (date(2025, 12, 15), 60000)])
        plan.action_confirm()
        self._pay(plan, 40000, date(2025, 6, 14))
        data = self.env['property.payment.plan'].with_company(self.company).get_dashboard_data()
        self.assertEqual(data['kpis']['paid'], 40000.0)
        self.assertEqual(len(data['chart']), 12)

    def test_12_advance_mode_no_invoice(self):
        self.company.ppt_accounting_mode = 'advance'
        plan = self._plan([(date(2025, 6, 15), 100000)])
        plan.action_confirm()
        self.assertFalse(plan.invoice_id)
        payment = self._pay(plan, 10000, date(2025, 6, 10))
        self.assertTrue(payment.move_id)
        self.assertEqual(plan.amount_paid, 10000.0)

    def test_13_user_cannot_confirm(self):
        user = self.env['res.users'].create({
            'name': 'Sales Rep', 'login': 'ppt_sales_rep', 'company_id': self.company.id,
            'company_ids': [Command.set(self.company.ids)],
            'group_ids': [Command.set([self.env.ref('property_payment_tracker.group_property_user').id])],
        })
        plan = self._plan([(date(2025, 6, 15), 100000)])
        with self.assertRaises(UserError):
            plan.with_user(user).action_confirm()
        # but the sales rep can read figures and prepare a statement email
        self.assertEqual(plan.with_user(user).contract_amount, 100000.0)
        self.assertEqual(plan.with_user(user).action_send_statement()['res_model'], 'mail.compose.message')
