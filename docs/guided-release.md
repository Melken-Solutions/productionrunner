# One review and atomic release

From New production request or Edit request, choose **Save draft** for unfinished work or **Save & continue to release**. A saved request offers **Review & release to floor**. Both saved-request details and release review use the same readiness checks and correction links. The unreleased Job Plan and its release action also share the ticket-readiness checks.

Review the drawing package, ordered Job Plan, material, ERP references and configured clearance checks. Choose batch, lots or serial tracking. Staged deliveries require lots or serial units; lots require an explicit run quantity. Select the confirmation and tap **Approve & release to floor** once.

The server records document approval, creates the JobRunner and travelers, records the ERP checks you explicitly confirmed, and releases to the floor in one database transaction. If any step fails, all changes from that submission roll back. An already approved request retains that earlier approval if a later submission fails. Earlier independent actions are never undone by this command.

A signed review is bound to the planner, organization, request and referenced settings/documents. Changed requirements stop stale submissions. Reviews expire after one hour; reopen the review if it expires. A successful submission records a receipt in the existing request audit history. Retrying the same review and tracking choices during its validity returns the existing job without duplicate travelers, release events, ERP checkpoints or HOT alerts. Different choices after successful release are rejected; use the existing job's controlled correction process.

If the connection fails, retry the unchanged submission or open the saved request to see its current job. A missing response is not proof of failure. The form also works without JavaScript. Previously created unreleased tickets retain their existing Job Plan/release flow; this command does not adopt or overwrite them.

ERP verification is manual: this does not submit confirmations to SAP or another ERP. Production checks and inspection still occur during execution. Build templates are created and maintained in **Parts & drawings**, not during release.

## Scheduled production start

Set the optional **Scheduled production start** beside quantity and required date. On a new or edited request, the start cannot be after the required date. Saving a changed date invalidates prior request approval and records the scheduling change. Creating the JobRunner copies the date into its existing production calendar as the whole-job default. Saved part templates and repeated jobs do not reuse old start dates.

Use Production calendar to reschedule an existing job or an individual traveler. Traveler dates override the whole-job date, including an explicitly cleared traveler date. Calendar recovery dates may be after an overdue deadline; the original required date remains unchanged.

Today shows planned quantities on their scheduled day and earlier unfinished/unshipped quantities under **Earlier scheduled work**. A future date does not appear in Planned today. It can still appear under HOT, readiness, or other action groups. Scheduling does not release work, reserve machine capacity, or prohibit an authorized early start.

Production ticket, shop-floor and TV queues prioritize HOT rank, then ascending scheduled start, then ascending required date. Undated jobs follow dated jobs at the same HOT rank. Travelers use their own effective date; whole-job boards use the job default. Existing ordering breaks exact ties.
