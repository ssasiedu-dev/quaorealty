# -*- coding: utf-8 -*-
from odoo import _, fields, models


class ResConfigSettings(models.TransientModel):
    _inherit = 'res.config.settings'

    next_currency_id = fields.Many2one(related='company_id.next_currency_id', readonly=False)

    def action_next_apply_currency_to_properties(self):
        """Switch existing properties to the selected currency - only those
        with no reservations yet, since a property's currency is also the
        currency of its folios."""
        self.ensure_one()
        currency = self.company_id._next_currency()
        props = self.env['next.property'].search([('company_id', '=', self.company_id.id),
                                                  ('currency_id', '!=', currency.id)])
        free = props.filtered(lambda p: not p._next_has_bookings())
        free.write({'currency_id': currency.id})
        skipped = props - free
        message = _('%(done)s property(ies) switched to %(ccy)s.', done=len(free), ccy=currency.name)
        if skipped:
            message += ' ' + _('Kept unchanged because they already have reservations: %s',
                               ', '.join(skipped.mapped('name')))
        return {
            'type': 'ir.actions.client', 'tag': 'display_notification',
            'params': {'title': _('Property currency'), 'message': message,
                       'type': 'warning' if skipped else 'success', 'sticky': bool(skipped),
                       'next': {'type': 'ir.actions.act_window_close'}},
        }
