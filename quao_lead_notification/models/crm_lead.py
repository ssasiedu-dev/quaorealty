import logging

from odoo import api, fields, models
from odoo.tools import format_datetime, html2plaintext

_logger = logging.getLogger(__name__)


class CrmLead(models.Model):
    _inherit = 'crm.lead'

    @api.model_create_multi
    def create(self, vals_list):
        leads = super().create(vals_list)
        # Pass context key `skip_new_lead_notification=True` (e.g. during
        # bulk imports) to create leads without sending the email.
        if not self.env.context.get('skip_new_lead_notification'):
            leads._send_new_lead_notification()
        return leads

    def _send_new_lead_notification(self):
        template = self.env.ref(
            'quao_lead_notification.mail_template_new_lead',
            raise_if_not_found=False,
        )
        if not template:
            return
        template = template.sudo()
        for lead in self.sudo():
            company = lead.company_id or self.env.company
            recipients = (company.lead_notify_email or '').strip()
            if not company.lead_notify_enabled or not recipients:
                continue
            try:
                # Queued in the outgoing mail queue; the mail cron is
                # triggered immediately, so it goes out within seconds.
                template.send_mail(
                    lead.id,
                    force_send=False,
                    email_values={'email_to': recipients},
                )
            except Exception:
                # Never block lead creation because of an email problem.
                _logger.exception(
                    'New lead notification failed for crm.lead %s', lead.id)

    # ------------------------------------------------------------------
    # Helpers used by the email template
    # ------------------------------------------------------------------

    def get_lead_notify_company(self):
        self.ensure_one()
        return self.company_id or self.env.company

    def get_lead_notify_backend_url(self):
        self.ensure_one()
        return '%s/odoo/crm.lead/%s' % (self.get_base_url(), self.id)

    def get_lead_notify_logo_url(self):
        self.ensure_one()
        company = self.get_lead_notify_company()
        return '%s/logo.png?company=%s' % (self.get_base_url(), company.id)

    def get_lead_notify_message(self):
        self.ensure_one()
        return html2plaintext(self.description or '').strip()

    def get_lead_notify_submitted(self):
        self.ensure_one()
        tz = self.env.user.tz or 'UTC'
        return format_datetime(self.env, self.create_date, tz=tz, dt_format='medium')

    def get_lead_notify_extra_rows(self):
        """Return [(label, value, is_url)] for the extra fields chosen in Settings."""
        self.ensure_one()
        rows = []
        company = self.get_lead_notify_company()
        for field_rec in company.lead_notify_field_ids:
            field = self._fields.get(field_rec.name)
            if not field:
                continue
            value = self[field.name]
            if field.type == 'many2one':
                display = value.display_name or ''
            elif field.type == 'many2many':
                display = ', '.join(value.mapped('display_name'))
            elif field.type == 'selection':
                selection = dict(field._description_selection(self.env))
                display = selection.get(value, '') if value else ''
            elif field.type == 'boolean':
                display = 'Yes' if value else 'No'
            elif field.type == 'datetime':
                display = format_datetime(self.env, value, tz=self.env.user.tz or 'UTC') if value else ''
            elif field.type == 'date':
                display = fields.Date.to_string(value) if value else ''
            elif field.type == 'html':
                display = html2plaintext(value or '').strip()
            elif field.type == 'monetary':
                display = '%s %s' % (self.company_currency.symbol or '', value) if value else ''
            else:
                display = '' if value in (False, None) else str(value)
            display = display or '-'
            rows.append((field_rec.field_description, display, display.startswith(('http://', 'https://'))))
        return rows
