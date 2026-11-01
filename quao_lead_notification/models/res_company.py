from odoo import fields, models


class ResCompany(models.Model):
    _inherit = 'res.company'

    lead_notify_enabled = fields.Boolean(
        string='Send New Lead Email',
        default=True,
    )
    lead_notify_email = fields.Char(
        string='New Lead Recipients',
        default='sales@quaorealty.com',
        help='Comma-separated email addresses that receive the "New Lead" email.',
    )
    lead_notify_banner_color = fields.Char(
        string='Banner Colour',
        default='#1f1f2e',
    )
    lead_notify_accent_color = fields.Char(
        string='Accent Colour',
        default='#c9a96e',
    )
    lead_notify_field_ids = fields.Many2many(
        'ir.model.fields',
        'res_company_lead_notify_field_rel',
        'company_id',
        'field_id',
        string='Extra Fields in Email',
        domain="[('model', '=', 'crm.lead'), ('ttype', 'not in', ('binary', 'one2many'))]",
        help='Additional lead fields (e.g. custom GCLID, Landing Page, Form Page fields) '
             'shown under "Marketing Info" in the email.',
    )
