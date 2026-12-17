# Finished-goods inventory — first version

Platform → Organization → Finished-goods Inventory activates this optional add-on once per organization. Organization admins and planners cannot activate it, including through direct POST requests. It is disabled by default. Activation is audited and does not backfill historical production. No upfront stockroom count is required. Admins and planners can count individual parts as needed. Count on hand records the total usable pieces physically present, including reserved or packed pieces, and calculates the adjustment. Adjustment mode accepts a signed difference. Stock changes since the count form was loaded require a refresh to prevent stale counts overwriting movements. Unrecorded stock is not assumed available; count or receive that part before reserving or shipping it.

## Flow

- Final inspection acceptance, or last-operation completion under No QC, adds finished production to on hand once. Intermediate operations do not add stock. The existing production evidence remains the source of truth.
- Finished production stays reserved for its original order. Receive finished, unpacked pieces into shelf stock to release that reservation. Stored pieces complete the original job quantity, separately from shipped quantities. For lots/serials, receive all currently accepted, unpacked travelers together; their IDs are preserved. Jobs in a pack-together group must be ungrouped first.
- A new Ship from stock request reserves its quantity immediately. Availability is checked inside the same serialized transaction as order creation. All lines succeed or all roll back. Finish corrections and pick confirmation recheck inventory.
- Packing keeps goods physically on hand. Single-job, group, and manifest departures debit stock; reserved stock belonging to other jobs cannot be consumed. Reversing a departure recorded after activation restores its balance and reservation. Pre-activation departures cannot be reversed after activation; record verified usable returns/count corrections instead, so the opening count stays authoritative. ERP approvals and physical checks still apply.
- Opening balance, stock receipt, count correction, damage/scrap and inspected/usable customer return are audited adjustments. Choose a total Count on hand or a signed Adjustment. Negative adjustments cannot consume reserved stock. Duplicate form retries do not create duplicate adjustments.

## Scope and controls

One location: Main stock. Keys are organization, PN, revision and finish identity. A shared finish profile and its linked part variant share a finish key; unrelated variants remain distinct. Unspecified finish remains separate and is never assumed to mean the default finish.

Admin/planner can receive/adjust; management and operators can view. Production/shipment records supporting inventory cannot be deleted. Stored travelers cannot be split/held/scrapped through the original job; use stock adjustment for subsequent shelf-stock corrections. No automatic restocking of customer returns: an authorized person must confirm usable condition first.

Balances are derived from production acceptance records, active physical departures, and append-only organization adjustment/stock-receipt events. Reads do not mutate data. Existing database transaction serialization prevents concurrent overselling. No schema migration is required.

This release does not provide raw-material inventory, valuation/costing, multiple bins or warehouse transfers, ERP writeback, stock-receipt reversal, or subscription billing. Activation is controlled by the platform admin and recorded in platform history; it does not automatically charge a card. Existing activations and their original accounting cutoff remain unchanged. Confirm add-on authorization before activation; opening counts can be entered incrementally afterward.
