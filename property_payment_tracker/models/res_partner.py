# -*- coding: utf-8 -*-
from odoo import api, fields, models

from .property_payment_schedule import PAYMENT_STATUS


class ResPartner(models.Model):
    _inherit = 'res.partner'

    ppt_plan_ids = fields.One2many('property.payment.plan', 'partner_id', string="Property Payment Plans")
    ppt_property_ids = fields.One2many('property.property', 'partner_id', string="Assigned Properties")
    ppt_currency_id = fields.Many2one('res.currency', compute='_compute_ppt_figures')
    ppt_selling_price = fields.Monetary(string="Property Selling Price", compute='_compute_ppt_figures',
                                        currency_field='ppt_currency_id',
                                        help="Total contract amount of the customer's active payment plans.")
    ppt_paid_to_date = fields.Monetary(string="Payment to Date", compute='_compute_ppt_figures',
                                       currency_field='ppt_currency_id')
    ppt_outstanding = fields.Monetary(string="Outstanding", compute='_compute_ppt_figures',
                                      currency_field='ppt_currency_id')
    ppt_default_amount = fields.Monetary(string="Default Amount", compute='_compute_ppt_figures',
                                         currency_field='ppt_currency_id')
    ppt_due_amount = fields.Monetary(string="Due Now", compute='_compute_ppt_figures',
                                     currency_field='ppt_currency_id')
    ppt_next_due_date = fields.Date(string="Next Due Date", compute='_compute_ppt_figures')
    ppt_payment_status = fields.Selection(PAYMENT_STATUS, string="Property Payment Status",
                                          compute='_compute_ppt_figures')
    ppt_plan_count = fields.Integer(compute='_compute_ppt_figures')
    ppt_property_count = fields.Integer(compute='_compute_ppt_figures', string="Number of Properties")
    ppt_progress = fields.Float(string="Paid (%)", compute='_compute_ppt_figures')

    @api.depends_context('company')
    def _compute_ppt_figures(self):
        report_currency = self.env.company._ppt_currency()
        Plan = self.env['property.payment.plan']
        plans_by_partner = {}
        if self.ids:
            for plan in Plan.search([('partner_id', 'in', self.ids), ('state', 'in', ('running', 'completed'))]):
                plans_by_partner.setdefault(plan.partner_id.id, Plan)
                plans_by_partner[plan.partner_id.id] |= plan
            all_counts = dict(Plan._read_group([('partner_id', 'in', self.ids)], ['partner_id'], ['__count']))
            prop_counts = dict(self.env['property.property']._read_group(
                [('partner_id', 'in', self.ids)], ['partner_id'], ['__count']))
        else:
            all_counts, prop_counts = {}, {}
        rank = {'default': 4, 'partially_paid': 3, 'upcoming': 2, 'paid': 1}
        for partner in self:
            plans = plans_by_partner.get(partner.id, Plan)
            # one currency for all the customer's plans -> show it as is, otherwise convert
            currency = plans.currency_id if len(plans.currency_id) == 1 else report_currency
            partner.ppt_currency_id = currency
            partner.ppt_selling_price = plans._ppt_sum('contract_amount', currency)
            partner.ppt_paid_to_date = plans._ppt_sum('amount_paid', currency)
            partner.ppt_outstanding = plans._ppt_sum('amount_outstanding', currency)
            partner.ppt_default_amount = plans._ppt_sum('amount_default', currency)
            partner.ppt_due_amount = plans._ppt_sum('amount_due', currency)
            dates = [d for d in plans.mapped('next_due_date') if d]
            partner.ppt_next_due_date = min(dates) if dates else False
            statuses = [s for s in plans.mapped('payment_status') if s]
            partner.ppt_payment_status = max(statuses, key=lambda s: rank[s]) if statuses else False
            partner.ppt_plan_count = all_counts.get(partner._origin, 0)
            partner.ppt_property_count = prop_counts.get(partner._origin, 0)
            partner.ppt_progress = (100.0 * partner.ppt_paid_to_date / partner.ppt_selling_price) \
                if partner.ppt_selling_price else 0.0

    def action_ppt_view_plans(self):
        self.ensure_one()
        action = self.env['ir.actions.act_window']._for_xml_id(
            'property_payment_tracker.action_property_payment_plan')
        action['domain'] = [('partner_id', '=', self.id)]
        action['context'] = {'default_partner_id': self.id}
        return action

    def action_ppt_view_properties(self):
        self.ensure_one()
        action = self.env['ir.actions.act_window']._for_xml_id(
            'property_payment_tracker.action_property_property')
        action['domain'] = [('partner_id', '=', self.id)]
        action['context'] = {'default_partner_id': self.id}
        return action

    def action_ppt_print_statement(self):
        return self.env.ref('property_payment_tracker.action_report_ppt_partner_statement').report_action(self)

    def action_ppt_send_statement(self):
        self.ensure_one()
        template = self.env.ref('property_payment_tracker.mail_template_ppt_partner_statement',
                                raise_if_not_found=False)
        return {
            'name': "Send Statement",
            'type': 'ir.actions.act_window',
            'res_model': 'mail.compose.message',
            'view_mode': 'form',
            'views': [(False, 'form')],
            'target': 'new',
            'context': {
                'default_model': 'res.partner',
                'default_res_ids': self.ids,
                'default_template_id': template.id if template else False,
                'default_composition_mode': 'comment',
                'force_email': True,
            },
        }

    def _ppt_statement_plans(self):
        self.ensure_one()
        return self.env['property.payment.plan'].search(
            [('partner_id', '=', self.id), ('state', 'in', ('running', 'completed'))])
