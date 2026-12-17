# Team results — Metric Board

Open TV boards → Team results · Metric Board. For a paired Raspberry Pi, choose that board in Organization settings → TV devices → Board → Save assignment. The existing screen updates automatically; no kiosk keyboard or new login is required. Screen revocation and the existing display-only session controls still apply.

Five rows show this week, last week, this month, last month and this year:
- Produced: pieces accepted at final inspection, including eligible recovery after rework, using the quantity report definition. Operation completions are not added together.
- Shipped from stock: actual recorded departures of stock-fulfillment jobs.
- Total shipped: actual departures from both production and stock jobs. Stock is a subset; do not add these two shipment columns.
- Reversed departures are excluded, matching the report.

Weeks start Monday. Current periods are totals so far, not projections or comparisons against equivalent elapsed days. Calendar boundaries use the TV browser's time zone, displayed in the footer. Set the Raspberry Pi time zone correctly. Existing admin quantity reports use UTC date boundaries, so totals near midnight can differ when comparing local dates.

The aggregate board shows no names, customer addresses or individual job details. It refreshes every 15 seconds, displays the last successful update, marks failed requests Reconnecting, and marks data older than 45 seconds Stale. Retained values are labeled saved results. Portrait and landscape layouts show all five periods without pagination. Full screen uses the browser's full-screen facility.

No employee rankings, targets or inferred productivity scores are included. Counts depend on recording acceptance and physical departure promptly.

## Organization settings

Organization Admin → Team Results board lets admins choose one to four columns and one or more time periods. Settings are organization-wide, audited, and picked up by TVs on the next refresh. Screen users cannot change them. Organizations with Inventory enabled initially see Total produced, Received into local stock, Shipped from stock, and Total shipped; saved choices take precedence.

Received into local stock counts finished-production inventory-release records on their actual receipt date, including manual shelf-stock receipts and audited corrections. It is not another production completion or a physical shipment. Opening counts and inventory adjustments are excluded. Shipped from production and Shipped from stock are separate categories; Total shipped is their sum. Production and inventory receipts may overlap, and should not be added together.

## Our best week

Under Team Results board, choose a best-week metric or Hide, plus the organization's time zone. When enabled, all Team Results periods use this zone consistently across TVs. Best week compares recorded totals from completed Monday–Sunday calendar weeks across available history (not only this year). Equal totals keep the earliest week. A current week exceeding a prior completed-week record shows New weekly record with This week so far. With no completed week containing recorded results, the board says it is waiting; it does not invent a record. Counts follow the selected metric's event dates and exclude reversed shipments. Changes to historical records can change the record.
