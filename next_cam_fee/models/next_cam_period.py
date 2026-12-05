# -*- coding: utf-8 -*-
import calendar

from dateutil.relativedelta import relativedelta

from odoo import _, api, fields, models
from odoo.exceptions import UserError, ValidationError

from .next_property import _default_cam_currency


class NextCamPeriod(models.Model):
    """One CAM billing month (e.g. October 2026) across the CAM properties.

    Generating the period raises that month's charge for every billable
    apartment; the period also carries the month's exchange rate, used to
    express local-currency (GHS) expenses in the CAM currency (USD) on the
    CAM reports - e.g. GHS 117,777.35 / 12.00 = $9,814.78."""
    _name = 'next.cam.period'
    _description = 'CAM Fee Period'
    _inherit = ['mail.thread']
    _order = 'date_from desc'

    name = fields.Char(compute='_compute_name', store=True)
    date_from = fields.Date(string='Month', required=True, tracking=True,
                            default=lambda self: fields.Date.context_today(self).replace(day=1),
                            help='Any day in the month - stored as the first day of the month.')
    date_to = fields.Date(compute='_compute_name', store=True, string='Month End')
    company_id = fields.Many2one('res.company', required=True, default=lambda self: self.env.company)
    local_currency_id = fields.Many2one(related='company_id.currency_id', string='Local Currency')
    cam_currency_id = fields.Many2one('res.currency', string='CAM Currency', required=True,
                                      default=lambda self: _default_cam_currency(self.env))
    exchange_rate = fields.Float(
        string='Exchange Rate', digits=(12, 4), required=True, default=1.0, tracking=True,
        help='Local currency for 1 unit of the CAM currency this month (e.g. 1 USD = 12.00 GHS). '
             'Used to convert expenses into the CAM currency on the reports.')
    property_ids = fields.Many2many(
        'next.property', string='Properties', domain=[('cam_enabled', '=', True)],
        default=lambda self: self.env['next.property'].search([('cam_enabled', '=', True)]))
    state = fields.Selection([
        ('draft', 'Draft'),
        ('open', 'Charged'),
        ('closed', 'Closed'),
    ], default='draft', required=True, tracking=True, copy=False)
    charge_ids = fields.One2many('next.cam.charge', 'period_id', string='Charges')
    charge_count = fields.Integer(compute='_compute_totals')
    amount_expected = fields.Monetary(compute='_compute_totals', currency_field='cam_currency_id',
                                      string='Expected')
    amount_received = fields.Monetary(compute='_compute_totals', currency_field='cam_currency_id',
                                      string='Received')
    amount_owing = fields.Monetary(compute='_compute_totals', currency_field='cam_currency_id',
                                   string='Owing at Month End')
    notes = fields.Html()

    _month_company_uniq = models.Constraint(
        'unique(date_from, company_id)', 'A CAM period already exists for this month.')

    @api.depends('date_from')
    def _compute_name(self):
        for period in self:
            if period.date_from:
                period.name = '%s %s' % (calendar.month_name[period.date_from.month], period.date_from.year)
                period.date_to = period.date_from + relativedelta(day=31)
            else:
                period.name = False
                period.date_to = False

    @api.depends('charge_ids.amount', 'charge_ids.amount_paid', 'charge_ids.closing_balance')
    def _compute_totals(self):
        for period in self:
            monthly = period.charge_ids.filtered(lambda c: c.charge_type == 'monthly')
            period.charge_count = len(monthly)
            period.amount_expected = sum(monthly.mapped('amount'))
            period.amount_received = sum(monthly.mapped('amount_paid'))
            period.amount_owing = sum(b for b in monthly.mapped('closing_balance') if b > 0)

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get('date_from'):
                vals['date_from'] = fields.Date.to_date(vals['date_from']).replace(day=1)
        periods = super().create(vals_list)
        # Receipts and waivers entered before their month's period existed
        # are attached to it now.
        for period in periods:
            domain = [('company_id', '=', period.company_id.id), ('period_id', '=', False),
                      ('date', '>=', period.date_from), ('date', '<=', period.date_to)]
            self.env['next.cam.payment'].search(domain).write({'period_id': period.id})
            self.env['next.cam.waiver'].search(domain).write({'period_id': period.id})
        return periods

    def write(self, vals):
        if vals.get('date_from'):
            vals['date_from'] = fields.Date.to_date(vals['date_from']).replace(day=1)
            if any(p.charge_ids for p in self):
                raise UserError(_('Charges were already raised for this period - '
                                  'reset them before changing the month.'))
        return super().write(vals)

    @api.constrains('exchange_rate')
    def _check_rate(self):
        for period in self:
            if period.exchange_rate <= 0:
                raise ValidationError(_('The exchange rate must be greater than zero.'))

    @api.model
    def _find_for_date(self, date, company=None):
        if not date:
            return self.browse()
        company = company or self.env.company
        return self.search([('company_id', '=', company.id), ('date_from', '<=', date),
                            ('date_to', '>=', date)], limit=1)

    def action_generate_charges(self):
        """Raise the month's CAM fee for every billable apartment of the
        period's properties. Safe to run again: units already charged for
        the month are skipped, so units added mid-month can be billed later."""
        Charge = self.env['next.cam.charge']
        for period in self:
            if period.state == 'closed':
                raise UserError(_('%s is closed.', period.name))
            properties = period.property_ids.filtered('cam_enabled')
            if not properties:
                raise UserError(_('Select at least one property that charges CAM fees.'))
            already = set(period.charge_ids.filtered(lambda c: c.charge_type == 'monthly').mapped('room_id').ids)
            vals_list = []
            for prop in properties:
                for room in prop.room_ids.filtered(lambda r: r.active and r.cam_billable and r.cam_fee > 0):
                    if room.id in already:
                        continue
                    vals_list.append({
                        'period_id': period.id,
                        'charge_type': 'monthly',
                        'date': period.date_from,
                        'room_id': room.id,
                        'partner_id': room.owner_id.id,
                        'amount': room.cam_fee,
                        'description': _('CAM fee %s', period.name),
                    })
            Charge.create(vals_list)
            if period.state == 'draft':
                period.state = 'open'
            period.message_post(body=_('%s CAM charge(s) raised.', len(vals_list)))
        return True

    def action_close(self):
        self.write({'state': 'closed'})

    def action_reopen(self):
        self.write({'state': 'open'})

    def action_reset_charges(self):
        for period in self:
            if period.state == 'closed':
                raise UserError(_('Reopen %s before resetting its charges.', period.name))
            period.charge_ids.filtered(lambda c: c.charge_type == 'monthly').unlink()
            period.state = 'draft'
        return True

    def action_view_charges(self):
        self.ensure_one()
        action = self.env['ir.actions.act_window']._for_xml_id('next_cam_fee.action_next_cam_charge')
        action['domain'] = [('period_id', '=', self.id)]
        action['context'] = {'search_default_group_property': 1, 'default_period_id': self.id}
        return action

    def action_open_report(self):
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window',
            'name': _('CAM Monthly Report'),
            'res_model': 'next.cam.report.wizard',
            'view_mode': 'form',
            'target': 'new',
            'context': {'default_period_id': self.id},
        }
