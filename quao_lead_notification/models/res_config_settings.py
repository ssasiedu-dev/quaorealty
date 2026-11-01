from odoo import fields, models


class ResConfigSettings(models.TransientModel):
    _inherit = 'res.config.settings'

    lead_notify_enabled = fields.Boolean(
        related='company_id.lead_notify_enabled', readonly=False)
    lead_notify_email = fields.Char(
        related='company_id.lead_notify_email', readonly=False)
    lead_notify_banner_color = fields.Char(
        related='company_id.lead_notify_banner_color', readonly=False)
    lead_notify_accent_color = fields.Char(
        related='company_id.lead_notify_accent_color', readonly=False)
    lead_notify_field_ids = fields.Many2many(
        related='company_id.lead_notify_field_ids', readonly=False)
