from odoo import SUPERUSER_ID, api


def migrate(cr, version):
    """Recompute stored ageing / inactivity / intervention flags with the
    tracking start date, so lead lists and filters match the dashboard."""
    env = api.Environment(cr, SUPERUSER_ID, {})
    env['crm.lead']._cron_quao_refresh()
