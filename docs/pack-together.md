# Pack together: related jobs

Planners/admins open a job → Pack with related jobs (also available from Packing & shipping). Search by JobRunner or PN, select related jobs and enter a group reference and shipment quantities. Quantities default to each job's remaining order quantity; reduce them for staged deliveries. This is independent of SAP, Smartsheet or any other request source.

Each selected job must have a shipping plan with the same approved destination, shipping method and label responsibility. Grouping never infers related jobs from a common destination. One active group per job is supported. A group includes 2–30 jobs. The quantity commitment starts at each job's already-departed total when the group is created.

Operators see a Pack together notice on production, inspection, packing and departure screens. The job overview and TV board show the relationship. View related jobs shows accepted and packed quantities for this shipment and the number of jobs still waiting to be packed. Normal packing checks remain unchanged. This is a shipment grouping, not permission to mix unidentified parts in one carton: each job retains its existing packing and box records.

Departure must use the existing shipping manifest workflow, including every outstanding group quantity and the approved destination. The complete manifest is validated before any departure records are written. Independent direct departure is blocked. Overdue, incomplete, cancelled or missing siblings cannot silently bypass this gate. Existing acceptance, labels and business checkpoints still apply. A completed group no longer constrains remaining ungrouped pieces on a larger order; reversing departure can reopen its quantity requirement.

Planners/admins may approve separate departures with one predefined reason. This explicitly releases the entire group's remaining together requirement, not just one job. It does not create shipment records or bypass normal checks. To correct membership/quantities, release the grouping and create a new one. Individual per-job partial-shipment exceptions are not supported in this version.

Creation and release use immutable organization audit events plus an event on every member job. These records reuse the existing tenant-indexed event ledger; no database migration is required. Writes use the application's serialized transaction lock and revalidate membership, quantities and job versions. Shipping-plan/quantity changes are blocked while grouped. Jobs in grouping history cannot be permanently deleted through the app, preserving references.

This first version does not auto-create cartons/labels, notify by email, or infer relationships from external-system references. TV notices use the existing refresh feed. Creating a group starts from an existing job, not an unconverted request draft.
