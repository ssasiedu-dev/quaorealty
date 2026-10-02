{
    'name': 'CRM Bulk Lead Assignment',
    'version': '19.0.1.0.0',
    'summary': 'Assign multiple selected leads to one salesperson at once',
    'description': """
CRM Bulk Lead Assignment
=========================
Adds an action on the Leads list view: select multiple leads, choose a
salesperson from a dropdown, and assign them all in one action.
""",
    'category': 'Sales/CRM',
    'author': 'Your Company',
    'license': 'LGPL-3',
    'depends': ['crm'],
    'data': [
        'security/ir.model.access.csv',
        'wizard/crm_lead_bulk_assign_views.xml',
    ],
    'installable': True,
    'application': False,
}
