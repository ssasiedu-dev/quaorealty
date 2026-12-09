{
    'name': 'NEXT Property Management - CAM Fees',
    'version': '19.0.1.1.0',
    'category': 'Industries/Real Estate',
    'summary': 'Common Area Maintenance (CAM) fees per apartment: monthly billing, receipts '
               '(current / arrears / advance), waivers, defaulters and CAM-vs-expense reports',
    'description': """
NEXT Property Management - CAM Fees
===================================
Common Area Maintenance fees charged to the homeowner of every apartment,
and the monthly management report built on them.

* CAM fee rate per apartment type (Studio, One Bed, ...) with a per-unit
  override, in the CAM currency (USD by default) of each property.
* Monthly CAM periods: one click raises the month's charge for every
  billable apartment; the period carries the month's exchange rate used to
  convert local-currency expenses.
* Receipts split into fee for the month, arrears and advance (suggested
  automatically, editable), with a receipt/proof upload.
* Opening balances / adjustments, and approved fee waivers.
* Running statement per apartment: owing at the start of the month,
  charged, paid, waived, owing at month end, plus a comment column.
* Shared expenses (e.g. general staff salaries) split across properties.
* Director dashboard: portfolio KPIs, every property side by side, 12-month
  trend, arrears ageing, expense breakdown, largest debtors, latest receipts
  and a list of what needs attention.
* Monthly CAM report (PDF): receipts analysis, CAM fee vs expenses,
  Administration & Operations expense breakdown, defaulters per property,
  waivers, and the year-to-date CAM analysis per property.
""",
    'author': 'NEXT Property Management',
    'license': 'LGPL-3',
    'depends': ['next_base', 'next_owner_portal'],
    'data': [
        'security/ir.model.access.csv',
        'security/next_cam_security.xml',
        'data/next_cam_sequence_data.xml',
        'report/next_cam_report.xml',
        'report/next_cam_report_templates.xml',
        'views/next_cam_dashboard_views.xml',
        'views/next_cam_period_views.xml',
        'views/next_cam_charge_views.xml',
        'views/next_cam_payment_views.xml',
        'views/next_cam_waiver_views.xml',
        'views/next_cam_shared_expense_views.xml',
        'views/next_property_views.xml',
        'wizard/next_cam_report_wizard_views.xml',
        'views/next_cam_menus.xml',
    ],
    'installable': True,
    'application': False,
}
