# ProductionRunner architecture

Current overview updated December 6, 2026. The historical MVP notes below describe earlier stages and must not be used as the current deployment or capability specification.

## Current application

ProductionRunner is a server-rendered Flask application with progressive JavaScript enhancements for planning, station work, inspection, fulfillment, reporting, notifications and TV displays. Render hosts staging; Supabase provides PostgreSQL and private file storage. SQLite remains available for local evaluation and tests. The browser never receives database credentials.

Organizations own catalog revisions, versioned build plans, requests, job tickets, station assignments, travelers, production and shipment records. A request captures demand; a released job snapshots the plan. Build templates belong to the part catalog. Inventory fulfillment, partial production, outside processing, rework and organization inspection policies are supported workflows; a manufacturing acceptance is distinct from physical departure.

See [KISS refactoring review](kiss-refactoring.md) for the December 9 review, completed stock/packing extraction, and the next focused changes.

## Refactoring boundaries

- `job_progress.py` owns the shared current-quantity overview used by TV boards and the job-progress page. Its detailed operation breakdown is separate from the exclusive overview. `tv_progress.py` remains a compatibility import. Fulfillment totals remain in `fulfillment.progress`; historical report measures are not interchangeable with current work-in-progress counts.
- HTTP handlers currently combine authorization, validation, transactions and rendering in feature modules. Extract services gradually while preserving tenant filters, version checks and audit writes.
- Guided release uses one atomic server-side command with a signed review and an audit receipt for duplicate-submit recovery. Traditional endpoints share its approval, creation, ERP verification and release functions. Request and ticket readiness each have shared validation. No external network call occurs inside this release transaction.
- PostgreSQL uses a shared transaction advisory lock to preserve the pilot's serialized-write behavior. Scoped locking requires concurrency tests before migration.
- Messages, HOT alerts and connection checks currently poll independently. A unified event and notification service is planned, not implemented.

## Verification

CI runs the SQLite suite on Python 3.12 and 3.14, representative production/fulfillment workflows against disposable PostgreSQL, and a real HTTP Chromium check for admin TV navigation and live messages under the application's Content Security Policy. PostgreSQL test fixtures drop only a local database schema and explicitly require a database name ending in `_test`.

For local browser checks, install the CI-pinned Playwright package and Chromium, then run `PR_BROWSER_TESTS=1 python -m pytest tests/test_browser_foundation.py`. `PR_BROWSER_EXECUTABLE` can select an installed Chrome binary; `NODE_PATH` can point to an existing Playwright installation. These browser checks use disposable users and data, never staging credentials.

## Next refactoring slices

1. Establish a green baseline and keep real-header browser checks in CI.
2. Extend the shared quantity snapshot to remaining queues and Today without confusing current-stage quantities with historical production/reporting measures. Compare outputs on stock fulfillment, split/merged travelers, scrap replacement, rework and partial departures.
3. Atomic guided release is implemented. Extend its real-browser and concurrency regression coverage as future workflow integrations are added.
4. Extract shared readiness rules and progressively reuse forms, filters and touch checklists. Keep organization-specific policies explicit and versioned.
5. Consolidate event notifications, then optimize batch reads and introduce scoped PostgreSQL locks under concurrency tests.

Refactor incrementally on the feature branch. Do not rewrite historical audit records or merge without review. The operator acceptance goal is routine work without typing; the planner goal is a repeat-job flow under two minutes, to be measured with users rather than assumed from automated tests.

## Historical notes

The material below records implementation history. Statements about missing features, local-only deployment, fixed inspection policy and immutable part management may be superseded by current feature documentation and code.

---

# Historical MVP architecture (reference only)

## Product boundary

ProductionRunner manages a ticket for one part number and revision. A JobRunner is the physical identity and instruction traveler for that ticket's material. The traveler remains with the material; the live ticket is authoritative for status. Printing does not advance production or authorize release.

A planner establishes quantity, instructions, acceptance criteria and an ordered route. Operators record full-batch operation completion in batch mode; new serial tickets record completion for each unit. An independent inspector records evidence and pass/fail. Pass accepts the batch or unit; fail holds the batch or unit. No endpoint bypasses these transitions.

```mermaid
flowchart LR
    P[Planner: one PN + revision + route] --> T[Ticket / JobRunner identity]
    T --> L[Print traveler; attach to material]
    L --> S[Operator scans at station]
    S --> O[Complete next operation for whole batch]
    O -->|More operations| S
    O -->|All complete| I[Independent inspection]
    I -->|Pass| A[Accepted]
    I -->|Fail| H[Held; no release in MVP]
```

## Implementation and deployment boundary

```mermaid
flowchart LR
    Scanner[USB HID scanner] --> Browser[Authenticated browser]
    Browser -->|HTTP on loopback for evaluation| Flask[Flask application]
    Flask --> DB[(Local SQLite)]
    Flask --> SVG[Code 128 SVG]
    Browser --> Printer[Browser print / traveler]
```

Server-rendered HTML keeps the first workflow small and inspectable. Flask handles sessions, validation, rendering and role checks; python-barcode produces Code 128 SVG; SQLite stores durable records. No external service, AI API or ERP integration is required. This is a proposed evaluation stack, not an assumed PR v1.9 mandate.

For a future station network: browser clients on the shop-floor network reach a centrally managed HTTPS application service; only that service accesses its database. Use managed application processes, restricted database/storage access, individual identity, backups and monitoring. Do not share SQLite via a network filesystem or expose the Flask development server. Decide whether to migrate the database after confirming multi-station load and the approved stack.

## Domain model

| Entity | Responsibility |
|---|---|
| User | Global individual identity: unique username and password hash |
| Tenant / membership | Organization identity and per-user roles in that organization |
| Ticket | Tenant-owned; stable `JR-` identity, single PN/revision, quantity, tracking mode, serial inventory, instructions, state, version, creator/time |
| Operation | Ticket, unique sequence, instructions, completion actor/time |
| Inspection | One final outcome per ticket, inspector, result, evidence/time |
| Event | Ordered audit entry, ticket, actor, action, detail, UTC time |

New serial tickets normalize units, per-unit completions and per-unit inspections. The ticket’s JSON serial list is retained as its creation inventory; the application does not edit identities or route definitions after creation. Earlier tickets without unit records keep their original whole-batch semantics. Cross-ticket uniqueness and genealogy remain unresolved.

## State and consistency

`ready → in_progress → awaiting_inspection → accepted | held`. A one-step route moves directly from `ready` to `awaiting_inspection` on completion. Ticket creation and route insertion share one transaction. Operation and inspection writes acquire `BEGIN IMMEDIATE`, compare the submitted version to the current ticket version and commit their event in the same transaction. Duplicate/stale forms return HTTP 409; they do not create duplicate events. Operation sequence is checked server-side, not trusted from the form. Inspection checks every completed operation's actor. Held work can enter an admin-authorized rework case; it remains held until an independent passing reinspection. Accepted work is terminal.

Event updates/deletes are blocked by SQLite triggers. This is application audit history, not cryptographic tamper evidence: a database owner can alter schema or data. Retention and external audit export remain production work.

## Permission matrix

| Action | Planner | Operator | Inspector | Viewer | Admin |
|---|---|---|---|---|---|
| View/scan ticket and traveler | Yes | Yes | Yes | Yes | Yes |
| Create ticket/route | Yes | No | No | No | No |
| Request print/reprint | Yes | Yes | No | No | No |
| Complete next operation | No | Yes | No | No | No |
| Inspect completed batch | No | No | Yes, if independent | No | No |
| Directly bypass inspection / release hold | No | No | No | No | No |

Roles combine explicitly, but independence is based on actor identity. All authenticated users may view/print a traveler through the browser; the print-request action records intent, not a physical print guarantee. Admins manage tenant users and PINs, cancel nonaccepted tickets and authorize rework. Operators complete repairs; independent inspectors reinspect. Admin does not imply either execution role. Trusted local-host CLI provisioning remains available.

## Security and operating limits

Passwords are hashed with Werkzeug; accounts are never seeded. Signed HttpOnly/SameSite session cookies expire after eight hours. Forms use CSRF tokens; templates escape user text; CSP disallows external resources and framing. The session key is generated in ignored `instance/` with restrictive file mode, or supplied through `PR_SECRET_KEY`. Set `PR_HTTPS=1` only behind HTTPS to enable Secure cookies.

Local evaluation still lacks centralized identity/MFA, password reset/revocation, full user-management auditing, general session revocation, operational alerting and comprehensive backup/restore tooling. Add these before a networked pilot. No background processing, offline writes or ERP credentials are included. During connectivity loss, do not infer authorization from an old paper status.

## Sources used for implementation

- [Flask security guidance](https://flask.palletsprojects.com/en/stable/web-security/): session-cookie and CSRF considerations.
- [python-barcode supported formats](https://python-barcode.readthedocs.io/en/stable/supported-formats.html): Code 128 generation and checksum handling.
- [python-barcode writers](https://python-barcode.readthedocs.io/en/stable/writers.html): SVG sizing and quiet-zone options.

## Tenant isolation slice

Login requires organization slug, individual username and either a password or enrolled tenant PIN. The signed session stores the tenant ID only after membership verification; every request reloads membership and its roles. There is no implicit/default organization and no global role fallback. Switching organizations requires signing in again, rotating the CSRF token. An original pre-migration session cannot access protected routes.

Tickets, operations, inspections and events carry tenant IDs. Queue, ticket, scan, traveler, barcode, production, inspection and audit reads/writes are scoped to the current membership. Known IDs from another organization return 404 to authorized action roles, just like unknown IDs. Form/query tenant fields never select ownership. Composite foreign keys link child records to their tenant-owned ticket and actors to membership in that tenant. Revocation clears membership roles rather than deleting historical identity links. SQLite foreign keys are enabled on application and provisioning connections.

`migrate-tenancy` is an offline, explicit migration for the original MVP only. It makes a private, non-overwriting SQLite backup, rebuilds tables in one exclusive transaction, preserves legacy IDs/data, and checks foreign keys before commit. All old records go to the one explicitly named organization. It does not infer ownership or split previously mixed-company data. Stop writers before backup/migration and retain the prior application version for backup restoration.

Application tenant isolation does not restrict a trusted database/file administrator. Existing production authentication/hosting limitations still apply. Web account creation and all web/CLI membership changes are audited; original CLI add-user bootstrap provisioning remains a trusted host action.

## PIN credentials and authentication audit

`pin_credentials` is keyed by tenant membership and stores only a Werkzeug hash and credential version. A PIN-authenticated session records that version; reset/disable changes the version atomically with an append-only `auth_events` entry. Each request verifies the credential version and reloads the membership. Revoked memberships clear the browser session. Password sign-in remains available and is not revoked by PIN reset.

`set-pin` is trusted local-host administration with hidden, confirmed input and a required reason. It does not grant any role. CLI audit attribution is the local OS account, not an asserted web administrator. Security history is tenant-admin-only and shows the latest 200 entries. Successful and failed sign-ins for active memberships are recorded without submitted credentials; unknown/revoked identities are covered by throttling but do not create membership audit rows. Throttled attempts do not create repeated audit rows.

Persistent fixed windows limit failed account and source-address attempts across both credential methods, including after process restart. SQLite `BEGIN IMMEDIATE` serializes counter updates, credential verification and audit writes. This favors simple correctness for local evaluation; password hashing while holding the SQLite writer lock limits concurrency and must be revisited for production scale. Unknown identities use a dummy hash verification. Proxy headers are ignored. Shared-proxy throttling, offline attacks against short PIN hashes, shared-station session policy, recovery UX, comprehensive security monitoring and deployment hardening still require production review. PINs are not electronic-signature or regulatory compliance claims.

## Independent serial execution

New serial tickets create one `serial_units` row and stable `JR-U-` traveler ID per serial in the same transaction as ticket/route creation. A shared immutable route definition lives in `operations`; `unit_completions` records each unit/operation once. Composite foreign keys ensure units, route operations, inspections and audit links belong to the same tenant and ticket. `unit_inspections` allows one final result per unit. Inspector independence is evaluated against contributors to that unit, including dual-role users. Work on another unit is allowed under this provisional policy.

Each unit has its own workflow state and optimistic version. `BEGIN IMMEDIATE` plus the submitted unit version prevents duplicate/stale writes while allowing two units to advance without conflicting on the parent version. Ticket-wide completion/inspection endpoints reject tickets with unit records. Unit events are written into the existing immutable ticket event stream and associated through immutable `unit_event_links`, so both ticket and unit history remain available. Workflow writes, summary updates and audit links commit or roll back together.

Ticket state is a summary: any held unit → held; all accepted → accepted; all ready → ready; only awaiting-inspection/accepted units → awaiting_inspection; otherwise → in_progress. A held summary does not block work on other units. A held/accepted unit itself has no outgoing actions. Ticket pages show completed step counts per unit; scans resolve either the ticket overview or an individual unit. Parent printing produces a cover sheet; unit printing produces a quantity-one traveler. Neither paper nor ticket summary authorizes shipment.

`init-db` adds the serial tables/indexes without rewriting old tickets. Existing serial inventory continues whole-batch execution, including its original independence rule. No silent historical backfill or conversion is performed. This slice does not implement unit-specific route definitions, serial reassignment, split/merge, genealogy, multi-step rework routes, concessions, or global serial uniqueness. Physical unit traveler qualification remains outstanding.

## HOT queue priority

An optional `ticket_priorities` row references the owning tenant/ticket and stores rank and original HOT time. No row means normal. Queue sorting uses rank and timestamp ahead of the existing normal newest-first order, with ticket ID as a deterministic tie breaker. Planner/admin changes use the ticket transaction/version lock and append a `priority_changed` event; setting an unchanged value is a no-op. Unit progress/version is unaffected, but batch forms opened before a priority change must reload. Serial units display their parent’s current priority. Additive schema initialization preserves existing records.

## Part and drawing revisions

`part_revisions` is a tenant-scoped PN/revision library containing either immutable PDF bytes plus SHA-256 or an immutable external HTTPS URL. Metadata queries exclude the BLOB. `ticket_drawings` fixes one revision reference per ticket, inherited by its units; composite ownership foreign keys prevent cross-tenant references. `part_events` records attributed revision creation. Revision rows, ticket associations and library events reject updates/deletes through database triggers. No change/replace endpoint is exposed.

Ticket creation resolves a selected library ID within the current tenant and treats its PN/revision as authoritative. Manual entry matches only the exact PN/revision. Attachment and ticket audit writes share the creation transaction. Existing unmapped tickets require an explicit planner/admin matching action under the ticket version lock; adding a library entry alone does not alter an existing ticket. The read-only drawing panel never infers a new mapping.

Uploads are capped at 10 MB and stored transactionally in SQLite, avoiding orphan filesystem files and including drawing bytes in existing backup procedures. The new-part multipart endpoint allows a 31 MB envelope for a 10 MB PDF plus a 20 MB optional DXF; the separate DXF attachment endpoint allows 21 MB; other endpoints retain 64 KB request limits. PDF responses override the general CSP with a sandbox policy, retain no-store/nosniff headers, and use a sanitized download name. Signature/extension checks are not full PDF validation or malware scanning. HTTPS links reject credentials and malformed/unsafe schemes; links are displayed with a mutability notice before navigating externally and are never server-fetched. External file content cannot be frozen by saving its URL.

Formal document approval, supersession/withdrawal, revision correction, bulk import, CAD/image formats, antivirus scanning, external-system synchronization and production object storage remain out of scope. The part library is a reference catalog, not a released drawing authority.


## DXF production-file attachments

`part_dxf` stores one immutable file per tenant-owned part revision with original bytes, SHA-256, uploader and UTC time. Revision creation can add the file in the same transaction as its PDF/link and audit records. Existing revisions can receive their first DXF through a planner/admin-only POST. A unique key prevents competing uploads from replacing the first successful file; update/delete triggers preserve it. Existing ticket mappings resolve that same revision's DXF without copying or changing the drawing association.

CSRF-protected download POSTs authorize tenant membership, log `dxf_download_requested`, then send the exact bytes as an octet-stream attachment with a sanitized PN/revision filename, no-store/nosniff and sandbox headers. Download requests do not claim completed transfer, machine import or operation completion. The upload cap is 20 MB, with nonempty/extension checks only; opaque-byte storage preserves text and binary content without parsing or conversion. Laser integration, geometry/unit verification, executable toolpath generation and malware inspection are outside this feature.


## Admin controls

`membership_controls` stores optimistic edit versions and a separate session epoch per tenant/user. Role/access changes increment both; PIN changes increment the edit version and the existing PIN credential version. Login captures the epoch inside the authentication transaction; every request checks it before authorizing access. Revocation followed by restoration cannot revive an older session. Web changes require reasons and write immutable `auth_events` in the same transaction. `BEGIN IMMEDIATE` serializes last-admin checks and updates. Tenant admins can create new global usernames but cannot claim existing users or reset global passwords shared across organizations.

`ticket_cancellations` is an immutable sidecar preserving historical workflow states. Ticket/unit execution and rework writes check cancellation while holding the SQLite write lock. Queue and traveler views display cancellation; cancelled jobs sort last. This is a software recording gate, not a machine interlock.

`rework_cases` preserves the original inspection and records each repair round, authorization, instructions, criteria, production evidence and independent result. A partial unique index limits each batch/unit to one unresolved case. Versioned writes and ticket/unit audit events commit together. Inspection excludes all original and rework contributors for that batch/unit, across rounds. Pass updates the target state; serial summaries use the same aggregation as original inspection. Failure retains hold and permits another case. Final case evidence cannot be updated or deleted. The initial implementation is a single documented repair step, not a replacement routing engine.


## Organization profiles and admin navigation

`/admin` provides the central admin portal. `/admin/organization` reads the signed-in tenant and optional `organization_profiles` row. Tenant name remains in `tenants`; optional contact name/email, phone, address and optimistic edit version live in the additive profile table. Profile writes acquire a write lock, revalidate the acting admin’s membership/session epoch, check the submitted version, and commit name/profile changes with an immutable `organization_updated` security event. Ownership comes only from the authenticated tenant. Sign-in slug, organization creation and cross-tenant administration are confined to the separate developer portal; deletion is not exposed. Organization names on rendered travelers use the current display name, not a historical name snapshot.


## Developer administration boundary

`developer_accounts` is a distinct credential domain, not a membership role or a user flag. `/developer/login` establishes only developer identity/version in the session and clears any organization identity. Every developer request reads active status/version; mutation handlers recheck it after acquiring the write lock. Local user/PIN endpoints cannot address developer credentials even when numeric IDs coincide. Host-only CLI provisioning prevents local admins promoting themselves.

`platform_events` stores immutable actor/action/details and optional target tenant. It records global organization creation, profile edits and local admin assignment, atomically with the domain writes. Organization creation requires a new local admin identity in the same transaction; duplicate names/codes or audit failures roll back both. Local admin changes preserve other roles and share membership versions/epochs and last-admin protection with the local console. Profile changes share the same optimistic version with local admin edits. Platform history is global only to developers; organization Security History filters developer events by the authenticated tenant. No impersonation, tenant-data execution bypass, deletion or suspension is introduced.


## Dispatch and station boards

`stations` and `operation_assignments` are tenant-owned with composite ownership FKs. `ticket_dispatch` marks newly created tickets unreleased; absence is the explicit legacy compatibility path. Assignment and release mutations use the ticket version/write lock and revalidate planner/admin access. Release requires an active station on every operation. Station deactivation serializes against assignment/release and rejects references from open work. Assignments increment the ticket version and ready/in-progress serial-unit versions.

Both original-route completion endpoints enforce release before writes and append a `completion_assignments` snapshot in the same transaction as production and audit updates. Partial unique indexes distinguish one batch snapshot from one per-unit/operation snapshot. Snapshot updates/deletes are blocked; station renames or remaining-unit reassignments cannot rewrite historical attribution. Completed-operation assignment edits are rejected; partially completed serial operations can change for the remaining units.

`/tv/data` builds a tenant-filtered board under a consistent read transaction using bulk operation/unit/completion reads. Batch counts use quantity; serial counts follow each unit’s first incomplete operation. Future incomplete operations count as upcoming. Held units cannot count as ready; inspection-stage holds/waits are associated with the last operation’s station. A whole-shop row aggregates current stages once per ticket; station rows are per operation. Cancelled/accepted tickets are excluded.

The display role is exclusive in CLI/web provisioning and is restricted server-side to login/logout, static assets and TV selection/board/data endpoints. Local and developer admin flows cannot mix it with elevated roles. TV fetches retain normal session and tenant checks; client-side rendering uses textContent, no response HTML. A failed redirect/auth/network refresh leaves cached rows visibly marked not live, and a timer flags updates older than 30 seconds. No offline writes or anonymous public TV tokens are introduced.

## Current request delivery schedules and user help

The initial request form captures `together` or `staged` delivery intent beside order quantity. `delivery_schedule.py` validates ordered quantity/date rows and stores versioned `delivery_schedule_saved` events in the existing tenant-scoped intake event ledger. Drafts may have an unscheduled balance; approval and conversion require complete staged allocation. Request edits invalidate approval, and conversion copies the approved schedule to ticket events. No additional schedule table is required.

`shipment_targets.py` derives the next outstanding schedule row from actual active departure totals and each schedule's departure baseline. Reversals recalculate progress; packing or acceptance alone cannot advance the target. Remaining-schedule revisions require planner/admin authorization, ticket version checks, complete allocation of the still-owed quantity and an audit reason. Older single-target events remain supported only on jobs without a full delivery schedule. See [the current workflow and boundaries](staged-shipments.md).

Signed-in shop users can open `/help` from account navigation. Dedicated display accounts retain their TV-only restriction. The [documentation index](index.md) distinguishes current feature guides from historical requirements and deployment alternatives.
