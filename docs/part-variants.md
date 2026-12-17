# Part finishes and variants

Organization admins open **Parts & drawings → a part revision → Manage variants**.
Add a finished-item name, choose approved starting material, optionally map an ERP
item number, and select a required outside vendor/service with work instructions
and inbound inspection checks. Variants are specific to this drawing revision.
Names, materials and services are organization-owned; no customer names, finish
codes or `XXX` replacement rules are hard-coded.

A planner selects the shared PN/revision and then **Finish / variant** on the new
production request. The shared build template supplies the internal route. The
variant supplies its material and replaces the outside-finishing operation while preserving its position in the route;
choosing a variant with no outside process removes that stage. Review the internal
stations (especially when gauge or material changes), then enter order-specific
vendor return date and PO. The first version supports the existing one-outside-step
request workflow, not arbitrary branching or multiple outside-process chains.

The optional ERP item number is a displayed mapping, not a second job PN or an ERP
write. The base drawing PN/revision remains the exact document reference. No suffix
is generated automatically. Each request/traveler is one selected variant; create
separate jobs for different finishes, then use Pack together when appropriate.

Draft requests may be saved before selecting a variant. If variants have been
configured for the revision, approval requires an active selection. Requests must
be reviewed again when their variant or material changes. Changing a request's
selection revokes approval. The selected specification is snapshotted at job
creation; later catalog edits or deactivation never relabel existing jobs.
Required variant finishing cannot be removed from the job's outside plan.

The finish and optional ERP item appear on request/release review, operator
production/inspection/packing/departure, traveler printouts and box contents labels.
TV cards show the selected finish. Approved shelf-stock orders also require the
finish selection; they keep their existing stock-pick flow without repeating
manufacturing or outside processing. Existing jobs without a variant remain as-is.
External carrier label PDFs are not rewritten.

Admins can edit or deactivate variants. Deactivation prevents new selections and
requires pending drafts to be reviewed, but preserves history. Archived part
revisions cannot be used to create new configurations. Repeated jobs copy their
variant snapshot for review; approval checks the current active configuration.

Implementation: `part_variant_saved` entries in the existing organization audit
ledger, `part_variant_selected` request entries, and immutable
`part_variant_applied` job entries. Tenant checks, role checks, CSRF, version checks
and the existing write transaction guard each change. No schema migration or
customer data backfill is performed. These ledgers must remain retained; they are
configuration and production evidence, not disposable logs.

## Reuse finishes across parts

Organization Admin → Finish profiles defines a reusable finish name, optional approved outside vendor/service, instructions and inspection checks. Apply / review parts lets admins search, select up to 100 part revisions with checkboxes, choose each starting material and optional ERP item, then apply once. Materials and ERP items remain specific to each part revision; the profile does not replace the part's drawing or internal build plan.

Existing variants can be copied to the finish library, then linked using their Edit screen. Copying alone does not link a variant. An existing same-name variant is never silently overwritten by bulk assignment.

Editing or deactivating a profile marks linked variants Needs review and blocks their use for new work until reviewed and reapplied. Existing travelers retain their saved specifications. Applying to an inactive assignment explicitly reactivates it. Every change records the admin and time; assignments are organization-scoped and saved atomically. Finish profiles are organization-wide, not shared between customer organizations.

## Stock picking

Ship from stock already requires a finish when the selected part has configured variants. The picker now selects Finish being picked before confirming. An assigned finish must match the saved stock traveler; a picker cannot substitute another finish. Older unpicked jobs with no assigned finish can select an active, reviewed variant. The finish is saved to both the job and linked request and included in the pick audit record.

Planners/admins can expand Set / correct finish before picking on the stock pick page. The correction is audited, increments the job version and is blocked after pick acceptance. A picker with an older screen must reload. Existing jobs retain their saved finish specifications even when the catalog later changes. No manufacturing operations or vendor shipments are generated for already-finished shelf stock.


## Shared finishes for stock shipments

Admin defines reusable Finish profiles once. Ship from Stock offers active shared finishes for all unrestricted part revisions without applying them to individual PNs. Choose PN, finish and quantity; the same finish can be used across multiple lines. Parts with no required variant can use “No finish specified / as stocked.”

Part-specific variants remain available for ERP item numbers and specifications. A shared profile with the same name or a profile linked to a part variant is not offered as a way around that variant, including when the variant needs review or is inactive. Admin can check **Restrict stock picking to this part’s configured variants** in Parts & drawings → Finishes & variants. A restricted part with no eligible variants cannot create a stock request.

Shared stock finishes snapshot the label, profile version and part revision. They do not create a material requirement, manufacturing route or outside process. Existing stock travelers retain their chosen finish even if the library later changes; planner corrections are allowed only before picking. Manufacturing uses the production finish selection described below and the reviewed build plan. This change does not alter existing production requirements or ERP inventory.

### Default finish

Under Admin → Reusable finish profiles, choose **Default finish** and save. New production requests and stock lines preselect this finish when it is allowed for the selected part; planners can change or clear the selection where a finish is optional. Matching approved part-specific variants take precedence so their ERP numbers are retained. Restricted parts, inactive profiles, ambiguous matches and variants needing review never receive an unavailable default. Choose **No default** to turn this off. Changing the default does not revise profiles, existing jobs or manufacturing plans.


## Shared finishes on new production requests

In New production request → What are we making?, choose a catalog PN/revision, then **Finish for this job**. Active shared organization profiles are available without assigning them to every PN. The default finish is preselected on new requests only. A part-specific option with the same label or linked profile takes precedence; it cannot be bypassed through a generic option.

Shared finishes leave material selection editable. Choose the approved material for this job; both material and finish versions are captured on save. Part-specific variants retain their fixed material and optional ERP item mapping. Selecting a finish applies its vendor/service, work instructions and return inspection checks to the route. Enter the order's vendor return date and PO and review station assignments before release. Profiles without outside work remove the finish operation, subject to material/release requirements.

Draft and release validation reject changed, inactive, foreign-organization or conflicting profiles. Existing requests and released jobs keep their saved finish. The stock-only restriction remains limited to stock picking.

Non-default finishes receive a high-contrast FINISH label on TV cards and an emphasized finish panel wherever the request/traveler finish summary appears. The organization’s active default determines emphasis; no customer-specific finish is hard-coded. Without a default, every selected finish is emphasized. The saved finish label is always retained, including for default finishes. This adds no popup, flash or confirmation. Reload an already-open TV page after deployment to load the updated card presentation.
