# -*- coding: utf-8 -*-
from odoo import _, api, fields, models
from odoo.exceptions import UserError, ValidationError

STATEMENT_DEPENDS = (
    'amount', 'date', 'charge_type', 'period_id.date_from', 'period_id.date_to',
    'room_id.cam_charge_ids.amount', 'room_id.cam_charge_ids.date', 'room_id.cam_charge_ids.charge_type',
    'room_id.cam_payment_ids.amount', 'room_id.cam_payment_ids.state', 'room_id.cam_payment_ids.date',
    'room_id.cam_payment_ids.amount_current', 'room_id.cam_payment_ids.amount_arrears',
    'room_id.cam_payment_ids.amount_advance',
    'room_id.cam_waiver_ids.amount', 'room_id.cam_waiver_ids.state', 'room_id.cam_waiver_ids.date',
)


class NextCamCharge(models.Model):
    """What a homeowner is charged on an apartment:

    * monthly    - the month's CAM fee, raised by the CAM period. This line
                   also carries the unit's statement for that month (owing
                   at the start, paid, waived, owing at the end, comments) -
                   the rows of the defaulters report.
    * opening    - arrears (or, negative, credit) brought forward from
                   before the system was used.
    * adjustment - any other correction to what the homeowner owes."""
    _name = 'next.cam.charge'
    _description = 'CAM Fee Charge / Monthly Statement'
    _inherit = ['mail.thread']
    _order = 'date desc, property_id, room_id'

    period_id = fields.Many2one('next.cam.period', string='Period', index=True, ondelete='restrict')
    charge_type = fields.Selection([
        ('monthly', 'Monthly CAM Fee'),
        ('opening', 'Opening Balance'),
        ('adjustment', 'Adjustment'),
    ], required=True, default='adjustment', string='Type')
    date = fields.Date(required=True, default=fields.Date.context_today, index=True)
    room_id = fields.Many2one('next.room', string='Apartment', required=True, index=True,
                              domain=[('property_id.cam_enabled', '=', True)])
    property_id = fields.Many2one(related='room_id.property_id', store=True, index=True)
    room_type_id = fields.Many2one(related='room_id.room_type_id', store=True, string='Apartment Type')
    company_id = fields.Many2one(related='property_id.company_id', store=True)
    currency_id = fields.Many2one(related='property_id.cam_currency_id', store=True, string='Currency')
    partner_id = fields.Many2one('res.partner', string='Homeowner', compute='_compute_partner_id',
                                 store=True, readonly=False, precompute=True, index=True)
    amount = fields.Monetary(required=True, tracking=True,
                             help='Positive = homeowner owes more; negative = credit.')
    description = fields.Char()
    comment = fields.Text(string='Comments', tracking=True,
                          help='Follow-up notes shown in the Comments column of the defaulters report.')

    # --- Monthly statement (monthly lines only) ---
    opening_balance = fields.Monetary(compute='_compute_statement', store=True,
                                      string='Owing at Start of Month')
    amount_adjusted = fields.Monetary(compute='_compute_statement', store=True,
                                      string='Adjustments in Month')
    amount_paid = fields.Monetary(compute='_compute_statement', store=True, string='Paid in Month')
    amount_paid_current = fields.Monetary(compute='_compute_statement', store=True,
                                          string='Paid for the Month')
    amount_paid_arrears = fields.Monetary(compute='_compute_statement', store=True,
                                          string='Arrears Paid')
    amount_paid_advance = fields.Monetary(compute='_compute_statement', store=True,
                                          string='Paid in Advance')
    amount_waived = fields.Monetary(compute='_compute_statement', store=True, string='Waived in Month')
    closing_balance = fields.Monetary(compute='_compute_statement', store=True,
                                      string='Owing at Month End',
                                      help='Negative = credit (paid in advance).')
    status = fields.Selection([
        ('paid', 'Paid'),
        ('credit', 'In Credit'),
        ('partial', 'Part Paid'),
        ('owing', 'Owing'),
    ], compute='_compute_statement', store=True)

    @api.depends('room_id')
    def _compute_partner_id(self):
        for charge in self:
            if charge.room_id and not charge.partner_id:
                charge.partner_id = charge.room_id.owner_id

    @api.depends(*STATEMENT_DEPENDS)
    def _compute_statement(self):
        zero = dict(opening_balance=0.0, amount_adjusted=0.0, amount_paid=0.0, amount_paid_current=0.0,
                    amount_paid_arrears=0.0, amount_paid_advance=0.0, amount_waived=0.0,
                    closing_balance=0.0, status=False)
        for charge in self:
            period, room = charge.period_id, charge.room_id
            if charge.charge_type != 'monthly' or not period or not room or not period.date_from:
                charge.update(zero)
                continue
            d0, d1 = period.date_from, period.date_to

            def in_month(d):
                return d and d0 <= d <= d1

            opening = room._cam_balance_before(d0)
            payments = room.cam_payment_ids.filtered(lambda p: p.state == 'posted' and in_month(p.date))
            waivers = room.cam_waiver_ids.filtered(lambda w: w.state == 'approved' and in_month(w.date))
            adjustments = room.cam_charge_ids.filtered(
                lambda c: c.charge_type != 'monthly' and in_month(c.date))
            paid = sum(payments.mapped('amount'))
            waived = sum(waivers.mapped('amount'))
            adjusted = sum(adjustments.mapped('amount'))
            closing = opening + charge.amount + adjusted - paid - waived
            if closing > 0.005:
                status = 'partial' if paid > 0 else 'owing'
            elif closing < -0.005:
                status = 'credit'
            else:
                status = 'paid'
            charge.update({
                'opening_balance': opening,
                'amount_adjusted': adjusted,
                'amount_paid': paid,
                'amount_paid_current': sum(payments.mapped('amount_current')),
                'amount_paid_arrears': sum(payments.mapped('amount_arrears')),
                'amount_paid_advance': sum(payments.mapped('amount_advance')),
                'amount_waived': waived,
                'closing_balance': closing,
                'status': status,
            })

    @api.depends('room_id', 'charge_type', 'period_id')
    def _compute_display_name(self):
        types = dict(self._fields['charge_type'].selection)
        for charge in self:
            label = charge.period_id.name if charge.charge_type == 'monthly' else types.get(charge.charge_type)
            charge.display_name = ' - '.join(p for p in (charge.room_id.name, label) if p) or _('CAM Charge')

    @api.constrains('charge_type', 'period_id', 'room_id')
    def _check_one_monthly_charge(self):
        for charge in self.filtered(lambda c: c.charge_type == 'monthly'):
            if not charge.period_id:
                raise ValidationError(_('A monthly CAM fee must belong to a CAM period.'))
            dup = self.search_count([('id', '!=', charge.id), ('charge_type', '=', 'monthly'),
                                     ('period_id', '=', charge.period_id.id),
                                     ('room_id', '=', charge.room_id.id)])
            if dup:
                raise ValidationError(_('%(room)s is already charged for %(period)s.',
                                        room=charge.room_id.name, period=charge.period_id.name))

    def _check_period_open(self):
        for charge in self:
            if charge.period_id.state == 'closed':
                raise UserError(_('%s is closed - reopen the period to change its charges.',
                                  charge.period_id.name))

    def write(self, vals):
        if set(vals) - {'comment', 'partner_id'} and not self.env.context.get('cam_skip_period_check'):
            self._check_period_open()
        return super().write(vals)

    def unlink(self):
        self._check_period_open()
        return super().unlink()

    def action_open_receipt(self):
        """Record a receipt for this unit straight from its statement line."""
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window',
            'name': _('New CAM Receipt'),
            'res_model': 'next.cam.payment',
            'view_mode': 'form',
            'target': 'new',
            'context': {'default_room_id': self.room_id.id, 'default_partner_id': self.partner_id.id},
        }
