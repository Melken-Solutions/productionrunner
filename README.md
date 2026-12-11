# ProductionRunner

A runnable, **provisional** manufacturing workflow MVP: one part number per ticket, a physical JobRunner barcode traveler that stays with the material, organization-scoped, role-controlled production operations, and independent final inspection.

**Specification status:** PR v1.9 was referenced but its contents were unavailable through the linked chat. This implementation is based on the current request and the visible traveler/hybrid-tracking decisions. It is not a claim of PR v1.9 compliance. See [requirements and open decisions](docs/requirements.md) before approving the draft PR.

## Cloud subscription direction

Melken Solutions is the developer/service provider; subscribing shops are customer organizations. Cloud hosting is the primary direction. See the [cloud pilot plan and implemented hosting foundations](docs/cloud-pilot.md). A hosted customer needs no local application server; the local server runbook remains an alternative. The testing service is deployed on Render with Supabase PostgreSQL. Deployment is not a claim of production qualification; native MFA and subscription billing remain separate work.

## User help and current workflow guides

Signed-in shop users can open **Help** in the account navigation for the request-to-delivery walkthrough. See the [documentation index](docs/index.md) for focused guides. Delivery schedules are entered beside quantity in the initial request; production lot size is chosen separately.

## Initial shop installation

The agreed pilot layout is **Laser 1, Laser 2 and Packing**, each with a mini PC driving a station TV and a separate operator desk monitor, plus a fourth mini PC/TV for the whole-shop queue. Shared shop equipment is one network printer; the application server is hosted centrally in the preferred cloud arrangement; an existing office workstation handles planner/admin uploads and scheduling. **No tablets are planned.** Operators print travelers/drawings and transfer downloaded DXFs to the lasers by USB. TV and operator sessions use separate browser profiles.

See [the installation plan and pilot acceptance procedure](docs/hardware.md) for equipment totals, document/revision handling, network and backup needs, and deployment work still outstanding.

## Shop installation guides

- [Server installation, HTTPS, startup, backups and recovery](docs/server-installation.md) — alternative on-premises Windows/Ubuntu deployment, not required for cloud customers.
- [Windows mini PC installation](docs/mini-pc-installation.md) — extended displays, separate browser profiles, printing, USB transfer and shift-start checks.

These are deployment runbooks, not a claim that a shop server or unattended kiosk has been installed or qualified.

## Run locally

Requires Python 3.12 or newer. No external database or cloud account is needed.

```sh
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python -m flask --app productionrunner init-db
python -m flask --app productionrunner add-tenant demo-shop --name "Demo Customer Shop"
python -m flask --app productionrunner add-user planner --tenant demo-shop --roles planner
python -m flask --app productionrunner add-user operator --tenant demo-shop --roles operator
python -m flask --app productionrunner add-user inspector --tenant demo-shop --roles inspector
python -m flask --app productionrunner run --host 127.0.0.1 --port 5000
```

Each `add-user` command prompts for a password (12+ characters). There are no seeded accounts or default passwords. Open <http://127.0.0.1:5000>. Enter organization `demo-shop` when signing in. Use separate browser profiles or sign out between roles or organizations. `init-db` preserves existing records.

SQLite data and the generated session signing secret live in ignored `instance/`. Keep both private. The built-in server is for local evaluation; do not expose it as a production service.

## Upgrade an existing single-tenant database

Stop the application and all writers. Keep the database and session secret private. `init-db` refuses to silently upgrade the original schema. Explicitly assign **all existing users and records** to the organization that owns them:

```sh
python -m flask --app productionrunner migrate-tenancy --tenant demo-shop --name "Melken Solutions" --backup instance/pre-tenancy.sqlite3
```

The backup path must not exist. Migration preserves IDs, credentials, workflow state and audit entries, checks ownership constraints, and rolls back on failure. Keep the backup secure; it contains password hashes and manufacturing data. Existing sessions must sign in again with an organization. To restore, stop the app and replace its database with the backup, then run the previous application version; do not run the new app against the legacy schema.

For additional organizations, run `add-tenant`. Usernames identify people globally; membership roles belong to one organization. Give an existing identity access or revoke access without deleting history:

```sh
python -m flask --app productionrunner set-membership planner --tenant another-shop --roles viewer
python -m flask --app productionrunner set-membership planner --tenant another-shop --revoke
```

Create `another-shop` first. Role changes and revocation take effect on the next request. CLI provisioning is trusted host administration, not a web admin privilege. Passwords remain available; optional PIN sign-in is described below.

## PIN sign-in and security history

For an existing tenant-enabled database, stop the app, make a SQLite backup, and run `python -m flask --app productionrunner init-db` once before restarting. This adds credential, attempt-limit and security-history tables without changing existing accounts or workflow records. Original single-tenant databases must use `migrate-tenancy` first.

A trusted local administrator can enroll or reset an individual membership's PIN:

```sh
python -m flask --app productionrunner set-pin operator --tenant demo-shop --reason "Initial station enrollment"
```

Enter the new PIN twice at the hidden prompts. PINs contain 6–12 digits, are hashed, and are scoped to the named organization. Do not put credentials in command-line arguments or audit reasons. On the sign-in page, select **PIN** and enter organization, username and PIN. This is individual authentication; shared role PINs are not supported. Roles and independent-inspection rules are unchanged.

Run `set-pin` again to reset, or add `--disable` to disable PIN sign-in without prompting for a new PIN. Both invalidate existing PIN sessions for that organization on their next request; password sessions remain valid. CLI actions record the local OS account as the administrator, the target membership, reason and UTC timestamp. Tenant admins can open **Security history** to see the latest 200 events; PIN values/hashes are never included there.

Both sign-in methods share a persistent five-failure limit per organization/username in a 15-minute window. A source-address limit of 50 failures in that window also covers unknown accounts. Locked requests return HTTP 429 until the original window expires; successful authentication clears the account counter, but not the source counter. PIN reset does not clear throttling. Forwarded-IP headers are not trusted; behind a reverse proxy, requests may share the proxy's source limit. Limits are local-MVP policy choices pending requirements review.

## Try the vertical slice

1. Sign in as `planner`; create a ticket for `PN-1001`, revision `A`, quantity `2`. Enter work instructions with acceptance criteria and two routing steps, one per line (`Cut | Cut to drawing dimensions`, then `Assemble | Fit per work instruction`).
2. Choose **Prepare print / reprint**, print at 100%, scan-test the Code 128 symbol, and attach the JobRunner to the material container.
3. Sign in as `operator`. Scan into the work queue field, using a keyboard-wedge scanner with an Enter suffix, or type the printed `JR-…` ID. Open the ticket and complete each operation in sequence for all units.
4. Sign in as `inspector`. Record a pass with evidence to accept the batch, or a failure to hold it. A user who completed any production step cannot inspect that ticket, even if assigned both roles.
5. Inspect the audit history. Refresh or restart the server: records persist.

Batch tracking remains the default. New serial tickets now create independent unit travelers and progress records. Serials must be unique **within the ticket**; no cross-ticket serial registry is enforced. Split/merge and different route definitions per unit are not implemented. Held work supports documented repair and independent reinspection as described below.

## Try independent serial travelers

1. Create a new ticket with **Independent serial units**, quantity 2, serials `S1` and `S2`, and an ordered route.
2. Open each unit from the ticket’s progress table. Choose **Prepare unit print / reprint**, print and scan-test its `JR-U-…` barcode, and attach it to that individual unit. The parent `JR-…` barcode opens the ticket overview; its printed page is a cover sheet, not a unit traveler.
3. Scan a unit barcode as an operator and complete its route one step at a time. Every unit has its own version and progress; advancing S1 does not advance S2. Reprints retain the same unit ID.
4. Inspect each finished unit separately. Anyone who performed production on that unit is disqualified from inspecting it; production on a different unit does not disqualify the inspector. These independence rules are provisional pending specification review.
5. Pass accepts that unit; fail holds only that unit. Segregate held material. Other units may continue, but the ticket summary remains held if any unit is held and becomes accepted only when all units pass. The ticket summary is not a shipping authorization.

For an existing database, stop the app, make a SQLite backup and run `python -m flask --app productionrunner init-db` before restarting to add the serial tables. For the original pre-tenancy schema, use `migrate-tenancy` first. **Existing serial-inventory tickets retain whole-batch execution and are marked Legacy serial inventory.** No historical operation or inspection is expanded into inferred unit records. There is no automatic conversion of in-progress or completed tickets.


## Verify

```sh
pip install -r requirements-dev.txt
python -m pytest -q
```

Tests cover independent unit routing/inspection, parallel progress, held siblings, unit travelers, cross-tenant denials, stale/duplicate submissions, unit audit atomicity, legacy serial compatibility, PIN workflow/inspection, reset/disable, hashing, concurrent and persistent throttling, security-history access, additive upgrades, two-organization isolation, scoped roles, membership revocation, migration/backup/rollback, the end-to-end workflow, permissions, self-inspection denial, route order, fail/hold behavior, stale and concurrent submissions, validation rollback, CSRF, output escaping, persistence, barcode output, and audit immutability. GitHub Actions runs the suite on Python 3.12 and 3.14.

## Documentation

- [Product and software architecture](docs/architecture.md)
- [Hardware and station design](docs/hardware.md)
- [Requirements, assumptions and PR v1.9 reconciliation](docs/requirements.md)
- [Repository inspection and delivery record](docs/repository-inspection.md)

This is a local evaluation slice. Before shop-floor rollout, reconcile the specification, validate physical printers/scanners, harden authentication and hosting, establish backup/restore, and approve the manufacturing workflow.

## HOT jobs and queue priority

Planners and admins can use **Mark HOT** in the work queue or ticket detail, choose a priority from 1–99 (1 highest, default 10), update that priority, or **Clear HOT**. Other roles see the flag without editing controls. HOT belongs to the whole job and appears on its individual serial-unit pages.

The work queue defaults to newest jobs first and supports search (traveler, PN, revision, source reference, destination), production-status / priority / route-station filters, and oldest, HOT/schedule, start-date, required-date and PN sorting. GET parameters preserve selections in links; Reset restores the default. These are read-only presentation controls. Station queues and TV boards retain their production priority ordering. HOT changes still record actor, timestamp and old/new priority; stale changes require a reload.

HOT affects queue order only: it never releases held material, skips routing or permits self-inspection. Status remains visible, including for held/accepted jobs; HOT is not automatically cleared on acceptance. After backing up an existing database, run `init-db` before restarting to add the priority table without changing existing jobs.

## Parts, revisions and drawings

Open **Parts & drawings** from the header. Planners/admins can add an exact PN/revision with a description and either a PDF upload (maximum 10 MB) or an HTTPS drawing link. Search by PN/description and open any revision’s drawing. Uploads are stored inside the SQLite database with a SHA-256 digest; database backups include the drawing bytes. No external document service is contacted by the server.

On **Create ticket**, choose a PN/revision from the list. Its PN and revision fill automatically, with a link to view the drawing, and the drawing reference is attached on creation. Manual PN entry remains supported and automatically matches an existing exact PN/revision in the current organization. If none exists, the ticket is created without a drawing, as before. Batch tickets, serial-ticket overviews and individual units all show the linked drawing.

Existing tickets without a drawing can use **Attach matching drawing** after that exact PN/revision has been added to the library. This requires planner/admin permission and records an audit event; it never replaces a drawing already attached. New library entries are immutable. Add a new revision when a drawing changes. External URLs are fixed references, not snapshots of their destinations: use version-specific HTTPS URLs and verify the revision at the source. Local filesystem/SMB paths are not web links; upload the PDF instead. External authentication remains with the source system.

Stop the app, make a database backup and run `init-db` before restarting an existing installation. This adds library/mapping/audit tables without changing current tickets or guessing drawing associations. PDF admission checks the extension, signature and size, not malware or full document validity; use trusted drawings during local testing. Uploaded PDFs are served only to authenticated members of the owning tenant with PDF MIME, no-sniff, no-store and sandbox headers. There is no formal drawing approval/release workflow yet.

## Laser DXF files

Planners/admins can upload an optional DXF alongside the drawing when creating a part revision. For an existing revision, open it in **Parts & drawings** and use **Attach DXF**. One nonempty `.dxf` file up to 20 MB is allowed per revision. Once attached, it cannot be replaced or deleted; add a new part revision for a changed production file. Adding the first DXF makes it available to all jobs already linked to that exact revision.

Operators can choose **Download DXF for laser** on the part, ticket or individual unit page. All authenticated members of the owning organization have the same download access as for its drawings. The download retains the original bytes and uses a PN/revision-based `.dxf` filename. It is an attachment, not a browser preview. Upload and download-request events record the user/time in the part revision history; a download-request event does not prove that the file was saved or loaded into a machine. Downloading never completes a production operation.

Files are stored with a SHA-256 digest in SQLite and are included in database backups. Validation checks only extension, nonempty content and size; there is no CAD geometry, units, toolpath, malware or laser compatibility validation. Verify the file and setup in the laser’s own software before production. ProductionRunner does not connect to or operate the laser. Back up and run `init-db` before restarting an older installation to add the DXF table without changing existing part/drawing records.


## Admin user management and production controls

Sign in as an admin and open **Admin** in the header. Create individual users with an initial password, assign explicit roles, enroll/reset/disable their tenant PIN, or revoke/restore organization access. Every web change requires a reason and creates a security-history entry. PIN edits invalidate PIN sessions; role/access changes invalidate all sessions for that membership, including sessions that remained unused while access was revoked. Passwords are global identities and cannot be reset by a tenant admin. Existing usernames cannot be claimed through this console. Last-admin protection applies to web access edits and `set-membership`; grant another admin before removing the last one.

On a ticket, admins can **Cancel ticket** with a reason and confirmation. Cancellation is permanent, blocks new recorded production/inspection/rework for all its units, appears on live and newly printed travelers, and moves the ticket behind active jobs in the queue. Historical state and records remain intact. Notify operators and segregate material: this software does not stop machinery or invalidate paper already printed. Part-library downloads remain available.

For a failed batch or individual unit, an admin can **Authorize rework** by recording a reason, repair instructions and acceptance criteria. This first slice supports one documented repair step per case. An operator records repair evidence, then an Inspector-role user records pass/fail against the criteria. Independent inspection is the default; Small-shop mode permits explicitly acknowledged self-inspection unless the job requires independence. Production and repair contributors remain recorded. A pass accepts that batch/unit; a fail keeps it held and permits a new case. Original failed inspections are never overwritten, and each round remains in the traveler audit history. Admin alone cannot complete repairs, inspect, or directly clear a hold. Serial siblings retain their own progress.

Stop the server, back up SQLite, and run `init-db` before restart. The upgrade adds control tables without rewriting existing production history. These are provisional local-testing workflows, pending manufacturing-process review; concessions, scrap disposition, split/merge and multi-step rework routing remain out of scope.


## Organization management

The **Admin** header link opens a central portal for organization details, users, production controls and security history. Choose **Manage organization** to edit the current organization’s display name, contact name/email, phone and address. Contact fields are optional. Its existing organization sign-in code remains read-only, so a name change does not affect login. Name changes appear in the header and newly rendered travelers; previously printed paper is unchanged. Contact details do not send notifications.

Local admins can view or change only their current organization’s profile. Saves require a reason, reject stale forms, and atomically record before/after values in security history. Other organizations cannot be selected through a form or URL. This first version manages the signed-in organization; developer admins manage organizations separately at `/developer`. Back up the database and run `init-db` before restarting to add the profile table without changing existing organization names or sign-in codes.


## Two admin levels

**Organization Admin** uses the normal organization sign-in and manages only that organization’s profile, members, PINs and production controls. The local role remains `admin`. It cannot grant developer access.

**Developer Admin** signs in at `/developer/login` with a separate platform username/password, without an organization code or PIN. The developer portal lists all organizations, creates an organization and its initial local admin atomically, edits organization profiles, creates additional local admins, and grants/removes local admin from existing organization members. Removing the last local admin is blocked. Removing an admin’s only role disables their organization access; other roles are preserved. Assignments invalidate affected membership sessions. Existing global usernames are not claimed or reset when creating local admins.

Developer accounts are provisioned only by the trusted local host:

```sh
python -m flask --app productionrunner add-developer your-name --reason 'Initial developer administrator'
python -m flask --app productionrunner set-developer-access your-name --inactive --reason 'Access revoked'
```

The first command prompts for a confirmed password (12–256 characters). Use `--active` to restore access. Last-active-developer protection applies; disabling/restoring increments a credential version so old sessions cannot return. Developer creation/access changes are recorded with the local OS actor. No developer password or role management is exposed to organization admins.

Developer sign-in uses durable account/source throttling and CSRF protection. Its credential store and sessions are separate from organization users. Developer access does not grant manufacturing execution or inspection, and the portal does not impersonate a tenant user. Sign out and use an individual organization account for production work. Platform writes record immutable platform history; local admins can see developer changes to their own organization in Security History. Organization deletion/suspension and browser-based developer-account provisioning are outside this slice.

Back up SQLite and run `init-db` before restarting to add the separate developer accounts and platform history tables. No existing organization account is automatically promoted.


## Tablet Shop Floor mode

Operators open **Shop Floor** in the header or `/shop-floor`. The dedicated touch view uses 72-pixel controls, 80-pixel completion buttons, large text and spaced job cards. Scan a traveler using a keyboard-mode barcode scanner (Enter suffix), or tap Open job. The queue retains HOT ranking and shows active tickets, including held work; accepted/cancelled tickets remain accessible by scanning. Lists paginate in groups of 50. Tap the scan field before scanning; camera scanning is not implemented.

Batch travelers show the next operation, its instructions and the job instructions. Serial-ticket covers require selecting/scanning an individual unit before completion. **Complete operation** opens a read-only confirmation page showing PN, revision, batch quantity or serial and operation. **Confirm completion** submits to the existing guarded completion endpoint and returns to the touch view. Duplicate taps are disabled while saving; server version/order checks reject repeats and stale confirmations even without JavaScript. No work is queued offline. Reopen the live traveler if a network failure leaves the save outcome unclear.

Drawing/DXF buttons retain existing tenant/file audit behavior. Inspection, rework, printing and full history remain available through **Full traveler / history / rework** in the standard view. This slice does not replace sign-in with a custom PIN keypad. It requires testing with the actual tablet, gloves, stylus and scanner; larger targets do not guarantee glove detection.


## Stations, assignments and TV boards

1. An organization admin opens **Admin → Stations** to create named stations (for example Laser 1 or Assembly). Stations can be renamed or deactivated with a reason. A station referenced by an open, noncancelled ticket cannot be deactivated until the work is completed/cancelled or its unfinished operations reassigned. Completed assignments stay in history.
2. The planner creates a ticket, opens **Assign stations / operators & release**, assigns an active station to every route operation, and optionally chooses an active operator. Save each operation, then **Release ticket** with a reason. New tickets are planning-only until release; direct batch/unit completion requests are rejected too.
3. Assigned operator is scheduling guidance. Any authorized operator in the organization can cover. Each original-route completion atomically stores an immutable station-name/operator snapshot, the actual user and time, alongside its production record and event. Assignment changes are versioned and audited, invalidating stale operator confirmations. For serial work, an operation can be reassigned for remaining units; completed units retain their snapshots. Original production contributors remain disqualified from inspecting their own work.
4. Open **TV boards** to choose the whole-shop queue or a station board. Station rows represent a ticket’s routing operation, with unit counts ready now, upcoming, awaiting final inspection, held or not released. A serial ticket can appear in several station queues at once. Final-inspection waits/holds are attributed to the last production station; this is queue attribution, not a claim about physical material location. Rework uses the existing documented repair workflow, not a separately assigned station route.
5. On a shared TV, use a dedicated account with only the **display** role. Admin → User management can create one. Display accounts land on `/tv`, can read only their organization’s TV views/data, and cannot access travelers, documents, administration or production actions. Do not combine display with other roles. Developer and local-admin roles do not automatically turn into display accounts.

TV pages refresh every 15 seconds, rotate pages every 12 seconds, and fit their page size to screen height. HOT order is preserved; held work remains in a separate panel. Completed/cancelled tickets leave the queue. The last successful update remains visible; failed, offline or expired-session refreshes show a prominent NOT LIVE/STALE warning. JavaScript is required. Browser full-screen mode is available, but kiosk startup, physical TV provisioning and network deployment are not configured by this feature.

Back up SQLite and run `init-db` before restart. Existing tickets remain executable under their original workflow and appear as unassigned where no station is known; no historical assignment is invented. Assign remaining operations to include them on station TVs. Only newly created tickets require the explicit station-assignment/release step. Existing workflow fixtures cover this legacy compatibility; dispatch tests use real assignment/release endpoints for new jobs.

## Organization branding

Local organization admins open **Admin → Organization management → Branding** to set an optional display name, primary/accent colors and PNG/JPEG logo. **Preview changes** renders an unsaved preview, including app header and TV/print identity samples; **Save branding** applies it, and **Reset to defaults** removes the logo/custom display name and restores the default colors. Saving/resetting requires a reason, checks the current version and records before/after values and logo hashes in Security history. The organization profile name and sign-in code are unchanged; an empty display name follows the profile name.

Logos are limited to 2 MB and 2048 × 2048 pixels, decoded as still PNG/JPEG, resized within 800 × 400 and normalized to PNG without original metadata. SVG and animated images are not accepted. Stored logos are tenant-authenticated, including read-only display access, and included in SQLite backups. The preview is not persisted; its normalized logo travels in the admin form and is validated again on save. Black/white foreground is selected automatically for brand backgrounds. HOT, held, stale-state colors and barcode rendering remain fixed.

Branding appears on authenticated app/Shop Floor headers, station/whole-shop TV headers, and batch/serial printed traveler identities. Reload open pages after saving; existing paper does not change. Print identities use black text on white and a bounded logo, leaving the barcode separate. The shared login and separate developer portal remain generic; organization-specific public login URLs and configurable layouts are not part of this slice. Drawing PDFs and DXFs are never restyled. Physical printer/logo/barcode readability still requires shop testing.

Before upgrading, install `requirements.txt` (adds pinned Pillow), stop the app, back up SQLite and run `init-db`; restart afterward. This adds the organization branding table without modifying existing production records. Keep image decoding dependencies maintained; the implementation follows [Pillow's image-loading guidance](https://pillow.readthedocs.io/en/stable/_modules/PIL/Image.html).

## Document storage and retention previews

Organization admins open **Admin → Storage & retention** to see uploaded PDF/DXF content bytes, files without matching jobs, external link counts, duplicate-byte opportunities and retention eligibility. Choose separate PDF and DXF defaults: indefinitely, 365/1095/2555 days, or a custom 1–36500 days. A configurable 7–365 day grace period follows expiry (default 30). Existing files default to indefinite retention. Preview does not save; saving requires a reason and a current version, with atomic before/after security-history entries. Per-revision PDF and DXF permanent-keep controls have their own audited versions.

This release **does not delete files**. It also does not physically deduplicate files, quarantine them, recover deleted objects or run a purge schedule. The future purge worker must recheck eligibility at deletion time, retain metadata/audit evidence, and implement a recoverable grace workflow before it is enabled. The preview's duplicate estimate compares checksum/type/length within one organization; it is not reclaimed or billable storage. Totals exclude logos, database overhead and backups.

Active or held matching jobs protect documents, including exact PN/revision matches even if an old ticket lacks a drawing association. Cancelled jobs are closed unless still marked held (conservatively protected). Accepted jobs require final acceptance evidence; nonaccepted serial units prevent treating an accepted parent as safely closed. Retention starts at the later of the file's upload or latest matching job closure. Unused files age from upload. Missing or invalid timestamps/closure evidence require review. New matching jobs protect the files again. Durations are elapsed UTC days, not regulatory defaults or calendar-year anniversaries. External URL destinations and backup retention remain separate.

Back up the database and run `init-db` before restarting to add policy/control tables. No file bytes, production records or existing immutable-file protections are altered. This first slice operates on current SQLite storage; migrating it to Supabase Storage and implementing tenant-scoped deduplication/purging remains future work.

### Bulk parts-library onboarding

Planners and organization admins can open **Parts & drawings → Import parts & drawings** (also linked from Admin). Download the UTF-8 CSV template with exact headers `pn,revision,description,drawing_file,dxf_file`, then select the mapped PDF/DXF files together. Filenames match exactly; no filename guessing, directory/ZIP imports or external-link imports are performed. Each new revision needs a PDF; DXF is optional. For an existing revision, a blank description means retain its current description, and a DXF-only row can add its first DXF.

Preview validates the entire batch before catalog changes. Duplicate PN/revision rows, missing/unmapped files, different existing descriptions and differing immutable file content block the batch; correct and re-upload. Identical files are skipped. Confirmation rechecks the library under a write lock and commits catalog files, per-file history and the batch audit together. A changed library requires a fresh preview. Repeated confirmation is idempotent; re-uploading an already imported batch skips identical files. Existing tickets are not automatically retargeted.

Limits: 200 rows, 256 KB CSV, 50 MB total file content, 10 MB per PDF and 20 MB per DXF (51 MB multipart request limit). Split large libraries into batches. PDF validation checks the header; DXF validation checks extension/nonempty content, not geometry or machine suitability. Optional permanent keep applies only to newly added files, with audit events; otherwise organization retention defaults apply. Existing file protection is preserved.

Previews are private to the uploading user and organization, expire after one hour, and only one pending preview per person/organization is retained. Confirmation releases staged upload bytes; cancellation removes the preview. Expired previews are removed on the next valid preview for that organization. Run `.venv/bin/python -m flask --app productionrunner clear-expired-imports` regularly to clean abandoned previews even when no subsequent import occurs (schedule this during deployment; no scheduler is installed automatically). This removes temporary staging records only, not catalog files or immutable audit history. SQLite backups may contain staged content until their separate backup retention expires. Back up the database and run `init-db` before restarting an existing installation for the additive `part_imports` table.


### Packing, ERP checkpoints and physical departure

Production acceptance is separate from delivery closure. Open **Packing & dispatch** or a ticket's delivery panel to record accepted batches by quantity or independent units by exact serial traveler. Only accepted material can be packed; only packed, undeparted material can leave. Legacy serial-inventory tickets remain quantity-based batches. Operators, planners and admins can record physical packing/departure with notes; departures require a destination, delivery/transfer/pickup reference and explicit physical-departure confirmation. Times are recording times in UTC. Partial departures leave the ticket open until its entire requested quantity has departed. Production inspection state and evidence are never rewritten.

Planners/admins can add up to 20 named manual business-system checkpoints per ticket, required before packing or departure, before that stage begins. They can record completion with external transaction evidence after the entire ticket has passed production inspection. These are whole-ticket gates, not per-shipment ERP transactions. No SAP/ERP API is called. Requirements and completion evidence are immutable; checkpoint corrections and waivers require a future audited workflow. Customer return receipt/disposition is described below. Without whole-ticket gates, accepted serial units can ship while held siblings remain segregated. A ticket with any packing/departure evidence cannot be cancelled using the existing cancellation control.

The new open/closed delivery queue and ticket delivery status retain visibility after manufacturing. The whole-shop TV includes accepted units awaiting packing/departure and removes only fully departed jobs; station TVs retain their manufacturing-route meaning. Dedicated packing-station TV assignment is not yet implemented. Drawing retention now protects accepted-but-undeparted jobs and ages from full delivery closure (with production acceptance evidence) or cancellation, whichever applies. Existing accepted tickets have no inferred shipments and appear awaiting packing; review their actual physical status before recording anything. No purge is enabled.

Back up and run `init-db` before restart for additive delivery tables. All movement/checkpoint evidence is tenant-scoped and immutable, writes recheck role access under a lock, reject stale versions and commit with audit history. The migration preserves all existing production and file records.

Request-source intake and standard/custom document readiness are now implemented as described below. Organization workflow defaults now supply per-ticket checkpoint snapshots as described below. ERP transactions remain manually recorded; automated integrations remain future work.

### Request intake and drawing preparation

Open **Requests → Receive request** to record manual, PO, ERP (including SAP), email, Smartsheet or other requests. Capture the source reference (required except manual), requester, destination, required date, one PN/revision, quantity and work requirements. This is manual intake, not an integration or attachment import from those systems. A request is separate from a production ticket and remains in preparation until documents are reviewed.

Standard items use an exact existing catalog PN/revision; its PDF or external HTTPS drawing is required, and DXF is optional. External drawing approval requires an explicit acknowledgment that the host can change its content. Custom items require an uploaded PDF **and** DXF at that exact revision. Create drawings in external engineering/CAD tools, then upload them through Parts & drawings or bulk import. The app does not create drawings, validate CAD geometry, or certify engineering release. Planner/admin approval is a documented readiness review, separate from independent product inspection.

Approval records the actual approver, time, reason, part reference, PDF/DXF checksums and external URL where applicable. Changing request fields clears approval; explicit Reopen preparation also revokes it. Adding a previously absent DXF after approval requires reopening/reapproval before conversion. Open preparing/approved requests protect matching files from retention eligibility. Planners convert approved requests into one ticket, selecting routing/tracking/serials while PN/revision/quantity are enforced from the approved request. Source details and approval remain linked through delivery. Ticket creation does not release production; normal station assignment and planner release still apply. Admins may receive/review requests but need the planner role to create tickets, preserving existing role policy.

Conversion is atomic and version-checked with request/ticket audit history; repeated or concurrent conversion cannot duplicate a job. Converted and cancelled requests are immutable. Cancellation before conversion does not cancel unrelated tickets; post-conversion cancellation uses existing ticket rules. Every new JobRunner now requires an approved production request. Direct creation is blocked; old creation links open the request form. Existing tickets are not backfilled with guessed requests. Request templates/automated source connectors, formal engineering approval roles, and request split/merge remain future phases. Organization-wide ERP gate defaults are described below.

Back up and run `init-db` before restarting for the additive intake tables. No existing production, delivery or document rows are changed by the schema upgrade.


### Organization workflow defaults

Organization admins open **Admin → Manage workflow defaults** to configure named manual checkpoints before packing/departure. Preview is unsaved; Approved-request intake is always required; ERP and no-ERP examples configure optional checkpoints. The ERP example adds production confirmation before packing and a delivery/transfer reference before departure. Adapt these to the customer's actual process; they are not a universal SAP transaction sequence. A reason is required to save; updates recheck admin access, reject stale versions and audit before/after settings atomically.

New tickets show the current policy and capture an immutable snapshot with its version. Checkpoints are copied to the existing delivery-gate tables in the same transaction as ticket creation. Subsequent changes affect only future tickets. Ticket creation rejects forms opened against an older policy, including direct submissions that omit the policy version once defaults have been configured. Existing tickets are not backfilled or changed. Approved production requests are mandatory for all new jobs, including repairs, regardless of stored legacy workflow settings. No ERP checkpoints are inferred when defaults are unconfigured. Custom intake still requires PDF/DXF readiness review in every configuration.

At most 20 distinct checkpoint names (120 characters each) can be configured. Empty lists mean no additional ERP gates; inspection, physical packing and departure confirmations remain mandatory. Production-lot jobs can record ERP checkpoint evidence for selected accepted lots, allowing partial delivery while other lots continue. Whole-batch and ordinary serial jobs retain their whole-ticket checkpoint behavior. These records do not execute ERP transactions or automatically communicate with SAP. Planners/admins may still add ticket-specific requirements before the corresponding stage starts, within the total 20-checkpoint limit. Checkpoint waivers/corrections remain future audited workflows. Customer return receipt/disposition is described below.

Back up and run `init-db` before restart to add `workflow_defaults` and `ticket_workflow`. Existing configuration starts unchanged; no example policy is automatically enabled. No cloud deployment or migration is included.


### Packing and departure corrections

On a ticket’s **Packing and departure history**, planners/admins can open **Correct this entry** for the newest unreversed movement. Reversals require a reason and explicit confirmation, apply to the entire original quantity/serial selection, and preserve the original record. Reverse later movements first, then enter the corrected physical action. This conservative ordering applies across the whole ticket, including unrelated serials. A reversal is a correction of a recording mistake, not a customer return, ERP reversal, or checkpoint waiver.

Active totals, serial selections, delivery queues and whole-shop TV boards exclude reversed entries. Reversing final departure reopens delivery and protects matching documents from retention again; production acceptance remains unchanged. Repacking and redispatching the same serial is supported. Original unit links remain immutable; an additive movement-link table supports repeat cycles without rewriting historical data. Checkpoint requirements cannot be added retroactively after a stage has ever started, even if its movements are reversed.

Correction evidence records the original movement, actual actor, UTC time and reason, with ticket and per-unit audit events. Version checks, transactional access revalidation and newest-entry checks prevent duplicate/concurrent/conflicting corrections. Existing databases require the usual backed-up `flask --app productionrunner init-db` upgrade before restarting; no original evidence is modified or backfilled.


### Customer returns: receipt and disposition

Open **Packing & dispatch → Customer returns / material on hold**, or use a ticket's **Customer returns** link. Operators, planners and admins can receive against a specific unreversed departure, recording a return/RMA reference, observed condition/reason, physical hold location, quantity or exact shipped serials, and explicit receipt/segregation confirmation. Return totals cannot exceed that departure; serials must belong to it and cannot be received twice. Receipt records actual actor/time and immutable ticket/per-unit history. Returns never erase a shipment or rewrite the original inspection result.

Planners/admins record one immutable disposition decision per receipt: repair required, replacement required, scrap authorized, or further review required, with supporting notes and next action. **A decision is not physical execution or closure.** Reviewed material remains on hold until a linked repair job is authorized (see below). Replacement ticket linkage, scrap execution, return corrections and disposition revisions are follow-on work. Repair execution and closure are available through linked jobs. Returned goods cannot be repacked or redispatched through the original outbound ticket; use a linked repair job for repaired goods; the original delivery queue and TV continue to describe outbound fulfillment. This first slice does not implement repeat return cycles or automatically issue credits, create RMAs in ERP, or perform ERP transactions.

A departure with return evidence cannot be reversed as a recording correction. Matching drawings/DXF files stay protected by returned material until repair closure; a disposition decision alone does not remove that protection. Existing received/inspection/shipment evidence is preserved. Role/tenant checks, CSRF, ticket versions, transaction locking and audit rollback apply to receipts and dispositions. Back up the database and run `flask --app productionrunner init-db` before restarting the updated app; schema additions preserve all existing tables and rows.


### Linked repair jobs and return closure

For a **Repair required** disposition, a planner opens **Plan linked repair job**. One repair job is created per return receipt, with the exact original PN/revision, returned quantity and serials. Original linked drawings/DXF are reused; for an older unlinked ticket the exact catalog PN/revision is used after explicit planner review. A drawing is required. The planner supplies repair routing, measurable acceptance criteria and authorization reason. The new job starts unreleased and requires normal station assignment, optional operator assignment, release, production, independent inspection, packing and physical departure. Serialized repairs receive new traveler IDs with immutable tenant-scoped mappings to the original units; original inspection and shipment evidence remains unchanged.

Current organization workflow defaults are snapshotted onto the repair job. Select a new approved production request matching its PN, revision, quantity and drawing; the repair path does not waive intake or ERP checkpoints. The request is atomically linked to the repair job. Changing the policy requires reloading the repair form. Repair forms cannot alter the return’s quantity or identities. Linked repair jobs cannot be cancelled in this slice; replacing/replanning a repair link is future audited work.

After **all** repair units pass inspection and depart, a planner/admin can confirm closure with evidence on the original return page. Partial departures keep the return open. The queue separates open and closed returns. Reversing a repair departure after closure atomically reopens its return, including original-unit and repair-unit audit events, and restores document protection. Reclosing requires completing departure again. Closed-return retention ages from the later of repair completion, return closure and other document-use evidence; open repairs, returns and other active work continue to protect the files. Closure never edits original production results. Customer returns of a repaired shipment are separately recorded against that repair job.

Back up and run `flask --app productionrunner init-db` before restarting. All additions preserve existing tables and evidence. Replacement execution, confirmed scrap disposal and return/disposition corrections remain separate follow-on slices.

### Station work sessions and admin time reports

Operators open **Station work controls** from Shop Floor, a batch job or individual serial traveler. **Start** begins setup, attended production or unattended machine time at the assigned active station. **Pause** records a selected reason and frees that station for another job; **Resume** records the actual resuming operator, including authorized coverage. **Stop** records why the session ended, releases the station and leaves the operation unfinished. **Finish operation** requires an active session owned by the current operator, whole-batch quantity (or one serial unit) and explicit completion confirmation. It atomically ends timing and executes the existing production completion/dispatch logic. Partial batch completion is not introduced by the timing controls. Stop/start a new session to change work mode.

Only actively running work reserves a station. Paused jobs remain available to resume, but resuming rechecks that the station and attended operator are free. An operator can run multiple **unattended machine** sessions at different stations but only one **attended** setup/production session at a time; pauses do not count as labor. Any operator who started or resumed work is a production contributor and cannot perform that batch/unit’s inspection or later reinspection, even if someone else finished it. Active sessions block reassignment and cancellation until stopped. New starts mark the traveler in progress; paused/stopped work remains unfinished. Linked return repair jobs use these same controls. Existing single-action inspection-rework cases do not yet have station timing; do not interpret their absence as zero rework labor.

Admins open **Reports & station timing → Timing controls & reasons** to require sessions for unfinished operations and add shop-specific interruption reasons. Requiring timing is **off by default** for compatibility with existing travelers. Once an operation has any session, timing cannot be bypassed using its older completion button even if the policy is disabled. Required timing also requires a station assignment. Existing historical completions are never backfilled with invented durations. Standard interruption reasons remain available; new reason labels supplement them, with policy/reason changes audited.

The **Station time report** filters by UTC date range (maximum 366 days), station and actual recorded operator. It clips intervals at date boundaries, separates setup/attended production/unattended machine/paused minutes, compares stations, groups pause minutes and stop counts by reason, and drills down to original sessions/jobs. HOT priority is snapshotted when each session starts. CSV exports contain the interval detail and neutralize spreadsheet formula prefixes. Live intervals are clearly marked and grow until stopped/paused. Stop counts are occurrences, not duration: gaps after Stop, unlogged work, scheduled capacity, payroll, produced quantities, machine telemetry, and planned-versus-actual estimates are not inferred. Operation completion quantities should not be summed across route steps as production output. Queue-wait, first-pass yield and other quality/production reports remain subsequent work.

Admins can stop an abandoned session without completing production, then correct effective event timestamps with a reason. Original timestamps, identities, actions and all corrections remain immutable and visible. Corrections affect reports only; they cannot create, undo or rewrite production completion/inspection. They reject future times, times before ticket creation, reversed chronology, stale corrections, station reservation overlap and overlapping attended labor. Backdating does not certify work actually happened; the admin is responsible for the evidence in the correction reason. Pauses are attributed to the person who recorded them, not an attribution of fault.

Back up and run `flask --app productionrunner init-db` before restarting. The schema additions preserve existing records and files. No background timer or browser heartbeat is required; server-side events provide the clock boundaries, so closing a browser does not silently stop work.

### Readable JobRunner IDs

New production and return-repair tickets use `JR-YYYYMMDDSEQ`, for example
`JR-20261027001`. The date is the ticket creation date in UTC. The deployment-wide
sequence resets each UTC day, starts at `001`, and expands beyond three digits
when needed (`1000`, etc.). Organizations share the numbering sequence; IDs are
labels, never authorization credentials. Allocation and ticket creation commit
atomically, including concurrent planner requests. Failed transactions do not
consume a number. Existing ticket IDs and their links/barcodes remain unchanged;
existing IDs are reserved to avoid collisions. Independent serial-unit travelers
retain their `JR-U-` IDs and link to the readable parent JobRunner ID.

### Planner-defined outside processing

Before releasing a new job, include vendor work as a routing line (for example
`Powder coat | Apply finish per drawing`). Open **Outside processing** from the
job or Routing assignments and configure that line with the vendor, service,
work instructions, return inspection requirements, expected return date (UTC),
and optional PO/reference. Internal operations require stations; vendor operations
require an outside plan instead. Plans can be edited or changed back to internal
before release and are locked afterwards.

Planners, admins and operators may record physical sends and receipts, including
partial quantities and exact serial numbers. Prior routing operations must be
complete before sending. Each serial can be sent once per outside operation;
receipts must match an outstanding shipment. Receipt notes capture shipping
references, condition and discrepancies. Send/receive records and inspection
records are immutable, actor-attributed, tenant-scoped and audited atomically.
Custody handlers and production contributors cannot independently inspect their
own work. An inspector records acceptance criteria evidence for each receipt;
failed receipts stay blocked, with append-only reinspection evidence permitted.

An accepted receipt advances its serial units individually. A batch advances
only when its entire quantity has returned and passed inspection. Normal station
completion and timing cannot bypass a vendor step. Outside completion attribution
uses the sending user as custody owner; the actual accepting inspector is separately
recorded in the outside ledger and audit history. Final production inspection and
customer packing/departure controls still apply. Sending to a vendor never writes
a customer departure. Jobs with custody evidence cannot be cancelled.

The planner queue, job/serial views and floor TV show vendor custody, expected
return dates, overdue returns and inspection holds. The outside ledger shows
calendar days from sending until the final physical receipt (or elapsed days while
outstanding), separate from internal labor. This is shipment turnaround, not
inspection acceptance time or a supplier performance report.

Initial scope: configure before release, one vendor per routing step, receive and
inspect each receipt as a whole. For mixed inspection outcomes, record separate
physical receipt groups before inspecting them. Vendor reshipment/rework loops,
scrap/shortage disposition, custody corrections, vendor directory/PO integration,
and aggregate supplier performance reports are follow-up work. Missing quantities
stay outstanding; never record a fictitious receipt to close a shortage.

### One planner entry point

Start with **New production request**, select an existing standard part or prepare
a custom drawing package, and approve document readiness. The approved request
provides **Create JobRunner from approved request**; its PN, revision, quantity
and drawing carry forward. Define routing, assign internal stations or outside
processing, then release. The backend requires an approved, current, tenant-owned
request and links it atomically to exactly one ticket. This also applies to new
repair JobRunners. Admin workflow settings cannot disable the request requirement,
including old saved settings that previously permitted direct creation. Existing
tickets, request links and immutable workflow snapshots remain unchanged.

Outside processing can now be planned directly on **New production request**
(or **Edit request**). Select the outside-work checkbox and enter one vendor/service
plan, expected return date, work instructions, return inspection requirements and
optional PO/reference. Changing or removing this plan invalidates request approval
and is recorded in request history. When creating a production or repair JobRunner,
include the vendor operation in the route and specify its step number. The server
requires that mapping and copies the approved plan atomically; it cannot silently
omit vendor work. Existing requests without a plan retain their previous behavior.
Additional vendor steps can still be configured on the unreleased JobRunner.

Every ticket in the production queue now has an **Outside processing** link,
regardless of whether a vendor plan exists. Ticket views also have a prominent
Outside processing section. Existing released tickets remain viewable, but their
routing plans cannot be rewritten after release.


### Remote TV pairing

Dedicated TV browsers can open `/tv/setup` and be approved from **Admin → TV devices** using a temporary code. Admins assign the board, manage its layout, request a page reload and revoke device access. Pairing is browser-bound, single-use and display-only. See [TV pairing and Raspberry Pi maintenance](docs/tv-device-pairing.md) for installation and acceptance checks. Apply the additive TV device migration before deploying this version.


### Ship-together defaults and existing lot consolidation

Ship all together now defaults to a single whole-batch traveler. Production lots require an explicit size; no hidden 50-piece fallback remains. A guarded planner/admin action consolidates compatible ship-together lots at the same route position into the main JobRunner. Original lot allocations, completions and timing records remain intact and read-only. Active workflow queries use `active_serial_units`; historical quantity reports retain source completions and exclude carried-forward batch operations from duplicate throughput. Independent inspection considers all original contributors. Staged delivery, holds, downstream records, divergent progress and open sessions block consolidation. Apply the additive lot-batch migration before deployment; perform data consolidation only after the updated app is live.

### Inspection policy for smaller shops

Organization Admin → Inspection policy defaults to Independent inspection. Small-shop mode lets an authorized Inspector-role user inspect their own production or repair work, with explicit acknowledgement and an audit identifying the inspector, contributors, policy, results and evidence. Admin alone does not grant inspection permission. Job/part requirements for independent inspection override this setting. First-piece and vendor-return inspection retain their separate controls.

Open **Inspect job** from an awaiting-inspection traveler. Tap Pass or Fail for each planned check, confirm the traveler quantity, and choose Accept or Hold. Holds use a predefined reason; notes are optional. Routine checks require no typing. Only an explicit recorded-measurement requirement displays numeric value fields and unit choices. Generic dimensional/tolerance checks still require verification but do not force written results. Record every measurement required by the drawing/plan; additional numeric rows are available. Existing check-sheet evidence remains supported for older forms. Split partial quantities before inspection. Policy changes never accept waiting jobs automatically.

The exact original built-in inspection template (key inspection, version 0) used generic independence wording. Its policy wording now follows the organization policy without changing the saved plan; the accountability event records that legacy-template interpretation. Custom criteria and explicit independent-inspection flags remain strict.

### Tablet packing

Open **Pack job** from an accepted operator traveler, or **Pack available pieces** from Packing & dispatch. Batch quantity starts at the accepted/unpacked balance; use − / +, All, or the numeric keypad for a partial quantity. Lot/serial jobs select exact accepted travelers; split lots before partial-lot packing. Tap Ready or Problem for each packing check, confirm physical packing, then Confirm packed. Notes are optional. Problems block packing; contact the planner/admin through Messages. The actor, quantity and checks are recorded. Job Plan criteria, active station, ERP checkpoints, tenant isolation and stale/duplicate submission guards remain enforced. Packing does not create a shipping label or record departure; use Boxes & labels or the departure screen for those actions.

### Tablet physical departure

From packing or delivery, choose **Record physical departure**. Set the packed quantity with − / + / All, or select exact packed travelers. Choose Carrier shipment, Internal transfer or Customer pickup. Use an active organization destination (the shipping plan’s destination is preselected), or confirm the request destination/enter another recipient. Scan or enter the actual shipment/transfer/pickup reference; the app does not invent one or substitute a production order number. Tap Ready for each verified check and confirm that the goods have physically left. Notes are optional; actor, quantity, destination/address, reference and checks are retained. Problems, missing ERP approvals and over/duplicate departures remain blocked. Jobs with shipping boxes use the shipping manifest, preserving labels and shipment safeguards.

### Fast path: planner to shipping

1. Planner: reuse an approved part plan or Run this job again; enter quantity, dates and this order’s ERP references. Review exceptions, then Save & continue to release.
2. Release: one combined review and Approve & release to floor; save a reusable template if needed.
3. Operator: Today → traveler → Start → Finish. The traveler quantity is shown directly; one physical-completion confirmation replaces the one-option quantity dropdown. Split a partial lot before finishing it.
4. Inspector: tap checks, confirm quantity, Accept or Hold. Accepted travelers offer Pack job.
5. Packer: choose quantity/travelers, verify checks, Confirm packed. Notes are optional.
6. Shipping: for unboxed goods, use Record physical departure. For shipping boxes, complete the manifest and get labels from the planner; ready manifests now use per-job Ready/Problem checks and one physical-departure confirmation. Destination, carrier and reference carry forward from the label packet. Notes are optional; required labels, Job Plan checks, ERP approvals and quantity guards still apply.

Keep exception handling, correction history and detailed audit views available without putting them in the routine operator path. Required physical measurements, real shipping references and authorization checks are not skipped for speed.

### Correct an unstarted batch quantity

Planners/admins can open a traveler → **Edit quantity**, enter the corrected amount, choose a reason, confirm the production-request/ERP quantity, and save. This is limited to untouched whole-batch jobs: execution history, serial/lot travelers, staged shipments, repair receipts or confirmed business checkpoints block the shortcut. The traveler version changes and both traveler and source request receive a before/after audit entry. The original approved request and release evidence stay immutable; the request page identifies the current traveler quantity. Reprint paper travelers after saving. ERP records are not changed by ProductionRunner.

### Ship from stock

On New production request choose **Ship from stock**. Select a catalog PN/revision, quantity, source/ERP order reference, destination and optional required date/pick station. Confirm the quantity is available as approved stock. This creates a stock traveler and source request without production operations, production inspection records or manufactured-piece totals. The planner confirms availability externally; this first version does not reserve or deduct ERP inventory.

Operators use **Stock picks** on the shop screen, verify identity/revision, count and approved undamaged condition, then **Confirm pick → Pack**. Unverified stock cannot be packed. Discrepancies require planner review; do not confirm held or unapproved goods. Pick verification records the actual actor and quantity. The existing packing, partial departure, box/label and manifest safeguards apply. This first version uses whole-batch stock picks; separately plan multiple stock runs when needed. Stock orders do not inherit manufacturing-release requirements; required shipping business checkpoints can be added before their stage starts.

TV boards show the source reference beside the traveler ID, and destination separately as **To**. Unpicked stock is labeled Stock pick verification; choosing a pick station also puts it on that station’s TV. Source references are identifiers, not shipping addresses.

### Production and shipping quantities

Admin → Pieces produced & shipped compares final accepted production and physical departures by PN/revision for the same UTC date range and part filter. Shipped totals split production orders from inventory orders; inventory picks are never counted as newly produced parts. Shipping uses active departure ledger quantities once per departure (including partial batches, lots, and manifests), excludes reversed records and packing/vendor transfers, and includes destination, shipment reference, actor, and departure ID in detail/CSV. Historical totals reflect subsequent reversals; this is not an as-of inventory balance or returns report. Choose the shipped measure to export shipment evidence.

### Planner job template library

`/job-templates` gives organization planners/admins a searchable list of the latest approved plan per active catalog part revision. Use template opens New Request with that PN/revision selected so the existing approved-template loader supplies the plan. Inactive/stale template dependencies disable reuse; withdrawn templates and archived parts are excluded. Quantity, dates and ERP references belong to the new request. Navigation, Requests and New Request link to the library; approval and release checks remain in effect.

Requests (`/requests`) supports search, stage/source/item-type filters and newest-first, oldest-first, required-date, PN and stage sorting in both open and all views. GET controls retain the selected view; tabs retain filters, and Reset clears filters within the view. Tenant and role boundaries remain unchanged.

### Whole-shop TV outside-vendor strip

The whole-shop TV keeps jobs whose remaining quantity is entirely at outside vendors out of the main/pinned production cards. A compact rotating strip shows traveler, PN, source reference, HOT priority, vendor/service, outstanding quantity and expected return date, with overdue jobs highlighted by UTC date. Partial returns retain the outstanding vendor quantity in the strip and show inbound inspection in the main queue. Jobs with in-house work, holds or unreleased work remain visible; overall job counts still include vendor jobs. Station board behavior is unchanged. The strip uses send-minus-receive custody records, never inferred shipment status.

### New HOT job alerts

A HOT job emits an audited alert when released; an already released job emits one when changed from Normal to HOT. Rank edits do not emit duplicates. Whole-shop TVs see new arrivals; station views target the route stations captured at alert creation (unassigned jobs notify all station views). Operator/planner/admin screens show unacknowledged alerts from the last 24 hours. Acknowledgement records actor, time, alert and station scope without starting work; each station can acknowledge independently. Cleared HOT, cancelled and accepted jobs are excluded. TVs baseline on first connection and save their cursor in browser storage so refresh does not replay seen alerts. Notifications group multiple jobs, use a slow amber pulse, and respect reduced-motion preferences. Admin TV settings can allow the optional chime; each browser still needs Enable alert sound after opening/restarting. Sound is never required for the visual alert. Alerts poll every 10 seconds.

Packing, physical departure and manifest checklists support a bulk Mark all ready action. It selects only checklist Ready answers, preserves explicit Problems, and never selects the separate physical-action confirmation or submits the form. Server evidence and approval guards are unchanged. Shared operation verification defaults to choices rather than mandatory routine text; measurements/check-sheet/Other still require actual detail. Work queue and request-list closed rows are shaded and labeled only after full active-ledger departure, and reopen visually after a departure reversal. Request history is collapsed by default.

## Part finishes and variants

Admins configure finish/material/outside-process choices per drawing revision in Parts & drawings. Planners select a variant when requesting production or approved stock. See [Part variants](docs/part-variants.md) for workflow, snapshot behavior and first-version limits.

## Build plan presets

Use organization-managed process presets to start new part build templates with ordered operations, instructions, checks and station suggestions. See [Build plan presets](docs/build-plan-presets.md).

## Team results TV board

A read-only Metric Board shows accepted production, stock shipments and all shipments for five calendar periods. See [Metric Board](docs/metric-board.md) for definitions, time zones and paired-screen setup.

## Universal in-app drawings

Uploaded drawings open in the shared PDF viewer from the catalog, job pages, planning reviews and grouped packing. Closing preserves the current page and form entries. External references require an approved PDF upload for in-app viewing. DXF downloads remain explicit for machine use.
