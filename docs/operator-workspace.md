# Operator workspace on tablets

Operators without planner/admin roles land on Today after sign-in, focused on their primary station when configured. Users with combined roles can choose Shop Floor from the standard navigation. Station selection lasts for the signed-in browser session; signing in again restores the primary station. It is a view preference, not a permission change. HOT jobs remain first, and selecting a station does not bypass the production route.

Choose the station, then match a ready lot/unit traveler to the material. The tablet and station TV use the same readiness calculation. Working, ready, upcoming and waiting/held work are separated. Each tablet group shows up to 50 travelers; scan a traveler to find additional work. Counts describe units at each operation, not unique units across the entire route. Scanning a traveler is available in the collapsed scan section. Released, assigned internal operations open directly in station controls. Unreleased work, outside operations, holds, completed work and legacy unassigned jobs retain their appropriate status/handoff views.

The focused station screen shows the station, operation, PN/revision, traveler quantity, current operator and instructions. The drawing and available DXF download stay one tap away. Material identity and handling instructions appear with the work instructions when configured. Full material details, plan/first-piece records, history and split controls are under **Material, full plan & other actions**.

- **Start work** records the selected work type. Attended production is the default when first-piece approval is satisfied; otherwise setup is selected and the approval requirement is visible.
- **Finish & confirm quantity** is visible during your running session once first-piece approval is satisfied. Review the displayed traveler quantity, choose the verification result when required, then tap **Confirm [quantity] pieces completed**. This explicit button replaces the separate completion checkbox. Checks are not preselected. Measured results or check-sheet references still require evidence. Overlapping partial-production jobs retain their quantity-ready controls.
- **Pause or stop work** is visible above the completion form, with a controlled reason selection. Pause reserves the station; Stop releases it without completing the operation.
- **Resume work** is shown for paused work. Authorized covering operators are recorded under their own identities. A different operator cannot pause or stop someone else's running session.

Completion still enforces quantity, route order, first-piece approval, release, version checks, authorization and independent final inspection. If fewer pieces are ready, stop the session and use the controlled lot split before completing the smaller quantity. This UI update does not introduce per-piece tallying, offline completion or automatic split/inspection.

The shared header is reduced to shop identity and sign-out. Jobs returns to the station queue; More contains Help, Account security and Standard view. Packing, inspection and outside processing retain their existing detailed workflows; they are not redesigned by this station-work pass.

Validated with touch emulation at 1024×768 and portrait at 768×1024. Physical iPad/Safari, glove, stylus, scanner and printer acceptance remains a shop test.

Station queues refresh every 15 seconds while idle. Refresh pauses while scanning or using controls and does not refresh an open work form. A failed refresh displays a stale/offline warning. After completing an operation, a saved receipt shows the operation, actual operator, station and recorded time. It offers the next ready production task at that same station, respecting the queue order. If the same traveler has another ready step there, choose Open next task; otherwise choose Open next job. This does not start work automatically. Completed traveler / next stage opens the material’s onward handoff. Refreshing the receipt does not record another completion. For example, finishing one 50-piece lot from a 100-piece order makes 50 ready at the next station and leaves the other 50 upcoming. Upcoming work cannot be started through its station card. Station selection never changes user permissions.

## Dedicated TV and touch-only operation

Use a separate **display-only** account on each shared TV. Its cookie renews on successful requests, including live board refreshes, so normal daily use and overnight shutdowns do not require another sign-in. It has a one-year inactivity allowance; cookie deletion, explicit sign-out, revoked membership, credential changes or a signing-key change still require sign-in. Interactive accounts retain the existing eight-hour session lifetime. Existing display accounts gain the renewed device session on their next authenticated request; an already expired login must sign in once.

TV columns now shrink to the viewport even with long part numbers and branding. Full-screen mode uses the same responsive layout. If the TV itself crops the browser edges, use its Just Scan / Screen Fit / 1:1 picture setting.

For a released internal operation without a planner-assigned station, open the traveler and choose **Pick up at station**. Your selected station is preselected, and Start records the actual station and person for that traveler. Other stations stop showing that traveler as available while its session is open. Assigned operations retain their planned station. Route order, holds, outside processing and first-piece requirements still apply. First-piece checks require a planned station and independent approval. Planners can explicitly authorize unassigned station pickup when releasing the Job Plan; inactive assigned stations cannot be bypassed.

On completion, select **All N units completed** and a **Verification result**. No quantity or verification result is preconfirmed. Routine checks with no measured values require no typing. If measurements are required, choose measured results or an identified completed check sheet and supply those results/reference. Other verification requires details. A failed check must use stop/hold controls. The selected statement and details are saved with the plan criteria and operator audit trail.

## Ask a remote planner or admin

On the station traveler choose **Ask planner / admin**, choose a predefined message, review its wording, and send. The job, lot/unit, station and sender are attached automatically when opening from station work. Built-in snippets cover drawing, DXF, material, quality, quantity and assistance questions without typing. Choose **Other / type a note** when you need your own message. Planner/admin **Messages** shows the organization inbox; operator Messages shows their requests and the selected station's conversations.

Planners/admins can acknowledge, choose a predefined reply or type an Other message, and mark a conversation resolved. A new reply to a resolved conversation reopens it. The Messages unread count updates approximately every 15 seconds while the app is visible. Open the conversation to read the reply; refresh an already-open conversation to load new replies. Opening it marks the currently displayed messages read for that person. These are in-app alerts only: no email or background notification is sent when the app is closed. Never rely on messaging for emergency shutdown.

Messages are independent of station timers and quality holds. The operator must use Pause, Stop or the existing hold process when production needs to stop. Messages and status changes retain the actual sender and time. Ordinary users cannot edit or erase individual messages.

## Admin view switching

Organization admins have a **Switch view** menu in the standard app header, Shop Floor header and full-screen TV board. It opens Organization Admin, Planning/requests, Production jobs, Shop Floor, TV boards, Packing/dispatch, Shipping, Parts/drawings, Messages and Station reports directly without signing out.

Admin-only accounts can view station queues and open travelers in **Admin overview**. This is read-only for station production: starting, pausing, resuming and confirming work still require the Operator role. Admin accounts that also have Operator retain their normal production controls. The switcher does not change roles or organizations. Dedicated display-only accounts keep their restricted TV navigation.

### Message snippets

Organization Admin → **Message snippets** lets admins add, edit or disable organization-specific messages for new requests, replies or both. Built-in messages remain available. Operators select from the catalog and review the full text before sending. Editing a snippet never changes a message already sent; an open form with old wording must be reloaded before that snippet can be sent. Changes are audited.

New unread messages show a visible notification banner with **Open messages** and **Dismiss**. Dismiss hides the banner without marking messages read; another incoming message shows it again. The unread badge remains until conversations are opened. Notifications check every 15 seconds while the app is visible and immediately when returning to the app. They do not require browser notification permission or interrupt the work form.

### Dedicated TV screen logins

In Organization Admin → People & access, choose **Add TV screen**. Enter a unique screen login name (for example `laser-1-tv`), password and access reason. No person or email is required. Read-only display access is assigned automatically. Use those credentials with the organization on the TV, then choose its station board or whole-shop queue. Create a separate login for each screen so access can be revoked individually.

## Primary station and moving between stations

Admins assign an operator's primary station in **People & access → Manage → Primary station**. Only active stations in the current organization can be chosen. Save a reason; changes are audited and apply on the next sign-in without interrupting current work. Choose “No primary station” to let the operator choose at sign-in. TV accounts use their separate display workflow.

On sign-in the operator opens **Today**, focused on the primary station. Today shows current work, work planned for the browser’s current date, HOT jobs, ready work and waiting/upcoming work. A traveler can appear in more than one section. Planner/admin Today keeps its planning dashboard. **Change station** provides large touch buttons for any active station, marks the primary, and includes All stations. The choice lasts for this browser session; signing out and back in returns to the primary. Station choices are not stored in shared browser storage, so another operator does not inherit a previous operator's station. An inactive primary is ignored; an inactive current selection falls back to an active primary or the chooser.

Switching changes the queue, not permissions, planner assignments or running work. Pause or stop work with the existing controls before moving if appropriate. Actual production attribution continues to come from guarded work sessions and completion records, not the user's primary station. Station-specific qualification restrictions are not introduced by this preference.

## Shared document access and inspection

Production, inspection, packing and physical departure keep **Open drawing** visible beside the job identity. The prominent link identifies the attached PN and revision and opens an in-app, full-screen drawing viewer. The sticky navigation also offers Drawing. Uploaded PDFs have large Previous/Next, Zoom, Fit and Rotate controls; Back to job closes the viewer without changing form entries or work timers. Failed loads offer Retry inside the app. External references show the reference and request an approved PDF upload; they are not fetched or opened in another app. Production also exposes the attached DXF directly. A missing drawing is explicitly indicated; access and revision selection still come from the job’s attached document.

Inspection shows the required checks with large Pass / Fail controls. After physically checking every item, **I checked every item — mark remaining checks Pass** fills only unanswered checks. It never overwrites a Fail, confirms quantity, supplies measurements or acknowledges self-inspection. Choose a predefined reason for a hold. Numeric measurements appear when required by the job; the server still validates evidence, roles, independence, quantity and stale submissions.

After a touch inspection, the inspection page shows the recorded outcome, inspector and time. Accepted work offers packing to roles authorized for packing; held work directs the user to keep parts separate. The record is read from saved inspection history, not from a success flag in the URL. Existing packing and departure checks are unchanged.

## Packing and departure receipts

Packing and departure use the same touch-check component. Quantity buttons, traveler selection and the existing “mark all ready” shortcut remain available; a selected Problem is never overwritten. The **Confirm physically packed** and **Confirm physically departed** buttons explicitly attest to the physical action, replacing the separate confirmation checkbox. Required checks, accepted quantities, business approvals, destination and actual departure reference are still validated by the server.

After saving, a receipt shows the exact movement quantity, actor, timestamp and current job totals. A partial movement does not close the job. Packing offers a review of departure or the shipping manifest when boxes exist, plus labels and remaining accepted pieces. Departure shows the destination and reference. History/corrections are collapsed. Refreshing a receipt never repeats a movement; reversed records are visibly marked and do not offer onward movement actions. Shared drawing access stays visible throughout.

## Consistent job identity

Production, inspection, packing and departure now share one job header: action title, PN/revision, job number, traveler identifier when applicable, and a clearly labeled stage quantity. The signed-in user remains visible in the app bar. Production/inspection show the traveler quantity; packing shows pieces available to pack; departure shows packed pieces still onsite. These are different quantities, so the label always travels with the number.

Drawing access and Ask planner / admin stay directly below that identity block. Production retains its DXF control, station and shipment target. Help links carry the job and traveler context; packing/departure retain packing-related snippets. Inspector-only accounts keep drawing access without gaining messaging or production permissions. This layout does not change operation readiness, quantities, inspection requirements or shipping checks.

## Finding Start, Pause and Stop

Open a ready traveler from Today / Shop Floor. **Start / pause / stop controls** in the job header jumps to the station controls. Start appears before a session begins; Pause and Stop remain visible above completion checks during your session, and Resume appears when paused. Choose a reason before pausing/stopping. Stop releases the station without completing the operation. Another operator’s active session, inspection/packing-only work, unreleased jobs and holds retain their existing restrictions. Admin-only access remains read-only for station work; the Operator role is needed to execute it.

The viewer bundles Mozilla PDF.js 6.5.438 locally (Apache-2.0; license and integrity recorded under `static/vendor/pdfjs`). It renders pages to canvas without executing PDF scripts or interactive actions. Document access uses the existing authenticated, tenant-scoped drawing endpoint. No drawings are sent to a third-party viewer. Canvas resolution is bounded for tablet memory. Rendering follows the [PDF.js examples](https://mozilla.github.io/pdf.js/examples/). Browser tests cover a real two-page PDF, zoom, rotation, narrow layout, return navigation, and invalid-file fallback. Physical iPad/Safari and unusually complex/scanned customer PDFs still need shop testing.


All jobs hides completed jobs by default. Select **Show completed jobs** and **Apply** to include history; **Reset** returns to active work. A job is completed when all requested pieces have shipped or been received into stock. Accepted work awaiting fulfillment and partially shipped/stored jobs remain visible.
