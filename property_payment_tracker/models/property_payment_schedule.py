# -*- coding: utf-8 -*-
from datetime import date, timedelta

from odoo import _, api, fields, models
from odoo.tools import float_compare, float_is_zero, format_date

PAYMENT_STATUS = [
    ('upcoming', "Upcoming"),
    ('partially_paid', "Partially Paid"),
    ('paid', "Paid"),
    ('default', "Default"),
]


class PropertyPaymentSchedule(models.Model):
    _name = 'property.payment.schedule'
    _description = 'Property Payment Schedule (Installment)'
    _order = 'plan_id, due_date, sequence, id'
    _rec_name = 'period_label'

    plan_id = fields.Many2one('property.payment.plan', required=True, ondelete='cascade', index=True)
    sequence = fields.Integer(default=10)
    due_date = fields.Date(string="Due Date", required=True)
    period_label = fields.Char(string="Period", compute='_compute_period_label', store=True,
                               help="Month and year the customer agreed to pay, e.g. Jun 2025")
    description = fields.Char(string="Description", help="e.g. Deposit, 2nd installment, Final payment")
    amount = fields.Monetary(string="Agreed Amount", required=True)
    currency_id = fields.Many2one(related='plan_id.currency_id', store=True)
    company_id = fields.Many2one(related='plan_id.company_id', store=True, index=True)
    partner_id = fields.Many2one(related='plan_id.partner_id', store=True, index=True, string="Customer")
    property_id = fields.Many2one(related='plan_id.property_id', store=True, index=True)
    project_id = fields.Many2one(related='plan_id.project_id', store=True)
    sales_manager_id = fields.Many2one(related='plan_id.sales_manager_id', store=True)
    plan_state = fields.Selection(related='plan_id.state', store=True, string="Plan State")

    amount_paid = fields.Monetary(string="Paid", compute='_compute_allocation', store=True)
    amount_residual = fields.Monetary(string="Balance", compute='_compute_allocation', store=True)
    date_fully_paid = fields.Date(string="Fully Paid On", compute='_compute_allocation', store=True)
    status = fields.Selection(PAYMENT_STATUS, string="Status", compute='_compute_status',
                              store=True, index=True)
    days_overdue = fields.Integer(compute='_compute_days', string="Days Overdue")
    days_to_due = fields.Integer(compute='_compute_days', string="Days to Due")
    is_due_this_month = fields.Boolean(compute='_compute_days', search='_search_is_due_this_month')
    last_reminder_date = fields.Date(string="Last Reminder", copy=False, readonly=True)
    last_default_notice_date = fields.Date(string="Last Default Notice", copy=False, readonly=True)
    note = fields.Char()

    @api.depends('due_date')
    def _compute_period_label(self):
        for line in self:
            line.period_label = line.due_date.strftime('%b %Y') if line.due_date else False

    @api.depends('amount', 'due_date', 'sequence',
                 'plan_id.amount_paid', 'plan_id.line_ids.amount', 'plan_id.line_ids.due_date',
                 'plan_id.payment_ids.date', 'plan_id.payment_ids.state')
    def _compute_allocation(self):
        """Spread the money received on the plan over the installments,
        oldest due date first (FIFO)."""
        self.amount_paid = 0.0
        self.amount_residual = 0.0
        self.date_fully_paid = False
        for plan in self.plan_id:
            payments = plan._get_valid_payment_amounts()  # [(date, amount)] sorted
            remaining = sum(a for _d, a in payments)
            cumulative = []
            running = 0.0
            for pay_date, pay_amount in payments:
                running += pay_amount
                cumulative.append((pay_date, running))
            rounding = plan.currency_id.rounding or 0.01
            needed = 0.0
            for line in plan.line_ids.sorted(lambda l: (l.due_date or date.max, l.sequence, l._origin.id or 0)):
                alloc = max(min(remaining, line.amount), 0.0)
                remaining -= alloc
                needed += line.amount
                if line not in self:
                    continue
                line.amount_paid = alloc
                line.amount_residual = line.amount - alloc
                if line.amount and float_is_zero(line.amount_residual, precision_rounding=rounding):
                    # first payment date at which the cumulative paid covers this installment
                    line.date_fully_paid = next(
                        (d for d, total in cumulative
                         if float_compare(total, needed, precision_rounding=rounding) >= 0), False)
                else:
                    line.date_fully_paid = False

    @api.depends('amount', 'amount_paid', 'amount_residual', 'due_date',
                 'plan_id.state', 'company_id.ppt_grace_days')
    def _compute_status(self):
        today = fields.Date.context_today(self)
        for line in self:
            line.status = line._get_status_at(today)

    def _get_status_at(self, ref_date):
        self.ensure_one()
        rounding = self.currency_id.rounding or 0.01
        grace = self.company_id.ppt_grace_days or 0
        if self.amount and float_is_zero(self.amount_residual, precision_rounding=rounding):
            return 'paid'
        if self.due_date and self.due_date + timedelta(days=grace) < ref_date:
            return 'default'
        if self.amount_paid > 0:
            return 'partially_paid'
        return 'upcoming'

    def _compute_days(self):
        today = fields.Date.context_today(self)
        for line in self:
            if line.due_date:
                delta = (today - line.due_date).days
                line.days_overdue = delta if (delta > 0 and line.status == 'default') else 0
                line.days_to_due = -delta if delta < 0 else 0
                line.is_due_this_month = (line.due_date.year, line.due_date.month) == (today.year, today.month)
            else:
                line.days_overdue = line.days_to_due = 0
                line.is_due_this_month = False

    def _search_is_due_this_month(self, operator, value):
        today = fields.Date.context_today(self)
        first = today.replace(day=1)
        nxt = (first + timedelta(days=32)).replace(day=1)
        domain = ['&', ('due_date', '>=', first), ('due_date', '<', nxt)]
        positive = (operator in ('=', 'in') and value) or (operator in ('!=', 'not in') and not value)
        return domain if positive else ['|', ('due_date', '<', first), ('due_date', '>=', nxt)]

    @api.depends('period_label', 'plan_id.name', 'partner_id', 'amount_residual')
    def _compute_display_name(self):
        for line in self:
            parts = [line.partner_id.name, line.period_label]
            if line.amount_residual and line.plan_id:
                parts.append(line.plan_id._fmt(line.amount_residual))
            line.display_name = " · ".join(p for p in parts if p)

    @api.model
    def _cron_refresh_status(self):
        """Statuses depend on today's date: refresh them once a day."""
        lines = self.search([('plan_state', '=', 'running'), ('status', '!=', 'paid')])
        self.env.add_to_compute(self._fields['status'], lines)
        lines.flush_recordset(['status'])
        plans = lines.plan_id
        self.env.add_to_compute(plans._fields['payment_status'], plans)
        plans.flush_recordset()
        return True

    def write(self, vals):
        tracked = {'amount', 'due_date'}
        if tracked & set(vals) and not self.env.context.get('ppt_no_track'):
            old = {line.id: (line.due_date, line.amount) for line in self}
            res = super().write(vals)
            for line in self.filtered(lambda l: l.plan_id.state == 'running'):
                o_date, o_amount = old[line.id]
                if (o_date, o_amount) != (line.due_date, line.amount):
                    line.plan_id.message_post(body=_(
                        "Installment rescheduled: %(old_date)s / %(old_amount)s → %(new_date)s / %(new_amount)s",
                        old_date=format_date(self.env, o_date),
                        old_amount=line.plan_id._fmt(o_amount),
                        new_date=format_date(self.env, line.due_date),
                        new_amount=line.plan_id._fmt(line.amount),
                    ))
            return res
        return super().write(vals)

    def action_open_plan(self):
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window',
            'res_model': 'property.payment.plan',
            'res_id': self.plan_id.id,
            'view_mode': 'form',
            'views': [(False, 'form')],
        }

    def action_register_payment(self):
        self.ensure_one()
        return self.plan_id.with_context(
            default_amount=self.amount_residual,
            default_schedule_line_id=self.id,
        ).action_register_payment()
