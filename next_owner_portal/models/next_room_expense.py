# -*- coding: utf-8 -*-
from odoo import _, api, fields, models
from odoo.exceptions import ValidationError

from .next_expense_category import LEGACY_CATEGORIES


class NextRoomExpense(models.Model):
    """Internal expense entries (utilities, repairs, supplies, commissions,
    overhead) linked to a room or to a property as a whole, period-based.
    Feeds the internal net-income calculation that management reconciles
    against the manual `next.owner.net.revenue` figure BEFORE anything
    publishes to the owner, and the CAM fee expense reports (next_cam_fee).
    This model and its computed net-income are never shown on the Owner
    Portal directly.

    Two entry points share this one model: "Room Expenses" (scope=room,
    room required) and "Property Expenses" (scope=property, no room -
    common-area electricity, security, cleaning, staff salaries...)."""
    _name = 'next.room.expense'
    _description = 'Room/Property Expense'
    _inherit = ['mail.thread']
    _order = 'period_year desc, period_month desc, date desc, id desc'
    _rec_name = 'description'

    scope = fields.Selection([
        ('room', 'Room Expense'),
        ('property', 'Property Expense'),
    ], string='Expense For', compute='_compute_scope', store=True, readonly=False, required=True,
        precompute=True, tracking=True,
        help='Room: a cost incurred for one specific room/apartment. '
             'Property: a cost for the building as a whole, not tied to any room.')
    property_id = fields.Many2one('next.property', required=True, tracking=True, index=True)
    room_id = fields.Many2one('next.room', domain="[('property_id', '=', property_id)]", tracking=True,
                              help='Only for room expenses.')
    company_id = fields.Many2one(related='property_id.company_id', store=True)

    date = fields.Date(string='Expense Date', default=fields.Date.context_today, tracking=True)
    category_id = fields.Many2one('next.expense.category', string='Category', tracking=True,
                                  help='Line item on the Administration & Operations report.')
    category = fields.Selection(
        LEGACY_CATEGORIES, string='Expense Type', required=True, default='other',
        compute='_compute_category', store=True, readonly=False, precompute=True)

    period_month = fields.Selection([(str(i), str(i)) for i in range(1, 13)], required=True,
                                    default=lambda self: str(fields.Date.today().month))
    # Char, not Integer - see next_owner_net_revenue.py for why (avoids the
    # "2,026" thousands-separator bug on a plain year label).
    period_year = fields.Char(required=True, default=lambda self: str(fields.Date.today().year))

    amount = fields.Monetary(required=True, tracking=True)
    currency_id = fields.Many2one('res.currency', required=True,
                                  default=lambda self: self.env.company._next_currency())
    description = fields.Char()
    vendor_id = fields.Many2one('res.partner', string='Paid To')
    reference = fields.Char(string='Receipt / Invoice No.')

    receipt_file = fields.Binary(string='Receipt', attachment=True, copy=False,
                                 help='Scan or photo of the receipt/invoice, kept as proof of the expense.')
    receipt_filename = fields.Char(string='Receipt File Name', copy=False)
    has_receipt = fields.Boolean(compute='_compute_has_receipt', store=True, string='Receipt Attached')

    @api.depends('category_id', 'description', 'property_id', 'room_id', 'amount')
    def _compute_display_name(self):
        for rec in self:
            label = rec.description or rec.category_id.name or dict(LEGACY_CATEGORIES).get(rec.category, '')
            where = rec.room_id.display_name if rec.room_id else rec.property_id.name
            rec.display_name = ' - '.join(p for p in (label, where) if p) or _('Expense')

    @api.depends('room_id')
    def _compute_scope(self):
        for rec in self:
            if rec.room_id:
                rec.scope = 'room'
            elif not rec.scope:
                rec.scope = 'property'

    @api.depends('category_id')
    def _compute_category(self):
        for rec in self:
            rec.category = rec.category_id.legacy_category or rec.category or 'other'

    @api.depends('receipt_file')
    def _compute_has_receipt(self):
        for rec in self:
            rec.has_receipt = bool(rec.receipt_file)

    @api.onchange('date')
    def _onchange_date_period(self):
        if self.date:
            self.period_month = str(self.date.month)
            self.period_year = str(self.date.year)

    @api.onchange('scope')
    def _onchange_scope(self):
        if self.scope == 'property':
            self.room_id = False

    @api.onchange('room_id')
    def _onchange_room_id(self):
        if self.room_id:
            self.property_id = self.room_id.property_id

    @api.constrains('scope', 'room_id')
    def _check_scope_room(self):
        for rec in self:
            if rec.scope == 'room' and not rec.room_id:
                raise ValidationError(_("Choose the room this expense was incurred for, or record it as a "
                                        "Property Expense instead."))
            if rec.scope == 'property' and rec.room_id:
                raise ValidationError(_("A property expense is not tied to a room - clear the Room field "
                                        "or record it as a Room Expense."))

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get('date') and not vals.get('period_month'):
                d = fields.Date.to_date(vals['date'])
                vals.setdefault('period_month', str(d.month))
                vals.setdefault('period_year', str(d.year))
        return super().create(vals_list)

    def action_download_receipt(self):
        self.ensure_one()
        return {
            'type': 'ir.actions.act_url',
            'url': '/web/content/next.room.expense/%s/receipt_file/%s?download=true' % (
                self.id, self.receipt_filename or 'receipt'),
            'target': 'new',
        }


class NextRoomNetIncome(models.Model):
    """Internal, management-facing computation: room_revenue minus allocated
    expenses for a configurable period. This is NOT the figure shown to
    owners - see next.owner.net.revenue for that. Used to reconcile before
    a settlement statement publishes (section 8.3 of the spec)."""
    _inherit = 'next.room'

    def compute_internal_net_income(self, period_month, period_year):
        self.ensure_one()
        # Everything below is expressed in the NEXT currency (Settings), so
        # properties/expenses in different currencies add up correctly.
        company = self.property_id.company_id or self.env.company
        Folio = self.env['next.folio']
        folios = Folio.search([
            ('reservation_id.room_ids', 'in', self.id),
            ('state', 'in', ('finalized', 'invoiced')),
        ])
        revenue = 0.0
        for folio in folios:
            checkout = folio.reservation_id.actual_checkout
            if checkout and str(checkout.month) == str(period_month) and str(checkout.year) == str(period_year):
                revenue += company._next_convert(folio.amount_total, folio.currency_id, checkout.date())

        expenses = self.env['next.room.expense'].search([
            ('room_id', '=', self.id), ('period_month', '=', str(period_month)),
            ('period_year', '=', str(period_year)),
        ])
        total_expenses = sum(company._next_convert(e.amount, e.currency_id, e.date) for e in expenses)
        return {
            'room_revenue': revenue,
            'allocated_expenses': total_expenses,
            'net_income': revenue - total_expenses,
        }

    def action_generate_settlement_statement(self, period_month, period_year):
        """Reconciles the internal net_income against the published
        next.owner.net.revenue figure for the same period, then generates
        the Owner Settlement/Payout Statement PDF (report/*). Raises a
        warning (posted as a message, not a hard stop) if they diverge
        significantly, so management can review before sending to the owner."""
        NetRevenue = self.env['next.owner.net.revenue']
        for room in self:
            internal = room.compute_internal_net_income(period_month, period_year)
            published = NetRevenue.search([
                ('room_id', '=', room.id), ('period_month', '=', str(period_month)),
                ('period_year', '=', str(period_year)), ('state', '=', 'published'),
            ], limit=1)
            company = room.property_id.company_id or self.env.company
            published_amount = company._next_convert(published.amount, published.currency_id) if published else 0.0
            if published and abs(published_amount - internal['net_income']) > 0.01:
                room.message_post(
                    body='Reconciliation warning: published net revenue (%s) differs from internally '
                         'computed net income (%s) for %s/%s.' % (
                             company._next_format(published_amount), company._next_format(internal['net_income']),
                             period_month, period_year))
        return self.env.ref('next_owner_portal.action_report_next_owner_settlement').report_action(self)


class NextPropertyProfitability(models.Model):
    """Team review item #9: property-level profitability rolled up from
    every room's compute_internal_net_income() above - internal/management
    only, feeding the Property Profitability Report
    (wizard/next_profitability_report_wizard.py)."""
    _inherit = 'next.property'

    def _get_profitability_breakdown(self, period_month, period_year):
        self.ensure_one()
        room_rows = []
        revenue = expenses = 0.0
        for room in self.room_ids:
            result = room.compute_internal_net_income(period_month, period_year)
            room_rows.append({
                'room': room, 'revenue': result['room_revenue'],
                'expenses': result['allocated_expenses'], 'net_income': result['net_income'],
            })
            revenue += result['room_revenue']
            expenses += result['allocated_expenses']
        # Building-wide costs (common-area power, security, cleaning...) are
        # not allocated to any room but still reduce the property's result.
        company = self.company_id or self.env.company
        property_expenses = sum(company._next_convert(e.amount, e.currency_id, e.date) for e in
                                self.env['next.room.expense'].search([
                                    ('property_id', '=', self.id), ('room_id', '=', False),
                                    ('period_month', '=', str(period_month)), ('period_year', '=', str(period_year)),
                                ]))
        expenses += property_expenses
        return {
            'property': self, 'revenue': revenue, 'expenses': expenses,
            'property_expenses': property_expenses,
            'currency': company._next_currency(),
            'net_income': revenue - expenses, 'rooms': room_rows,
        }
