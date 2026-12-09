{
    'name': 'NEXT Property Management - Maintenance Sample Data',
    'version': '19.0.1.0.0',
    'category': 'Industries/Real Estate',
    'summary': 'Sample maintenance team, equipment and tickets for trying the Maintenance module - test databases only',
    'description': """
Loads a working maintenance operation on top of the CAM sample properties:
a supervisor and two officers, 16 pieces of equipment across the four
properties (some overdue, some due soon, one due for replacement), their
cost history, and about 25 tickets in every state - new, assigned, in
progress, resolved and verified - raised by guests, owners, front desk and
staff, a few late and one with an external contractor.

DO NOT install on a production database. On odoo.sh it is installed
automatically on development builds only.
""",
    'author': 'NEXT Property Management',
    'license': 'LGPL-3',
    'depends': ['next_maintenance', 'next_cam_fee_demo'],
    'data': [],
    'post_init_hook': 'post_init_hook',
    'installable': True,
    'application': False,
}
