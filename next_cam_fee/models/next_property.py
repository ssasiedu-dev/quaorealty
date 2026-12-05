# -*- coding: utf-8 -*-
from odoo import api, fields, models


def _default_cam_currency(env):
    """The Property Management Currency chosen in Settings (company currency if unset)."""
    return env.company._next_currency()


class NextProperty(models.Model):
    _inherit = 'next.property'

    cam_enabled = fields.Boolean(
        string='Charge CAM Fees', tracking=True,
        help='Homeowners of this property pay a monthly Common Area Maintenance (CAM) fee.')
    cam_currency_id = fields.Many2one(
        'res.currency', string='CAM Currency', default=lambda self: _default_cam_currency(self.env),
        help='Currency CAM fees are set, charged and received in (e.g. USD). Defaults to the '
             'Property Management Currency chosen in Settings.')
    cam_allocation_order = fields.Selection([
        ('current_first', "This month's fee first, then arrears"),
        ('arrears_first', 'Oldest arrears first, then this month'),
    ], string='Apply Receipts To', default='current_first', required=True,
        help='How a receipt is split between the fee for the month it is received in and '
             'arrears from earlier months. Anything beyond both is recorded as paid in advance. '
             'The split is only a suggestion - it can be edited on each receipt.')
    # compute_sudo: the CAM figures are shown on the property/room forms,
    # which front desk and housekeeping can open without CAM access rights.
    cam_unit_count = fields.Integer(compute='_compute_cam_stats', string='Billable Units', compute_sudo=True)
    cam_monthly_expected = fields.Monetary(
        compute='_compute_cam_stats', currency_field='cam_currency_id', string='Expected CAM / Month',
        compute_sudo=True)
    cam_balance_owing = fields.Monetary(
        compute='_compute_cam_stats', currency_field='cam_currency_id', string='CAM Owing',
        compute_sudo=True)

    @api.depends('room_ids.cam_billable', 'room_ids.cam_fee', 'room_ids.active')
    def _compute_cam_stats(self):
        for prop in self:
            units = prop.room_ids.filtered(lambda r: r.cam_billable and r.active)
            prop.cam_unit_count = len(units)
            prop.cam_monthly_expected = sum(units.mapped('cam_fee'))
            prop.cam_balance_owing = sum(b for b in prop.room_ids.mapped('cam_balance') if b > 0)

    def action_view_cam_statement(self):
        self.ensure_one()
        action = self.env['ir.actions.act_window']._for_xml_id('next_cam_fee.action_next_cam_charge')
        action['domain'] = [('property_id', '=', self.id)]
        action['context'] = {'search_default_group_period': 1}
        return action


class NextRoomType(models.Model):
    _inherit = 'next.room.type'

    cam_currency_id = fields.Many2one(related='property_id.cam_currency_id', string='CAM Currency')
    cam_fee = fields.Monetary(
        string='CAM Fee / Month', currency_field='cam_currency_id', tracking=True,
        help='Monthly Common Area Maintenance fee for every apartment of this type '
             '(can be overridden per apartment).')


class NextRoom(models.Model):
    _inherit = 'next.room'

    cam_billable = fields.Boolean(
        string='Pays CAM Fee', default=True, tracking=True,
        help='Untick for units that are not charged CAM fees (unsold, developer-owned, '
             'exempt...).')
    cam_currency_id = fields.Many2one(related='property_id.cam_currency_id', string='CAM Currency')
    cam_fee_override = fields.Monetary(
        string='CAM Fee Override', currency_field='cam_currency_id', tracking=True,
        help='Leave 0 to use the CAM fee of the apartment type.')
    cam_fee = fields.Monetary(
        string='CAM Fee / Month', currency_field='cam_currency_id',
        compute='_compute_cam_fee', store=True)

    cam_charge_ids = fields.One2many('next.cam.charge', 'room_id', string='CAM Charges')
    cam_payment_ids = fields.One2many('next.cam.payment', 'room_id', string='CAM Receipts')
    cam_waiver_ids = fields.One2many('next.cam.waiver', 'room_id', string='CAM Waivers')
    cam_balance = fields.Monetary(
        string='CAM Balance', currency_field='cam_currency_id', compute='_compute_cam_balance', compute_sudo=True,
        help='Positive = homeowner owes; negative = paid in advance (credit).')

    @api.depends('cam_fee_override', 'room_type_id.cam_fee')
    def _compute_cam_fee(self):
        for room in self:
            room.cam_fee = room.cam_fee_override or room.room_type_id.cam_fee

    @api.depends('cam_charge_ids.amount', 'cam_payment_ids.amount', 'cam_payment_ids.state',
                 'cam_waiver_ids.amount', 'cam_waiver_ids.state')
    def _compute_cam_balance(self):
        for room in self:
            charged = sum(room.cam_charge_ids.mapped('amount'))
            paid = sum(room.cam_payment_ids.filtered(lambda p: p.state == 'posted').mapped('amount'))
            waived = sum(room.cam_waiver_ids.filtered(lambda w: w.state == 'approved').mapped('amount'))
            room.cam_balance = charged - paid - waived

    def _cam_balance_before(self, date, exclude_payment=None, exclude_waiver=None):
        """Owing (positive) or credit (negative) on this unit from everything
        dated strictly before `date`."""
        self.ensure_one()
        charges = self.cam_charge_ids.filtered(lambda c: c.date and c.date < date)
        payments = self.cam_payment_ids.filtered(
            lambda p: p.state == 'posted' and p.date and p.date < date and p != exclude_payment)
        waivers = self.cam_waiver_ids.filtered(
            lambda w: w.state == 'approved' and w.date and w.date < date and w != exclude_waiver)
        return sum(charges.mapped('amount')) - sum(payments.mapped('amount')) - sum(waivers.mapped('amount'))
