# New Lead Email Notification (Odoo 19)

Sends a branded "NEW LEAD" email every time a crm.lead is created
(website form, email alias, API, import or manual).

## Install on Odoo.sh
1. Unzip and commit the `quao_lead_notification` folder to the root of your Odoo.sh repo branch.
2. Push. Odoo.sh rebuilds the branch.
3. Apps > Update Apps List > search "New Lead Email Notification" > Activate.

## Configure
CRM > Configuration > Settings > New Lead Notification
- Recipients (default sales@quaorealty.com, comma-separated for several)
- Banner / accent colours
- Extra fields: pick custom lead fields (GCLID, Landing Page, Form Page...) to show under Marketing Info
- "Edit email template" opens the template for wording changes

The logo is the company logo from Settings > Companies.

## Bulk imports
Disable the toggle before importing, or create leads with context
`skip_new_lead_notification=True`, to avoid one email per row.
