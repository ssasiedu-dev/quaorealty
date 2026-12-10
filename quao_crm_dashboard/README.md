# QUAO CRM Management Dashboard (`quao_crm_dashboard`)

First version of the CRM management dashboard for QUAO Realty (Odoo 19).

## Where to find it
- **CRM › Reporting › Management Dashboard** (sales managers): four views
  (Lead distribution, Response & follow-up, Conversion & pipeline,
  Marketing & performance) with filters for period, associate, development,
  source, status and priority. Click any underlined figure to open the records.
- **CRM › Reporting › Allocation Log / Interactions**: the raw logs.
- **CRM › Configuration › Management Dashboard**: Developments, Stages &
  Milestones, Activity Channels, Reassignment Reasons.
- On every lead: **Log Interaction** and **Reassign** buttons, and a
  **Qualification & Tracking** tab.

## How the numbers are produced
| Measure | Source |
|---|---|
| Allocation date | `quao.lead.assignment` log, written on every salesperson change (manual, bulk, Odoo auto-assignment, reassignment wizard). Odoo's own `date_open` is overwritten on reassignment, so it is not used. |
| First attempt / first contact | `quao.lead.interaction`. Any interaction = attempt. Only *Reached*, *Client replied* and *Held/completed* = meaningful contact. |
| Interactions are created by | the Log Interaction button; marking an activity done (attempt only, unless the activity type is flagged "counts as contact", e.g. meetings and site viewings); emails / WhatsApp / SMS sent from the chatter; a customer email reply after we reached out. |
| Response time | Working hours (company working-hours calendar) from first allocation to first attempt. Target = system parameter `quao_crm_dashboard.response_target_hours` (default 2). |
| Funnel milestones | Dates set when a lead enters a stage mapped to a milestone (Configuration › Stages & Milestones), when a viewing is logged, when the qualification checklist is complete, and on won/lost. Skipped stages fill the earlier milestones (except viewing). |
| Original source | Copied from Source when the lead is created; not changed afterwards. |
| Ageing / inactivity / intervention | Computed live in the dashboard; also stored on the lead (refreshed on change and by a daily scheduled action) for list filters. |
| Stuck in stage | Odoo 19's native stage "Days to rot" (`rotting_threshold_days`). |
| Lost reason | Required in the Lost dialog (system parameter `quao_crm_dashboard.require_lost_reason`). |

Money is reported in **USD** (system parameter `quao_crm_dashboard.currency`).
By default Expected Revenue is assumed to be typed in USD and is shown as entered.
If it is typed in the company currency (GHS), set
`quao_crm_dashboard.convert_from_company_currency` to `True` to convert at today's rate.
All figures use comma thousands separators.

Conversion rates use the **cohort** of leads received in the selected period,
followed to today. Event counts (reservations, sales won, lost) use the date the
event happened.

## On install
- Creates the 7 developments, reassignment reasons, the "WhatsApp Follow-up"
  and "Site Viewing" activity types, and QUAO's lost reasons (if missing).
- Maps existing stages to milestones by name and adds **Site Viewing** and
  **Reservation** stages if none exist; sets default stuck-after days.
- Backfills enquiry date, original source, first allocation and milestone dates
  for existing leads. Response times cannot be recovered for history.
