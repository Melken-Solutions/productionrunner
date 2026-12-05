# Reusable part Job Plans

Each organization has one current manufacturing template per catalog part number, tied to its approved drawing revision. It is an explicitly approved set of defaults, not an automatic reuse of the most recent job.

## First-time setup

1. Open **Parts & drawings → Add PN/drawing revision** and enter the part and drawing (plus DXF if needed).
2. Choose **Save part & create build template**. The part is saved immediately; no production request or JobRunner is created.
3. Select material, ordered stations/operations, work instructions, checks and optional outside vendor/service defaults.
4. Review against the drawing revision and choose **Approve & save build template**.

For an existing part, open its page and choose **Create / edit build template**. Use **Save part only** for stock-only items or when you will prepare the plan later. An incomplete plan cannot be approved; the part remains in the catalog without a template until a complete plan is saved.

Planner and admin roles maintain templates in the catalog. Each save records the approving user and an immutable version. The latest version replaces the PN’s current defaults; existing orders keep their snapshots. Production-request and release screens do not publish templates. Quantity, order/ERP references, shipment dates and vendor purchase order/return date belong to each job, not this editor.

## Repeat requests

Select the catalog PN/revision on **New production request**. When its drawing revision matches, the current approved template fills the ordered operations, station assignments, instructions, acceptance checks, first-piece requirements, final inspection/packing/shipping checks, DXF requirement, material and handling notes, and outside vendor/service instructions.

Each request keeps a separate copy and records its template origin. Quantity, due dates, request source and references, destination, sheet estimate, vendor PO/return date and operator assignments remain job-specific. Vendor return dates must be entered for the new request. Custom shop fields continue to follow organization configuration.

Choosing a different part asks before replacing edited manufacturing details. Retaining an edited plan makes it a one-off plan for the new part, with template provenance cleared. Existing request edits never automatically load a newer template.

Saving a request is still a preparation draft. Document approval, material/vendor validation, independent inspection and production release remain separate controls. Inactive stations, changed materials and unavailable vendor services block automatic template reuse and require review. A different drawing revision has no template until its own plan is approved.

## Revisions and existing jobs

Changes to a request or JobRunner do not update the template. Edit and approve the template in Parts & drawings to update the standard. Older template versions may retain a historical source-request link; new versions are created directly from the catalog.

Existing jobs retain their plan and source template ID. Historical template rows cannot be updated or deleted. Tenant-scoped lookups and composite foreign keys prevent cross-organization references. PostgreSQL storage uses the private productionrunner schema and grants the runtime only SELECT/INSERT on template revisions.

Apply the catalog_build_templates migration before deploying this update; it makes the historical source-request link optional. Local SQLite installs apply the equivalent migration through init-db. Existing saves are treated as history; the newest save per part number is current. No templates are inferred or bulk-created from existing requests.


## One current template per part number

The Job templates library shows one current manufacturing plan per part number within the organization. Saving a plan again updates that entry; older saves remain in Template history, collapsed by default. Existing requests and released jobs keep their snapshots.

The current plan remains tied to its approved drawing revision. Selecting another drawing revision does not silently load that plan: review and publish a plan for the new revision to replace the current defaults. Withdrawing or archiving the current plan does not revive an older version. Stock-only shipments cannot publish manufacturing templates.


Parts & drawings, each part’s detail page, and the New request part selector show build-template status before planning: **Build template ready**, **No build template**, **Build template needs review**, **Build template withdrawn**, or **Template for Rev … — review required**. Ready means an approved template for that exact drawing revision with available configured dependencies; the normal job release checks still apply.
