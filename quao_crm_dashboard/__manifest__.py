{
    'name': 'QUAO CRM Management Dashboard',
    'version': '19.0.1.1.0',
    'category': 'Sales/CRM',
    'summary': 'Lead allocation, response, conversion, source, pipeline, '
               'lost-reason, productivity and reassignment dashboard for QUAO Realty',
    'description': """
QUAO CRM Management Dashboard
=============================
Adds the data CRM needs for management reporting, and a dashboard on top:

* Development (project) on every lead, enquiry date and locked original source
* Allocation log: every assignment / reassignment with date, method and reason
* Interaction log: calls, WhatsApp, emails, meetings and viewings with outcome
  (reached / no answer / ...), so "contacted" and "meaningful" are measurable
* First-response time in working hours, 2-hour and same-working-day compliance
* Funnel milestone dates (qualified, opportunity, viewing, proposal,
  reservation, won, lost) that survive skipped stages
* Qualification checklist (budget, property type, timeline, decision-maker)
* Lead ageing and inactivity buckets, missed follow-ups, management
  intervention flags (refreshed daily)
* Repeat-enquiry handling: website / advert duplicates matched by email, phone
  or customer go to the original owner and are merged before assignment
* Management dashboard (CRM > Reporting > Management Dashboard) with four
  views and global filters; every figure opens the records behind it
""",
    'author': 'RXY Apps Ltd',
    'license': 'LGPL-3',
    'depends': ['crm', 'mail', 'utm', 'resource'],
    'data': [
        'security/ir.model.access.csv',
        'data/quao_project_data.xml',
        'data/reassign_reason_data.xml',
        'data/activity_type_data.xml',
        'data/ir_cron_data.xml',
        'wizard/lead_reassign_views.xml',
        'views/quao_project_views.xml',
        'views/lead_assignment_views.xml',
        'views/lead_interaction_views.xml',
        'views/crm_lead_views.xml',
        'views/config_views.xml',
        'views/dashboard_action.xml',
        'views/menus.xml',
    ],
    'assets': {
        'web.assets_backend': [
            'quao_crm_dashboard/static/src/dashboard/*',
        ],
    },
    'post_init_hook': 'post_init_hook',
    'installable': True,
    'application': False,
}
