# -*- coding: utf-8 -*-
from odoo import _, api, fields, models
from odoo.exceptions import UserError, ValidationError
from odoo.tools import float_compare, float_is_zero


class NextCamPayment(models.Model):
    """A CAM fee receipt from a homeowner for one apartment.

    The amount is split into three buckets that drive the CAM Receipts
    Analysis: fee for the month it was received in, arrears from earlier
    months, and anything beyond both - paid in advance. The split is
    suggested from the unit's statement (see _suggest_allocation) and can
    be corrected by hand before the receipt is posted."""
    _name = 'next.cam.payment'
    _description = 'CAM Fee Receipt'
    _inherit = ['mail.thread', 'mail.activity.mixin']
    _order = 'date desc, id desc'

    name = fields.Char(string='Receipt No.', default='/', readonly=True, copy=False)
    date = fields.Date(required=True, default=fields.Date.context_today, tracking=True, index=True)
    room_id = fields.Many2one('next.room', string='Apartment', required=True, index=True, tracking=True,
                              domain=[('property_id.cam_enabled', '=', True)])
    property_id = fields.Many2one(related='room_id.property_id', store=True, index=True)
    room_type_id = fields.Many2one(related='room_id.room_type_id', store=True, string='Apartment Type')
    company_id = fields.Many2one(related='property_id.company_id', store=True)
    currency_id = fields.Many2one(related='property_id.cam_currency_id', store=True, string='Currency')
    partner_id = fields.Many2one('res.partner', string='Homeowner', compute='_compute_partner_id',
                                 store=True, readonly=False, precompute=True, tracking=True)
    period_id = fields.Many2one('next.cam.period', string='Period', compute='_compute_period_id',
                                store=True, index=True)

    amount = fields.Monetary(required=True, tracking=True)
    amount_current = fields.Monetary(string='For the Month', tracking=True,
                                     help='Part of this receipt that pays the fee for the month it was received in.')
    amount_arrears = fields.Monetary(string='Arrears', tracking=True,
                                     help='Part of this receipt that clears fees owed from earlier months.')
    amount_advance = fields.Monetary(string='In Advance', tracking=True,
                                     help='Part of this receipt paid ahead of fees not yet charged.')

    payment_method = fields.Selection([
        ('bank', 'Bank Transfer'),
        ('momo', 'Mobile Money'),
        ('cash', 'Cash'),
        ('cheque', 'Cheque'),
        ('rental', 'Deducted from Rental Income'),
        ('other', 'Other'),
    ], string='Paid By', default='bank', required=True)
    reference = fields.Char(string='Reference', help='Bank/MoMo transaction ID, cheque number...')
    receipt_file = fields.Binary(string='Proof of Payment', attachment=True, copy=False)
    receipt_filename = fields.Char(copy=False)
    notes = fields.Text()

    state = fields.Selection([
        ('draft', 'Draft'),
        ('posted', 'Posted'),
        ('cancelled', 'Cancelled'),
    ], default='draft', required=True, tracking=True, copy=False)

    @api.depends('room_id')
    def _compute_partner_id(self):
        for pay in self:
            if pay.room_id and not pay.partner_id:
                pay.partner_id = pay.room_id.owner_id

    @api.depends('date', 'company_id')
    def _compute_period_id(self):
        Period = self.env['next.cam.period']
        for pay in self:
            pay.period_id = Period._find_for_date(pay.date, pay.company_id or self.env.company)

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get('name', '/') == '/':
                vals['name'] = self.env['ir.sequence'].next_by_code('next.cam.payment') or '/'
        payments = super().create(vals_list)
        for pay in payments:
            if pay.state == 'draft' and not pay._has_split():
                pay._apply_suggested_split()
        return payments

    def _has_split(self):
        self.ensure_one()
        return any((self.amount_current, self.amount_arrears, self.amount_advance))

    # ------------------------------------------------------------------
    # Split suggestion
    # ------------------------------------------------------------------
    def _suggest_allocation(self):
        """Split `amount` over (fee for the month, arrears, advance) from the
        unit's position just before this receipt. Earlier receipts posted in
        the same month are taken into account, so two part-payments don't
        both claim the month's fee."""
        self.ensure_one()
        amount = self.amount or 0.0
        room = self.room_id._origin or self.room_id
        if not room or amount <= 0:
            return {'amount_current': 0.0, 'amount_arrears': 0.0, 'amount_advance': amount if amount > 0 else 0.0}
        own = self._origin  # the saved receipt (itself, or its origin while editing in the form)
        period = self.env['next.cam.period']._find_for_date(self.date, room.property_id.company_id)
        if period:
            opening = room._cam_balance_before(period.date_from, exclude_payment=own)
            month_fee = sum(room.cam_charge_ids.filtered(
                lambda c: c.charge_type == 'monthly' and c.period_id == period).mapped('amount'))
            others = room.cam_payment_ids.filtered(
                lambda p: p.state == 'posted' and p != own and p.date
                and period.date_from <= p.date <= period.date_to)
            waived = sum(room.cam_waiver_ids.filtered(
                lambda w: w.state == 'approved' and w.date and period.date_from <= w.date <= period.date_to
            ).mapped('amount'))
            if opening < 0:  # credit brought forward covers part of this month first
                current_due = max(0.0, month_fee + opening)
                arrears_due = 0.0
            else:
                current_due = month_fee
                arrears_due = max(0.0, opening - waived)
            current_due = max(0.0, current_due - sum(others.mapped('amount_current')))
            arrears_due = max(0.0, arrears_due - sum(others.mapped('amount_arrears')))
        else:
            current_due = 0.0
            arrears_due = max(0.0, room._cam_balance_before(
                fields.Date.add(self.date or fields.Date.context_today(self), days=1), exclude_payment=own))

        order = ['current', 'arrears'] if room.property_id.cam_allocation_order != 'arrears_first' \
            else ['arrears', 'current']
        due = {'current': current_due, 'arrears': arrears_due}
        split = {'current': 0.0, 'arrears': 0.0}
        remaining = amount
        for bucket in order:
            take = min(remaining, due[bucket])
            split[bucket] = take
            remaining -= take
        rounding = self.currency_id or room.property_id.cam_currency_id
        rnd = rounding.round if rounding else (lambda x: round(x, 2))
        return {
            'amount_current': rnd(split['current']),
            'amount_arrears': rnd(split['arrears']),
            'amount_advance': rnd(max(0.0, remaining)),
        }

    def _apply_suggested_split(self):
        for pay in self:
            pay.write(pay._suggest_allocation())

    @api.onchange('amount', 'room_id', 'date')
    def _onchange_suggest_split(self):
        if self.state == 'draft':
            self.update(self._suggest_allocation())

    def action_suggest_split(self):
        self.filtered(lambda p: p.state == 'draft')._apply_suggested_split()
        return True

    # ------------------------------------------------------------------
    # Workflow
    # ------------------------------------------------------------------
    @api.constrains('amount', 'amount_current', 'amount_arrears', 'amount_advance', 'state')
    def _check_split(self):
        for pay in self:
            prec = (pay.currency_id.decimal_places if pay.currency_id else 2)
            if float_compare(pay.amount, 0.0, precision_digits=prec) <= 0:
                raise ValidationError(_('The receipt amount must be greater than zero.'))
            if min(pay.amount_current, pay.amount_arrears, pay.amount_advance) < 0:
                raise ValidationError(_('The month / arrears / advance amounts cannot be negative.'))
            if pay.state == 'posted' and float_compare(
                    pay.amount_current + pay.amount_arrears + pay.amount_advance, pay.amount,
                    precision_digits=prec) != 0:
                raise ValidationError(_(
                    'Receipt %(name)s: For the Month + Arrears + In Advance must add up to the amount '
                    'received (%(amount)s).', name=pay.name, amount=pay.amount))

    def action_post(self):
        for pay in self:
            if pay.state != 'draft':
                continue
            if pay.period_id.state == 'closed':
                raise UserError(_('%s is closed - receipts dated in it cannot be posted.', pay.period_id.name))
            if not pay._has_split():
                pay.write(pay._suggest_allocation())
            prec = pay.currency_id.decimal_places if pay.currency_id else 2
            split_total = pay.amount_current + pay.amount_arrears + pay.amount_advance
            if not float_is_zero(split_total - pay.amount, precision_digits=prec):
                raise UserError(_('Receipt %s: For the Month + Arrears + In Advance does not add up to the '
                                  'amount received. Use "Suggest Split" or correct the amounts.', pay.name))
            pay.state = 'posted'
        return True

    def action_cancel(self):
        for pay in self:
            if pay.period_id.state == 'closed':
                raise UserError(_('%s is closed - its receipts cannot be cancelled.', pay.period_id.name))
        self.write({'state': 'cancelled'})

    def action_draft(self):
        self.filtered(lambda p: p.state == 'cancelled').write({'state': 'draft'})

    def unlink(self):
        if any(p.state == 'posted' for p in self):
            raise UserError(_('Cancel a posted receipt instead of deleting it.'))
        return super().unlink()

    def action_download_receipt(self):
        self.ensure_one()
        return {
            'type': 'ir.actions.act_url',
            'url': '/web/content/next.cam.payment/%s/receipt_file/%s?download=true' % (
                self.id, self.receipt_filename or 'receipt'),
            'target': 'new',
        }
