# Customer-neutral workflow audit

ProductionRunner's baseline is mixed discrete manufacturing, assembly and stock fulfillment. ASSA ABLOY's configuration is one customer's process, not the product-wide default.

## Product core and customer configuration

| Area | Current boundary | Refactor / decision |
| --- | --- | --- |
| Organization, people and audit | Organization-scoped data, permissions and historical actors | Retain as core controls. Shared displays remain distinct from people. |
| Production vs stock | Manufacturing requests follow a reviewed route; stock orders skip manufacturing | Both are explicit onboarding choices. Do not count stock shipments as newly produced pieces. |
| ERP and demand | Organization-defined ERP name, request paths, required reference labels and clearance checks | Retain configuration and job snapshots. SAP and supporting-sheet examples are optional; no live ERP integration is implied. Legacy source codes such as `smartsheet` remain for compatibility. |
| Shop setup | Previously presented a single sheet-metal starter with mandatory clear coating on brass | General manufacturing is the initial preview. Sheet-metal fabrication is opt-in. New starter materials have no mandatory outside service until an admin configures one. Applying a preset never overwrites existing entries. |
| Material specifications | Originally required metal, gauge and finish | Use Material family and Stock size. Gauge and finish are optional for non-sheet stock. Admin-controlled vocabulary, material validation and immutable job specifications remain. Existing required coating rules remain effective. |
| Operations | Built-in examples emphasized laser cutting, Timesaver and bending | Add general production and assembly instructions. Deburring wording is equipment-neutral. Stamping is no longer suggested merely because a station is named Bending. Admins retain control of operation templates and station assignments. |
| Part templates | One current template per PN, tied to the approved drawing revision | Maintain in Parts & drawings, independent of production requests. New orders get snapshots and their own quantities, dates and references. |
| Outside processing | Vendor/service/instructions configured by organization and material | Keep explicit. No product-wide rule that brass or a color must leave the shop. Vendor custody and receipt controls remain. |
| Inspection | Organization inspection policy plus part/job-specific requirements | Keep configured policy and evidence; do not weaken independent-inspection requirements to make onboarding generic. |
| Shipping | Source-based rules are organization-scoped, but parcel method was named FedEx | Add Parcel — any carrier. Carrier and reference are recorded with the label packet. Preserve FedEx and LTL values for existing rules and shipments. No source automatically implies MTS/MTO or a carrier. |
| Scheduling / HOT / quantities | Shared queue, scheduling, overlap and per-station quantities | Retain. Customer routes and templates determine applicable operations. |

## Compatibility and rollout

The shipping migration expands the allowed method values; it does not rewrite any shipping plan, rule, manifest or label. The SQLite initializer performs an equivalent table rebuild preserving records, foreign keys, triggers and sequence high-water marks. Existing coating requirements, station assignments, part templates, reviewed plans and historical approvals are unchanged.

The sheet-metal starter has a new preview version. A stale preview cannot be applied. A new organization is not populated with stations, materials, ERP or shipping rules until its admin explicitly chooses configuration.

Validate with two separate organizations, non-metal material with no gauge/finish, generic production/assembly, stock fulfillment, arbitrary parcel carrier, and the existing sheet-metal/LTL regression suite.

## Remaining product boundaries

This is a reusable discrete-workflow foundation, not a claim to support every industry or inventory model:

- Assembly currently follows instructions on a single-PN job. Multi-component BOMs, component issue/return, shortages and component traceability need a separate design and quantity ledger.
- Stock fulfillment does not reserve or decrement ERP/WMS inventory. Integration and reconciliation remain explicit future work.
- Shipping handoff supports parcel and LTL manifests with uploaded documents. Customer pickup, company-truck routes and optional-document policies are not yet dedicated shipment modes.
- ERP settings configure manual references and clearance; bidirectional SAP/other ERP transactions are not implemented.
- Source categories use stable legacy codes. Organization-defined source catalogs, units of measure and optional material requirements by process type are future extensions; they must preserve existing job snapshots.
- A job still uses one primary PN, discrete whole-piece quantities and inspection/packing/departure stages. Process manufacturing, fractional output and service-only workflows are outside this baseline.

Prioritize the next expansion from real customer examples. For assembly-heavy customers, BOM/component tracking is the largest functional gap; changing labels alone does not solve it.
