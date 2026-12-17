# Management results

Admins open **Organization Admin → Management results**, **Switch view → Management results**, or the link from TV boards. The page is at `/management/results`. It updates every minute while visible; Refresh now updates immediately. Auto-update can be paused. Changed filters wait for Apply filters; expanded detail sections remain open after refresh. A failed or stale refresh is visibly marked and retains the previous snapshot.

## Questions it answers

- **What did we achieve?** Accepted production, physical shipments, and stock shipments for this week, last week, this month, last month, this year, or custom dates (up to 366 days).
- **What mix of work is moving?** Standard/Custom, request source, fulfillment method and part-number breakdowns. Source and fulfillment are independent: Smartsheet or ERP requests can use production or shelf stock.
- **Where should we act?** Current pieces owed, overdue staged commitments, HOT jobs, quality holds, jobs awaiting release, accepted pieces awaiting packing, packed pieces awaiting departure and vendor quantities/late returns. Each open job links to its progress page.
- **Where is time going?** Recorded setup, attended production, unattended machine and pause hours, plus leading pause reasons. Recorded lot scrap, failed inspection events and open rework cases provide quality signals.

Filters apply to all sections. Period-based activity and the current backlog are labeled separately: changing to last month does not turn the open-work section into a historical snapshot. Missing ship dates are explicitly counted. Cancelled and fully shipped jobs are excluded from current backlog; recorded activity on cancelled jobs remains in historical totals.

## Counting rules

Production and departures reuse `quantity_reports.records`, matching Team results. A piece can be produced in one period and shipped in another. Stock fulfillment does not count as new production. Physical departures include partial shipments; reversed departures are excluded. Outside-vendor transfers, packing and labels are not departures. Shipment totals are gross, not net of later customer returns. Deleted jobs are absent.

Part type uses current catalog classification with request type as fallback and an explicit unknown group for legacy records. Reclassification can regroup historical results. Part-number summaries combine revisions; job detail/export identifies the revision. No grouping interprets Smartsheet as an ERP or hardcodes customer routing.

Comparison is the immediately preceding equal elapsed duration; current periods are incomplete. Time-zone-aware date boundaries use the browser's zone automatically, with a visible editable zone. Daily totals respect that zone, including daylight-saving transitions.

Lot scrap is only explicitly authorized lot-scrap piece counts, not offcuts or sheet usage. Failure counts are inspection events, including repeated failures, not unique defective pieces. Station hours use corrected interval evidence clipped to the period; concurrent paused work is not machine downtime. Missing time capture is unknown. We do not infer cost, margin, OEE, scrap rate or on-time-delivery percentages without adequate underlying evidence.

## Detail and export

Part and open-job tables display up to 100 rows to keep the page usable. Filter by part number for detail. **Export CSV**, **Export Excel**, and **Export PDF** download all matching jobs with production, shipping, stock shipping and current outstanding quantities, filter period, time zone and snapshot timestamp. CSV and Excel text is spreadsheet-formula escaped. Excel keeps quantities numeric and includes report details, frozen headings and filters. PDF uses a landscape layout with repeating headings, page numbers and quantity totals. Exports use the selected form filters and a fresh snapshot; current outstanding balances are distinct from activity within the reporting period. Daily totals, job evidence and metric definitions are expandable.

## Access and implementation

Page, refresh endpoint and CSV require organization admin membership and are tenant-scoped. TV/display and operator logins do not gain management access. All endpoints disable caching. Refresh skips hidden tabs and overlapping requests and has a 20-second timeout. The report uses bulk tenant reads without per-job queries, existing records only, and no new schema or data mutations.
