# -*- coding: utf-8 -*-
from datetime import timedelta

from odoo import _, api, Command, fields, models
from odoo.exceptions import UserError, ValidationError
from odoo.tools import float_compare, float_is_zero, format_amount, format_date

from .property_payment_schedule import PAYMENT_STATUS

VALID_PAYMENT_STATES = ('in_process', 'paid')


class PropertyPaymentPlan(models.Model):
    _name = 'property.payment.plan'
    _description = 'Property Payment Plan'
    _inherit = ['portal.mixin', 'mail.thread', 'mail.activity.mixin']
    _order = 'date_agreement desc, id desc'

    name = fields.Char(string="Plan Reference", default=lambda self: _('New'),
                       readonly=True, copy=False, index=True)
    state = fields.Selection(
        [('draft', "Draft"), ('running', "Running"), ('completed', "Completed"), ('cancel', "Cancelled")],
        default='draft', required=True, tracking=True, copy=False, index=True)
    company_id = fields.Many2one('res.company', required=True, default=lambda self: self.env.company, index=True)
    currency_id = fields.Many2one(
        'res.currency', string="Currency", required=True, tracking=True, index=True,
        compute='_compute_currency_id', store=True, readonly=False, precompute=True,
        help="Currency of the contract: selling price, installments and balances are all in this "
             "currency. Payments received in another currency (e.g. GHS) are converted into it.")
    company_currency_id = fields.Many2one(related='company_id.currency_id', string="Company Currency")
    is_foreign_currency = fields.Boolean(compute='_compute_company_currency_figures')
    company_currency_rate = fields.Float(
        string="Today's Rate", compute='_compute_company_currency_figures', digits=(12, 6),
        help="Units of company currency for one unit of the plan currency, today.")
    company_currency_rate_label = fields.Char(compute='_compute_company_currency_figures')
    contract_amount_company = fields.Monetary(
        string="Contract Value (Company Currency)", compute='_compute_company_currency_figures',
        currency_field='company_currency_id', help="Contract amount converted at today's rate.")
    amount_outstanding_company = fields.Monetary(
        string="Outstanding (Company Currency)", compute='_compute_company_currency_figures',
        currency_field='company_currency_id', help="Outstanding balance converted at today's rate.")

    partner_id = fields.Many2one('res.partner', string="Customer", required=True, tracking=True, index=True,
                                 check_company=True)
    partner_email = fields.Char(related='partner_id.email', string="Email")
    partner_phone = fields.Char(related='partner_id.phone', string="Phone")
    property_id = fields.Many2one(
        'property.property', string="Property", required=True, tracking=True, index=True,
        check_company=True,
        domain="['|', ('active_plan_id', '=', False), ('active_plan_id', '=', id), "
               "'|', ('partner_id', '=', partner_id), ('state', '=', 'available')]",
        help="Properties assigned to this customer, or still available, that have no payment plan yet.")
    project_id = fields.Many2one(related='property_id.project_id', store=True, string="Project / Estate")
    property_type_id = fields.Many2one(related='property_id.type_id', store=True, string="Property Type")
    sales_manager_id = fields.Many2one('res.users', string="Sales Manager", tracking=True,
                                       default=lambda self: self.env.user, index=True)
    date_agreement = fields.Date(string="Agreement Date", required=True, tracking=True,
                                 default=fields.Date.context_today)

    selling_price = fields.Monetary(string="Selling Price", tracking=True,
                                    help="Defaults to the property selling price.")
    discount_amount = fields.Monetary(string="Discount", tracking=True)
    contract_amount = fields.Monetary(string="Contract Amount", compute='_compute_contract_amount',
                                      store=True, tracking=True)

    line_ids = fields.One2many('property.payment.schedule', 'plan_id', string="Payment Schedule", copy=True)
    payment_ids = fields.One2many('account.payment', 'property_plan_id', string="Payments", readonly=True)
    invoice_id = fields.Many2one('account.move', string="Customer Invoice", readonly=True, copy=False)

    amount_scheduled = fields.Monetary(compute='_compute_amounts', store=True, string="Scheduled")
    amount_unscheduled = fields.Monetary(compute='_compute_amounts', store=True, string="Not Yet Scheduled")
    amount_paid = fields.Monetary(compute='_compute_amount_paid', store=True, string="Paid to Date")
    amount_outstanding = fields.Monetary(compute='_compute_amounts', store=True, string="Outstanding")
    amount_due = fields.Monetary(compute='_compute_status', store=True, string="Due Now",
                                 help="Balance of every installment whose due date has passed.")
    amount_default = fields.Monetary(compute='_compute_status', store=True, string="In Default")
    payment_progress = fields.Float(compute='_compute_amounts', store=True, string="Progress (%)")
    payment_status = fields.Selection(PAYMENT_STATUS, compute='_compute_status', store=True,
                                      string="Payment Status", index=True, tracking=True)
    next_due_date = fields.Date(compute='_compute_status', store=True, string="Next Due Date")
    next_due_amount = fields.Monetary(compute='_compute_status', store=True, string="Next Due Amount")
    oldest_default_date = fields.Date(compute='_compute_status', store=True)
    days_in_default = fields.Integer(compute='_compute_days_in_default', string="Days in Default")
    last_payment_date = fields.Date(compute='_compute_amount_paid', store=True, string="Last Payment")
    installment_count = fields.Integer(compute='_compute_amounts', store=True, string="Installments")
    payment_count = fields.Integer(compute='_compute_amount_paid', store=True)

    note = fields.Html(string="Terms & Notes")
    agreement_attachment = fields.Binary(string="Signed Agreement", attachment=True, copy=False)
    agreement_filename = fields.Char()
    color = fields.Integer(compute='_compute_color')

    # ------------------------------------------------------------------
    # Computes
    # ------------------------------------------------------------------
    @api.depends('property_id', 'company_id')
    def _compute_currency_id(self):
        for plan in self:
            if plan.property_id.currency_id:
                plan.currency_id = plan.property_id.currency_id
            elif not plan.currency_id:
                plan.currency_id = (plan.company_id or self.env.company)._ppt_currency()

    @api.depends('currency_id', 'company_id', 'contract_amount', 'amount_outstanding')
    def _compute_company_currency_figures(self):
        today = fields.Date.context_today(self)
        for plan in self:
            company = plan.company_id or self.env.company
            ccy = company.currency_id
            plan.is_foreign_currency = bool(plan.currency_id and plan.currency_id != ccy)
            if plan.is_foreign_currency:
                plan.company_currency_rate = self.env['res.currency']._get_conversion_rate(
                    plan.currency_id, ccy, company, today)
                plan.contract_amount_company = plan.currency_id._convert(
                    plan.contract_amount, ccy, company, today)
                plan.amount_outstanding_company = plan.currency_id._convert(
                    plan.amount_outstanding, ccy, company, today)
                plan.company_currency_rate_label = '1 %s = %s %s' % (
                    plan.currency_id.name, ('%.4f' % plan.company_currency_rate).rstrip('0').rstrip('.'), ccy.name)
            else:
                plan.company_currency_rate = 1.0
                plan.company_currency_rate_label = False
                plan.contract_amount_company = plan.contract_amount
                plan.amount_outstanding_company = plan.amount_outstanding

    @api.depends('selling_price', 'discount_amount')
    def _compute_contract_amount(self):
        for plan in self:
            plan.contract_amount = (plan.selling_price or 0.0) - (plan.discount_amount or 0.0)

    def _get_valid_payment_amounts(self):
        """Return [(date, amount_in_plan_currency)] for every valid payment, oldest first.

        The amount credited to the plan is stored on the payment (``ppt_plan_amount``) using the
        exchange rate confirmed when the money was received, so it never moves afterwards."""
        self.ensure_one()
        result = []
        for pay in self.payment_ids.filtered(lambda p: p.state in VALID_PAYMENT_STATES).sorted(
                lambda p: (p.date, p._origin.id or 0)):
            result.append((pay.date, pay.ppt_plan_amount))
        return result

    @api.depends('payment_ids.state', 'payment_ids.ppt_plan_amount', 'payment_ids.date')
    def _compute_amount_paid(self):
        for plan in self:
            payments = plan._get_valid_payment_amounts()
            plan.amount_paid = sum(a for _d, a in payments)
            plan.last_payment_date = payments[-1][0] if payments else False
            plan.payment_count = len(payments)

    @api.depends('contract_amount', 'amount_paid', 'line_ids.amount')
    def _compute_amounts(self):
        for plan in self:
            plan.amount_scheduled = sum(plan.line_ids.mapped('amount'))
            plan.amount_unscheduled = plan.contract_amount - plan.amount_scheduled
            plan.amount_outstanding = max(plan.contract_amount - plan.amount_paid, 0.0)
            plan.payment_progress = (100.0 * plan.amount_paid / plan.contract_amount) if plan.contract_amount else 0.0
            plan.installment_count = len(plan.line_ids)

    @api.depends('line_ids.status', 'line_ids.amount_residual', 'line_ids.due_date',
                 'amount_outstanding', 'amount_paid', 'contract_amount')
    def _compute_status(self):
        today = fields.Date.context_today(self)
        for plan in self:
            rounding = plan.currency_id.rounding or 0.01
            lines = plan.line_ids
            defaults = lines.filtered(lambda l: l.status == 'default')
            open_lines = lines.filtered(lambda l: l.status != 'paid').sorted(lambda l: (l.due_date, l.sequence))
            plan.amount_default = sum(defaults.mapped('amount_residual'))
            plan.amount_due = sum(l.amount_residual for l in open_lines if l.due_date and l.due_date <= today)
            plan.oldest_default_date = min(defaults.mapped('due_date')) if defaults else False
            upcoming = open_lines.filtered(lambda l: l.due_date and l.due_date >= today)
            nxt = upcoming[:1] or open_lines[:1]
            plan.next_due_date = nxt.due_date if nxt else False
            plan.next_due_amount = nxt.amount_residual if nxt else 0.0
            if plan.contract_amount and float_is_zero(plan.amount_outstanding, precision_rounding=rounding):
                plan.payment_status = 'paid'
            elif defaults:
                plan.payment_status = 'default'
            elif plan.amount_paid > 0:
                plan.payment_status = 'partially_paid'
            else:
                plan.payment_status = 'upcoming'

    def _compute_days_in_default(self):
        today = fields.Date.context_today(self)
        for plan in self:
            plan.days_in_default = (today - plan.oldest_default_date).days if plan.oldest_default_date else 0

    @api.depends('payment_status')
    def _compute_color(self):
        colors = {'paid': 10, 'partially_paid': 2, 'upcoming': 4, 'default': 1}
        for plan in self:
            plan.color = colors.get(plan.payment_status, 0)

    def _compute_access_url(self):
        super()._compute_access_url()
        for plan in self:
            plan.access_url = '/my/property-plans/%s' % plan.id

    # ------------------------------------------------------------------
    # Onchanges / constraints
    # ------------------------------------------------------------------
    @api.onchange('property_id')
    def _onchange_property_id(self):
        if self.property_id:
            self.selling_price = self.property_id.selling_price
            if not self.partner_id and self.property_id.partner_id:
                self.partner_id = self.property_id.partner_id
            if self.property_id.sales_manager_id:
                self.sales_manager_id = self.property_id.sales_manager_id

    @api.onchange('currency_id')
    def _onchange_currency_id(self):
        """Re-price the contract when a plan is agreed in another currency than the property."""
        prop = self.property_id
        if prop and self.currency_id and prop.currency_id and self.state == 'draft':
            self.selling_price = prop.currency_id._convert(
                prop.selling_price, self.currency_id, self.company_id or self.env.company,
                self.date_agreement or fields.Date.context_today(self))

    @api.onchange('partner_id')
    def _onchange_partner_id(self):
        if self.partner_id and not self.property_id:
            assigned = self.env['property.property'].search(
                [('partner_id', '=', self.partner_id.id), ('state', '!=', 'available')])
            free = assigned.filtered(lambda p: not p.plan_ids.filtered(lambda pl: pl.state != 'cancel'))
            if len(free) == 1:
                self.property_id = free

    @api.constrains('property_id', 'state')
    def _check_single_active_plan(self):
        for plan in self.filtered(lambda p: p.state != 'cancel'):
            others = plan.property_id.plan_ids.filtered(
                lambda p: p.id != plan.id and p.state != 'cancel')
            if others:
                raise ValidationError(_(
                    "Property %(prop)s already has an active payment plan (%(plan)s). "
                    "Cancel it first or pick another property.",
                    prop=plan.property_id.display_name, plan=others[0].name))

    @api.constrains('discount_amount', 'selling_price')
    def _check_amounts(self):
        for plan in self:
            if plan.discount_amount < 0 or plan.selling_price < 0:
                raise ValidationError(_("Selling price and discount must be positive."))
            if plan.discount_amount > plan.selling_price:
                raise ValidationError(_("The discount cannot exceed the selling price."))

    @api.constrains('line_ids')
    def _check_lines(self):
        for plan in self:
            if any(l.amount <= 0 for l in plan.line_ids):
                raise ValidationError(_("Every installment must have a positive amount."))

    # ------------------------------------------------------------------
    # CRUD
    # ------------------------------------------------------------------
    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if not vals.get('name') or vals['name'] == _('New'):
                vals['name'] = self.env['ir.sequence'].with_company(
                    vals.get('company_id') or self.env.company.id
                ).next_by_code('property.payment.plan') or _('New')
            if vals.get('property_id') and 'selling_price' not in vals:
                prop = self.env['property.property'].browse(vals['property_id'])
                price = prop.selling_price
                currency = self.env['res.currency'].browse(vals.get('currency_id'))
                if currency and prop.currency_id and currency != prop.currency_id:
                    company = self.env['res.company'].browse(vals.get('company_id')) or self.env.company
                    price = prop.currency_id._convert(
                        price, currency, company,
                        vals.get('date_agreement') or fields.Date.context_today(self))
                vals['selling_price'] = price
        return super().create(vals_list)

    def write(self, vals):
        if vals.get('currency_id'):
            for plan in self:
                if plan.currency_id.id == vals['currency_id']:
                    continue
                if plan.state != 'draft' or plan.payment_ids.filtered(lambda p: p.state != 'canceled'):
                    raise UserError(_(
                        "The currency of %s can no longer be changed: the plan is confirmed or has "
                        "payments. Cancel and reset it to draft first.", plan.name))
        return super().write(vals)

    @api.ondelete(at_uninstall=False)
    def _unlink_except_running(self):
        for plan in self:
            if plan.state not in ('draft', 'cancel'):
                raise UserError(_("Only draft or cancelled payment plans can be deleted. Cancel %s first.", plan.name))
            if plan.payment_ids.filtered(lambda p: p.state != 'canceled'):
                raise UserError(_("Plan %s has payments recorded and cannot be deleted.", plan.name))

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------
    def _fmt(self, amount):
        self.ensure_one()
        return format_amount(self.env, amount or 0.0, self.currency_id)

    def _ppt_convert(self, amount, to_currency, date=None):
        """Convert an amount expressed in this plan's currency (for portfolio totals)."""
        self.ensure_one()
        if not amount or not to_currency or to_currency == self.currency_id:
            return amount or 0.0
        return self.currency_id._convert(amount, to_currency, self.company_id,
                                         date or fields.Date.context_today(self))

    def _ppt_sum(self, field_name, to_currency, date=None):
        """Sum a monetary field over several plans, converted into ``to_currency``."""
        return sum(plan._ppt_convert(plan[field_name], to_currency, date) for plan in self)

    def _get_open_lines(self):
        return self.line_ids.filtered(lambda l: l.status != 'paid').sorted(lambda l: (l.due_date, l.sequence))

    def _get_default_lines(self):
        return self.line_ids.filtered(lambda l: l.status == 'default').sorted('due_date')

    def _get_posted_payments(self):
        return self.payment_ids.filtered(lambda p: p.state in VALID_PAYMENT_STATES).sorted(lambda p: (p.date, p.id))

    def _get_statement_lines(self):
        """Combined chronological ledger for the statement: installments due (debit)
        and payments received (credit) with running balance."""
        self.ensure_one()
        entries = []
        for line in self.line_ids:
            entries.append({
                'date': line.due_date, 'kind': 'due',
                'label': line.description or _("Installment due (%s)", line.period_label),
                'debit': line.amount, 'credit': 0.0, 'status': line.status,
            })
        for pay in self._get_posted_payments():
            entries.append({
                'date': pay.date, 'kind': 'payment',
                'label': _("Payment received - %(ref)s (%(method)s)",
                           ref=pay.ppt_receipt_number or pay.name,
                           method=pay.payment_method_line_id.name or pay.journal_id.name),
                'debit': 0.0, 'credit': pay.ppt_plan_amount,
                'paid_amount': pay.amount, 'paid_currency': pay.currency_id,
                'status': False,
            })
        entries.sort(key=lambda e: (e['date'], 0 if e['kind'] == 'due' else 1))
        balance = 0.0
        for e in entries:
            balance += e['debit'] - e['credit']
            e['balance'] = balance
        return entries

    def _ppt_check_completion(self):
        for plan in self:
            rounding = plan.currency_id.rounding or 0.01
            fully_paid = plan.contract_amount and float_is_zero(plan.amount_outstanding, precision_rounding=rounding)
            if plan.state == 'running' and fully_paid:
                plan.state = 'completed'
                plan.message_post(body=_("🎉 Payment plan fully paid. Congratulations!"))
            elif plan.state == 'completed' and not fully_paid:
                plan.state = 'running'

    # ------------------------------------------------------------------
    # Actions
    # ------------------------------------------------------------------
    def _ppt_check_manager(self):
        if not (self.env.su or self.env.user.has_group('property_payment_tracker.group_property_manager')):
            raise UserError(_("Only Property Payments managers can confirm, cancel or invoice payment plans."))

    def action_confirm(self):
        self._ppt_check_manager()
        for plan in self:
            if plan.state != 'draft':
                continue
            if not plan.line_ids:
                raise UserError(_("Add at least one installment to the payment schedule of %s "
                                  "(tip: use 'Generate Installments').", plan.name))
            rounding = plan.currency_id.rounding or 0.01
            if float_compare(plan.amount_scheduled, plan.contract_amount, precision_rounding=rounding) != 0:
                raise UserError(_(
                    "The payment schedule (%(scheduled)s) must add up to the contract amount (%(contract)s). "
                    "Difference: %(diff)s.",
                    scheduled=plan._fmt(plan.amount_scheduled), contract=plan._fmt(plan.contract_amount),
                    diff=plan._fmt(plan.amount_unscheduled)))
            plan.property_id.write({
                'partner_id': plan.partner_id.id,
                'state': 'sold',
                'sales_manager_id': plan.property_id.sales_manager_id.id or plan.sales_manager_id.id,
            })
            plan.state = 'running'
            if plan.company_id.ppt_accounting_mode == 'invoice' and not plan.invoice_id:
                plan._create_invoice()
            plan.message_post(body=_("Payment plan confirmed: %(n)s installments totalling %(t)s.",
                                     n=len(plan.line_ids), t=plan._fmt(plan.contract_amount)))
        return True

    def _prepare_invoice_vals(self):
        self.ensure_one()
        product = self.company_id.ppt_sale_product_id or self.env.ref(
            'property_payment_tracker.product_property_sale', raise_if_not_found=False)
        line_vals = {
            'name': _("Sale of property %(prop)s - Payment plan %(plan)s",
                      prop=self.property_id.display_name, plan=self.name),
            'quantity': 1,
            'price_unit': self.selling_price,
        }
        if product:
            line_vals['product_id'] = product.id
            line_vals['name'] = '%s\n%s' % (product.display_name, line_vals['name'])
        if self.discount_amount and self.selling_price:
            line_vals['discount'] = 100.0 * self.discount_amount / self.selling_price
        vals = {
            'move_type': 'out_invoice',
            'partner_id': self.partner_id.id,
            'invoice_date': self.date_agreement,
            'invoice_origin': self.name,
            'ref': self.name,
            'company_id': self.company_id.id,
            'currency_id': self.currency_id.id,
            'invoice_user_id': self.sales_manager_id.id,
            'property_plan_id': self.id,
            'invoice_line_ids': [Command.create(line_vals)],
        }
        last_line = self.line_ids.sorted('due_date')[-1:]
        if last_line:
            vals['invoice_date_due'] = last_line.due_date
        return vals

    def _create_invoice(self):
        self.ensure_one()
        invoice = self.env['account.move'].sudo().with_company(self.company_id).create(self._prepare_invoice_vals())
        if self.company_id.ppt_sale_product_id:
            # The invoice line keeps the product's taxes; make sure the total still matches the contract.
            if float_compare(invoice.amount_total, self.contract_amount,
                             precision_rounding=self.currency_id.rounding) != 0:
                invoice.invoice_line_ids.tax_ids = [Command.clear()]
        else:
            invoice.invoice_line_ids.tax_ids = [Command.clear()]
        invoice.action_post()
        self.invoice_id = invoice
        # reconcile any payment that was recorded before the invoice existed
        for pay in self._get_posted_payments():
            pay._ppt_reconcile_with_invoice()
        return invoice

    def action_create_invoice(self):
        self._ppt_check_manager()
        for plan in self.filtered(lambda p: p.state in ('running', 'completed') and not p.invoice_id):
            plan._create_invoice()

    def action_cancel(self):
        self._ppt_check_manager()
        for plan in self:
            if plan._get_posted_payments():
                raise UserError(_("Plan %s has payments recorded. Cancel or reverse the payments in "
                                  "Accounting before cancelling the plan.", plan.name))
            if plan.invoice_id and plan.invoice_id.state == 'posted':
                plan.invoice_id.sudo().button_draft()
                plan.invoice_id.sudo().button_cancel()
            if plan.property_id.state == 'sold' and plan.state in ('running', 'completed'):
                plan.property_id.write({'state': 'reserved'})
            plan.state = 'cancel'
        return True

    def action_draft(self):
        self.filtered(lambda p: p.state == 'cancel').write({'state': 'draft', 'invoice_id': False})
        return True

    def action_register_payment(self):
        self.ensure_one()
        if self.state not in ('running', 'completed'):
            raise UserError(_("Confirm the payment plan before recording payments."))
        ctx = dict(self.env.context, default_plan_id=self.id, active_model=self._name, active_id=self.id)
        return {
            'name': _("Record Payment"),
            'type': 'ir.actions.act_window',
            'res_model': 'property.payment.register',
            'view_mode': 'form',
            'views': [(False, 'form')],
            'target': 'new',
            'context': ctx,
        }

    def action_open_generate_schedule(self):
        self.ensure_one()
        return {
            'name': _("Generate Installments"),
            'type': 'ir.actions.act_window',
            'res_model': 'property.schedule.generate',
            'view_mode': 'form',
            'views': [(False, 'form')],
            'target': 'new',
            'context': {'default_plan_id': self.id},
        }

    def action_view_payments(self):
        self.ensure_one()
        action = self.env['ir.actions.act_window']._for_xml_id('property_payment_tracker.action_property_payments')
        action['domain'] = [('property_plan_id', '=', self.id)]
        action['context'] = {'create': False}
        return action

    def action_view_invoice(self):
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window',
            'res_model': 'account.move',
            'res_id': self.invoice_id.id,
            'view_mode': 'form',
            'views': [(False, 'form')],
        }

    def action_view_property(self):
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window',
            'res_model': 'property.property',
            'res_id': self.property_id.id,
            'view_mode': 'form',
            'views': [(False, 'form')],
        }

    def _action_send_mail(self, template_xmlid, name):
        template = self.env.ref(template_xmlid, raise_if_not_found=False)
        for plan in self:
            plan._portal_ensure_token()
        ctx = {
            'default_model': self._name,
            'default_res_ids': self.ids,
            'default_template_id': template.id if template else False,
            'default_composition_mode': 'comment' if len(self) == 1 else 'mass_mail',
            'default_email_layout_xmlid': 'mail.mail_notification_layout_with_responsible_signature',
            'force_email': True,
        }
        return {
            'name': name,
            'type': 'ir.actions.act_window',
            'res_model': 'mail.compose.message',
            'view_mode': 'form',
            'views': [(False, 'form')],
            'target': 'new',
            'context': ctx,
        }

    def action_send_statement(self):
        return self._action_send_mail('property_payment_tracker.mail_template_ppt_statement', _("Send Statement"))

    def action_send_reminder(self):
        template = 'property_payment_tracker.mail_template_ppt_default_notice' \
            if len(self) == 1 and self.payment_status == 'default' \
            else 'property_payment_tracker.mail_template_ppt_reminder'
        return self._action_send_mail(template, _("Send Payment Reminder"))

    def action_send_plan(self):
        return self._action_send_mail('property_payment_tracker.mail_template_ppt_plan', _("Send Payment Plan"))

    def action_print_statement(self):
        return self.env.ref('property_payment_tracker.action_report_ppt_statement').report_action(self)

    # ------------------------------------------------------------------
    # Mail
    # ------------------------------------------------------------------
    def _get_report_base_filename(self):
        self.ensure_one()
        return 'Statement - %s' % self.name

    def _mail_get_partner_fields(self, introspect_fields=False):
        return ['partner_id']

    # ------------------------------------------------------------------
    # Crons
    # ------------------------------------------------------------------
    @api.model
    def _cron_send_reminders(self):
        today = fields.Date.context_today(self)
        Line = self.env['property.payment.schedule']
        tmpl_reminder = self.env.ref('property_payment_tracker.mail_template_ppt_reminder', raise_if_not_found=False)
        tmpl_default = self.env.ref('property_payment_tracker.mail_template_ppt_default_notice', raise_if_not_found=False)
        for company in self.env['res.company'].search([('ppt_auto_reminder', '=', True)]):
            # upcoming reminders
            targets = [today + timedelta(days=company.ppt_reminder_days_before or 0)]
            if company.ppt_remind_on_due_date:
                targets.append(today)
            lines = Line.search([
                ('company_id', '=', company.id), ('plan_state', '=', 'running'),
                ('status', 'in', ('upcoming', 'partially_paid')),
                ('due_date', 'in', targets),
                '|', ('last_reminder_date', '=', False), ('last_reminder_date', '!=', today),
            ])
            for plan in lines.plan_id:
                if plan.partner_id.email and tmpl_reminder:
                    plan._portal_ensure_token()
                    plan.with_context(ppt_reminder_line_ids=lines.filtered(lambda l: l.plan_id == plan).ids
                                      ).message_post_with_source(
                        tmpl_reminder, subtype_xmlid='mail.mt_comment')
            lines.with_context(ppt_no_track=True).write({'last_reminder_date': today})

            # default notices
            interval = max(company.ppt_overdue_interval or 7, 1)
            defaults = Line.search([
                ('company_id', '=', company.id), ('plan_state', '=', 'running'), ('status', '=', 'default'),
                '|', ('last_default_notice_date', '=', False),
                ('last_default_notice_date', '<=', today - timedelta(days=interval)),
            ])
            for plan in defaults.plan_id:
                if plan.partner_id.email and tmpl_default:
                    plan._portal_ensure_token()
                    plan.message_post_with_source(tmpl_default, subtype_xmlid='mail.mt_comment')
                plan._ppt_schedule_default_activity()
            defaults.with_context(ppt_no_track=True).write({'last_default_notice_date': today})
        return True

    def _ppt_schedule_default_activity(self):
        activity_type = self.env.ref('mail.mail_activity_data_call', raise_if_not_found=False)
        for plan in self:
            if not plan.sales_manager_id or not activity_type:
                continue
            existing = plan.activity_ids.filtered(lambda a: a.activity_type_id == activity_type)
            if existing:
                continue
            plan.activity_schedule(
                activity_type_id=activity_type.id,
                user_id=plan.sales_manager_id.id,
                summary=_("Follow up default: %s", plan._fmt(plan.amount_default)),
                note=_("%(customer)s is in default on %(plan)s for %(amount)s.",
                       customer=plan.partner_id.name, plan=plan.name, amount=plan._fmt(plan.amount_default)),
            )

    # ------------------------------------------------------------------
    # Dashboard
    # ------------------------------------------------------------------
    @api.model
    def get_dashboard_data(self):
        company = self.env.company
        currency = company._ppt_currency()
        today = fields.Date.context_today(self)
        Plan = self.with_company(company)
        plans = Plan.search([('state', 'in', ('running', 'completed')), ('company_id', '=', company.id)])
        Line = self.env['property.payment.schedule']
        Payment = self.env['account.payment']

        def line_amount(line, field='amount'):
            return line.plan_id._ppt_convert(line[field], currency)

        def pay_amount(pay):
            return pay.property_plan_id._ppt_convert(pay.ppt_plan_amount, currency, pay.date)

        contract = plans._ppt_sum('contract_amount', currency)
        paid = plans._ppt_sum('amount_paid', currency)
        outstanding = plans._ppt_sum('amount_outstanding', currency)
        default = plans._ppt_sum('amount_default', currency)
        due = plans._ppt_sum('amount_due', currency)
        status_counts = {k: 0 for k, _l in PAYMENT_STATUS}
        for p in plans:
            status_counts[p.payment_status] += 1

        # 12 month window: 6 past, current, 5 future
        first = today.replace(day=1)
        months = []
        for offset in range(-6, 6):
            m = first.month - 1 + offset
            y = first.year + m // 12
            m = m % 12 + 1
            start = first.replace(year=y, month=m, day=1)
            end = (start + timedelta(days=32)).replace(day=1)
            months.append((start, end))
        lines = Line.search([('plan_id', 'in', plans.ids),
                             ('due_date', '>=', months[0][0]), ('due_date', '<', months[-1][1])])
        payments = Payment.search([('property_plan_id', 'in', plans.ids),
                                   ('state', 'in', VALID_PAYMENT_STATES),
                                   ('date', '>=', months[0][0]), ('date', '<', months[-1][1])])
        chart = []
        for start, end in months:
            sched = sum(line_amount(l) for l in lines if start <= l.due_date < end)
            coll = sum(pay_amount(p) for p in payments if start <= p.date < end)
            chart.append({
                'label': start.strftime('%b %y'), 'scheduled': sched, 'collected': coll,
                'is_current': start == first, 'is_future': start > first,
            })

        month_end = months[6][1]
        this_month_lines = Line.search([('plan_id', 'in', plans.ids), ('due_date', '>=', first),
                                        ('due_date', '<', month_end)])
        expected_this_month = sum(line_amount(l) for l in this_month_lines)
        collected_this_month = chart[6]['collected']

        defaulters = plans.filtered(lambda p: p.payment_status == 'default').sorted(
            lambda p: p._ppt_convert(p.amount_default, currency), reverse=True)[:8]
        upcoming = Line.search([('plan_id', 'in', plans.ids), ('status', 'in', ('upcoming', 'partially_paid')),
                                ('due_date', '>=', today), ('due_date', '<=', today + timedelta(days=30))],
                               order='due_date asc', limit=8)
        recent = Payment.search([('property_plan_id', 'in', plans.ids), ('state', 'in', VALID_PAYMENT_STATES)],
                                order='date desc, id desc', limit=6)
        return {
            'currency_id': currency.id,
            'currency_name': currency.name,
            'multi_currency': len(plans.currency_id) > 1 or bool(plans.currency_id - currency),
            'company': company.name,
            'kpis': {
                'contract': contract, 'paid': paid, 'outstanding': outstanding,
                'default': default, 'due': due,
                'collection_rate': (100.0 * paid / contract) if contract else 0.0,
                'plans': len(plans),
                'expected_this_month': expected_this_month,
                'collected_this_month': collected_this_month,
                'properties_available': self.env['property.property'].search_count(
                    [('state', '=', 'available'), ('company_id', '=', company.id)]),
            },
            'status_counts': status_counts,
            'chart': chart,
            'defaulters': [{
                'id': p.id, 'name': p.name, 'partner': p.partner_id.name,
                'property': p.property_id.display_name,
                'amount': p._ppt_convert(p.amount_default, currency),
                'days': p.days_in_default,
            } for p in defaulters],
            'upcoming': [{
                'id': l.plan_id.id, 'partner': l.partner_id.name, 'property': l.property_id.display_name,
                'date': format_date(self.env, l.due_date), 'amount': line_amount(l, 'amount_residual'),
                'days': l.days_to_due,
            } for l in upcoming],
            'recent': [{
                'id': p.id, 'partner': p.partner_id.name, 'date': format_date(self.env, p.date),
                'amount': pay_amount(p),
                'ref': p.ppt_receipt_number or p.name, 'method': p.payment_method_line_id.name or p.journal_id.name,
            } for p in recent],
        }

    # ------------------------------------------------------------------
    # Demo data
    # ------------------------------------------------------------------
    @api.model
    def _ppt_demo_setup(self):
        """Create realistic demo plans and payments relative to today, so every status shows."""
        from dateutil.relativedelta import relativedelta
        today = fields.Date.context_today(self)
        m0 = today.replace(day=1)

        def d(months, day=5):
            return (m0 + relativedelta(months=months)).replace(day=day)

        ref = self.env.ref
        company = self.env.company
        journal = self.env['account.journal'].search(
            [('type', '=', 'bank'), ('company_id', '=', company.id)], limit=1)
        cash = self.env['account.journal'].search(
            [('type', '=', 'cash'), ('company_id', '=', company.id)], limit=1) or journal
        company.write({
            'ppt_default_journal_id': journal.id,
            'ppt_director_ids': [Command.link((self.env.ref('base.partner_admin', raise_if_not_found=False)
                                               or self.env.user.partner_id).id)],
            'ppt_grace_days': 5,
        })
        manager = self.env.ref('base.user_admin', raise_if_not_found=False) or self.env.user

        scenarios = [
            # partner, property, agreement offset, [(month offset, amount, label)], [(month offset, day, amount, journal)]
            ('demo_partner_ama', 'demo_prop_pg1', -16,
             [(-16, 300000, "Deposit"), (-14, 150000, "2nd installment"), (-10, 150000, "3rd installment"),
              (-6, 150000, "4th installment"), (-1, 100000, "5th installment"), (2, 100000, "Final payment")],
             [(-16, 3, 300000, journal), (-14, 4, 150000, journal), (-10, 2, 150000, journal),
              (-6, 5, 150000, cash), (-1, 4, 100000, journal)]),
            ('demo_partner_kwame', 'demo_prop_hv2b', -9,
             [(-9, 90000, "Deposit")] + [(i, 40000, False) for i in range(-8, 1)],
             [(-9, 5, 90000, journal), (-8, 6, 40000, journal), (-7, 5, 40000, journal), (-6, 8, 40000, cash),
              (-5, 5, 40000, journal), (-4, 3, 40000, journal), (-3, 9, 40000, journal)]),
            ('demo_partner_efua', 'demo_prop_pg_plot', -12,
             [(-12, 60000, "Deposit"), (-8, 60000, "2nd installment"), (-4, 60000, "Final payment")],
             [(-12, 2, 60000, cash), (-8, 3, 60000, journal), (-4, 5, 60000, journal)]),
            ('demo_partner_kofi', 'demo_prop_pg3', 0,
             [(0, 186000, "Deposit"), (2, 108500, False), (4, 108500, False), (6, 108500, False), (8, 108500, "Final payment")],
             []),
            ('demo_partner_abena', 'demo_prop_hv4a', -7,
             [(-7, 120000, "Deposit"), (-5, 100000, "2nd installment"), (-2, 100000, "3rd installment"),
              (1, 100000, "4th installment"), (4, 100000, "Final payment")],
             [(-7, 6, 120000, journal), (-5, 10, 100000, journal), (-2, 12, 35000, cash)]),
            ('demo_partner_yaw', 'demo_prop_pg2', -5,
             [(-5, 250000, "Deposit"), (-3, 150000, "Aug agreement"), (1, 200000, "Agreed after harvest"),
              (3, 200000, False), (6, 150000, "Final payment")],
             [(-5, 2, 250000, journal), (-3, 4, 150000, journal)]),
        ]
        for partner_x, prop_x, agree_offset, schedule, payments in scenarios:
            prop = ref('property_payment_tracker.%s' % prop_x)
            if prop.plan_ids:
                continue
            plan = self.create({
                'partner_id': ref('property_payment_tracker.%s' % partner_x).id,
                'property_id': prop.id,
                'date_agreement': d(agree_offset, 1),
                'sales_manager_id': manager.id,
                'line_ids': [Command.create({
                    'due_date': d(off, 10 if i else 5), 'amount': amt,
                    'description': label or _("Installment %s", i + 1), 'sequence': i,
                }) for i, (off, amt, label) in enumerate(schedule)],
            })
            plan.action_confirm()
            if not journal:
                continue
            for off, day, amount, jrnl in payments:
                wiz = self.env['property.payment.register'].with_context(default_plan_id=plan.id).create({
                    'plan_id': plan.id,
                    'amount': amount,
                    'payment_date': d(off, day),
                    'journal_id': jrnl.id,
                    'payment_method_line_id': jrnl.inbound_payment_method_line_ids[:1].id,
                    'payment_reference': 'DEMO-%s' % (off + 100),
                    'send_receipt': False,
                })
                payment = wiz._create_payment()
                payment.ppt_received_by_id = manager
        self.env['property.payment.schedule']._cron_refresh_status()
        return True
