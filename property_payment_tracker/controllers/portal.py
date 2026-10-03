# -*- coding: utf-8 -*-
from odoo import http
from odoo.exceptions import AccessError, MissingError
from odoo.http import request

from odoo.addons.portal.controllers.portal import CustomerPortal, pager as portal_pager


class PropertyPaymentPortal(CustomerPortal):

    def _ppt_domain(self, partner):
        return [
            ('partner_id', 'child_of', [partner.commercial_partner_id.id]),
            ('state', 'in', ('running', 'completed')),
        ]

    def _prepare_home_portal_values(self, counters):
        values = super()._prepare_home_portal_values(counters)
        if 'ppt_plan_count' in counters:
            Plan = request.env['property.payment.plan']
            values['ppt_plan_count'] = Plan.search_count(self._ppt_domain(request.env.user.partner_id)) \
                if Plan.has_access('read') else 0
        return values

    @http.route(['/my/property-plans', '/my/property-plans/page/<int:page>'], type='http', auth='user', website=True)
    def portal_my_property_plans(self, page=1, **kw):
        values = self._prepare_portal_layout_values()
        Plan = request.env['property.payment.plan']
        domain = self._ppt_domain(request.env.user.partner_id)
        count = Plan.search_count(domain)
        pager = portal_pager(url='/my/property-plans', total=count, page=page, step=self._items_per_page)
        plans = Plan.search(domain, order='date_agreement desc, id desc', limit=self._items_per_page,
                            offset=pager['offset'])
        request.session['my_property_plans_history'] = plans.ids[:100]
        values.update({
            'plans': plans,
            'page_name': 'property_plans',
            'pager': pager,
            'default_url': '/my/property-plans',
        })
        return request.render('property_payment_tracker.portal_my_property_plans', values)

    @http.route(['/my/property-plans/<int:plan_id>'], type='http', auth='public', website=True)
    def portal_my_property_plan(self, plan_id, access_token=None, report_type=None, download=False, **kw):
        try:
            plan_sudo = self._document_check_access('property.payment.plan', plan_id, access_token=access_token)
        except (AccessError, MissingError):
            return request.redirect('/my')
        if report_type in ('html', 'pdf', 'text'):
            report = kw.get('report') == 'plan' and 'property_payment_tracker.action_report_ppt_plan' \
                or 'property_payment_tracker.action_report_ppt_statement'
            return self._show_report(model=plan_sudo, report_type=report_type, report_ref=report, download=download)
        values = self._get_page_view_values(
            plan_sudo, access_token, {'plan': plan_sudo, 'page_name': 'property_plan'},
            'my_property_plans_history', False, **kw)
        return request.render('property_payment_tracker.portal_my_property_plan', values)

    @http.route(['/my/property-plans/<int:plan_id>/receipt/<int:payment_id>'], type='http', auth='public', website=True)
    def portal_my_property_receipt(self, plan_id, payment_id, access_token=None, **kw):
        try:
            plan_sudo = self._document_check_access('property.payment.plan', plan_id, access_token=access_token)
        except (AccessError, MissingError):
            return request.redirect('/my')
        payment = plan_sudo.payment_ids.filtered(lambda p: p.id == payment_id and p.state in ('in_process', 'paid'))
        if not payment:
            return request.redirect('/my/property-plans/%s' % plan_id)
        return self._show_report(model=payment, report_type='pdf',
                                 report_ref='property_payment_tracker.action_report_ppt_receipt', download=True)
