{
    'name': 'NEXT Property Management - CAM Sample Data',
    'version': '19.0.1.0.0',
    'category': 'Industries/Real Estate',
    'summary': 'Sample CAM data (October 2026 deck) for trying the CAM Fees module - test databases only',
    'description': """
Loads a worked example into the CAM Fees module so every screen and the
monthly CAM report have something to show:

* The Essence, 233 Boulevard, Legacy Square and One Elm, with apartment types,
  homeowners and apartments; Legacy Square unit by unit as on the October 2026
  defaulters slide (Sept balances, October payments, comments).
* October 2026 receipts, Administration & Operations expenses (GHS), shared
  general staff salary/allowance, One Elm waivers.
* Legacy Square January-September 2026 history for the year-to-date page.

DO NOT install on a production database. On odoo.sh it is installed
automatically on development builds only.
""",
    'author': 'NEXT Property Management',
    'license': 'LGPL-3',
    'depends': ['next_cam_fee'],
    'data': [],
    'post_init_hook': 'post_init_hook',
    'installable': True,
    'application': False,
}
