# -*- coding: utf-8 -*-
from odoo import fields, models
from odoo.tools.misc import formatLang


class ResCompany(models.Model):
    _inherit = 'res.company'

    next_currency_id = fields.Many2one(
        'res.currency', string='Property Management Currency',
        help='Currency the NEXT Property Management suite works in (e.g. USD): default for new '
             'properties, room rates, expenses, owner bills, CAM fees and maintenance costs, and the '
             'currency every dashboard, report and portal total is shown in. Leave empty to use the '
             'company currency. A property, bill or expense can still use another currency; its '
             'amounts are converted at the day\'s rate when totals are added up.')

    def _next_currency(self):
        """Working/reporting currency of NEXT Property Management for this company."""
        self.ensure_one()
        return self.next_currency_id or self.currency_id

    def _next_convert(self, amount, from_currency, date=None):
        """`amount` expressed in `from_currency`, converted to the NEXT currency
        (Odoo's rate for `date`, today if not given)."""
        self.ensure_one()
        target = self._next_currency()
        if not amount or not from_currency or from_currency == target:
            return amount or 0.0
        return from_currency.sudo()._convert(amount, target, self, date or fields.Date.context_today(self))

    def _next_format(self, amount, currency=None):
        """Amount formatted with its currency symbol (NEXT currency by default)."""
        self.ensure_one()
        return formatLang(self.env, amount or 0.0, currency_obj=currency or self._next_currency())
