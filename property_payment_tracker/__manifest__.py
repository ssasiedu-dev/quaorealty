# -*- coding: utf-8 -*-
{
    'name': 'Property Payment Tracker',
    'version': '19.0.1.2.0',
    'category': 'Accounting/Accounting',
    'summary': 'Flexible property payment plans, receipts, customer statements, '
               'default tracking, reminders and director reports.',
    'description': """
Property Payment Tracker
========================
Track what each customer agreed to pay for the property assigned to them,
record the money as real Odoo payments, and always know who is paid up,
who is upcoming, who is partially paid and who is in default.

* Property register (projects, types, selling price, assigned customer)
* Multi-currency pricing: price properties in USD (or any currency) while the
  company books in GHS; receive payments in either currency at an agreed rate
* Flexible, non-systematic payment schedules (any date, any amount)
* One-click payment recording that posts a real accounting payment
* Branded payment receipts with amount in words and verification QR
* Customer statements: payment plan versus actual payments
* Statuses: Paid, Upcoming, Partially Paid, Default
* Automatic payment reminders and overdue notices by email
* Monthly director report: defaulters and next month's expected cash
* Customer card figures: selling price, paid to date, outstanding, default
* Property documents on each customer (Reservation Form, Offer Letter, SPA,
  Sublease) with upload/download and a completion bar (25% each)
* Collections dashboard and customer portal
""",
    'author': 'Property Payment Tracker',
    'license': 'LGPL-3',
    'depends': ['base', 'mail', 'account', 'contacts', 'portal'],
    'data': [
        'security/property_security.xml',
        'security/ir.model.access.csv',
        'data/ir_sequence_data.xml',
        'data/property_type_data.xml',
        'report/report_paperformat.xml',
        'report/report_layout.xml',
        'report/report_receipt.xml',
        'report/report_statement.xml',
        'report/report_payment_plan.xml',
        'report/report_director.xml',
        'data/mail_template_data.xml',
        'data/ir_cron_data.xml',
        'wizard/register_payment_views.xml',
        'wizard/generate_schedule_views.xml',
        'views/property_property_views.xml',
        'views/property_payment_plan_views.xml',
        'views/property_payment_schedule_views.xml',
        'views/account_payment_views.xml',
        'views/res_partner_views.xml',
        'views/property_monthly_report_views.xml',
        'views/res_config_settings_views.xml',
        'views/portal_templates.xml',
        'views/menus.xml',
    ],
    'demo': [
        'demo/property_demo.xml',
    ],
    'assets': {
        'web.assets_backend': [
            'property_payment_tracker/static/src/scss/property_tracker.scss',
            'property_payment_tracker/static/src/dashboard/*',
        ],
        'web.report_assets_common': [
            'property_payment_tracker/static/src/scss/report.scss',
        ],
    },
    'images': ['static/description/banner.png'],
    'application': True,
    'installable': True,
}
