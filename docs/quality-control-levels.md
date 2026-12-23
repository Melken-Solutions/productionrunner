# Organization quality-control levels

Admin → Quality control offers Full QC (default), Standard QC, and No QC.

- Full QC retains operation evidence, first-piece gates, vendor-return inspection and final inspection.
- Standard QC removes routine production verification; final inspection has Pass and Hold with a predefined hold reason. Inspector permissions and the organization's independent/small-shop policy still apply. Packing/shipping checks remain.
- No QC removes verification prompts and routine inspection approvals. Last-operation completion makes pieces available for packing. Packing and departure still record physical movements, quantity, person and time.
- Standard and No QC vendor receipts continue the route without separate return approval. Sent/received quantities and custody remain recorded.
- Holds, scrap, rework and business/ERP checkpoints are retained in every mode. Rework uses its existing documented disposition and inspection process.

Defaults are audited in organization auth events. Jobs inherit the last setting at creation time, so changing a default does not weaken existing jobs. Admins can explicitly change an eligible job through its overview. Version locking and history guards block changes to held/accepted jobs or jobs with open sessions, inspection, vendor, rework or shipping history. Completed work awaiting inspection can be explicitly changed to No QC, with an audited release event rather than a fabricated inspection.

Produced reports count `production_completed_without_qc` quantities alongside inspection acceptances. The event snapshots quantity and policy; it explicitly says inspection was not performed. No schema migration or change to existing organization defaults is required.
