# Mark multiple jobs HOT

Planners and organization admins can select jobs on Work queue and Requests → All requests, choose priority 1–99 (1 highest), and use Mark selected HOT. Select all eligible jobs shown applies to the current filtered list only, with a limit of 100 jobs per submission. Requests must already have a production job; closed or cancelled jobs cannot be selected. Filtering and sorting are retained after saving, so a Normal-only filter will no longer show the newly HOT jobs. A confirmation states the selected and updated counts.

Each changed job uses the same priority write path as an individual change: its version increments, priority_changed audit is written, original HOT age is preserved, and a newly HOT released job emits the existing HOT floor notification. Existing HOT jobs receive the chosen priority but do not emit a new-job alert again. Reapplying the same priority is a no-op. Bulk clear is not included; individual Clear HOT remains available.

The action revalidates organization, current membership/role, every selected version and current eligibility under one write lock. A stale, closed, cancelled or unavailable selection rejects the entire submission. Nothing is silently skipped. CSRF is required. Manual row selection and submission work without JavaScript; select-all and selection counts use the external script under the app CSP.


## Dismissing HOT notices

HOT notifications have a large Close button pinned at the top, and Escape closes them when a keyboard is available. Tablet and other app-page notices disappear after eight seconds; TV notices disappear after twelve seconds. Dismissals are remembered on that browser for the signed-in user and organization, including across page navigation and station changes. Other open tabs share dismissals. New alert events can still notify the user. Clearing browser storage clears this memory.

Only TV displays use the flashing edge effect. Jobs remain HOT in the work queues. Closing or automatically hiding a notice is not acknowledgement and never starts work; Acknowledge remains an explicit recorded action.

Opening an app page or changing stations silently loads the current HOT queue. Existing HOT jobs never trigger a popup on entry, even if they have not been acknowledged or dismissed. Only new HOT events arriving while the page is open trigger a notice. This does not change TV-board alerts.
