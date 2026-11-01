{
    'name': 'New Lead Email Notification',
    'version': '19.0.1.0.0',
    'category': 'Sales/CRM',
    'summary': 'Send a branded "New Lead" email to the sales team whenever a lead is created',
    'description': """
Automatically emails a configurable address (default: sales@quaorealty.com)
every time a lead/opportunity is created in CRM - from the website form,
email alias, API or manual entry.

The email has a branded banner with the company logo, the contact details,
the customer's message and the marketing (UTM) information.

Configure in CRM > Configuration > Settings > New Lead Notification.
    """,
    'author': 'RXY Apps Ltd',
    'license': 'LGPL-3',
    'depends': ['crm', 'mail'],
    'data': [
        'data/mail_template_data.xml',
        'views/res_config_settings_views.xml',
    ],
    'installable': True,
    'application': False,
}
