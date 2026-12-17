# Finished-goods inventory — first version

Organization Admin → Inventory enables this optional module once per organization. It is disabled by default. Activation is audited and does not backfill historical production. Enter counted opening balances including finished pieces already reserved or packed. Until counts are entered, shortages block new stock requests and shipment, rather than guessing availability.

## Flow

- Final inspection acceptance, or last-operation completion under No QC, adds finished production to on hand once. Intermediate operations do not add stock. The existing production evidence remains the source of truth.
- Finished production stays reserved for its original order. Receive finished, unpacked pieces into shelf stock to release that reservation. Stored pieces complete the original job quantity, separately from shipped quantities. For lots/serials, receive all currently accepted, unpacked travelers together; their IDs are preserved. Jobs in a pack-together group must be ungrouped first.
- A new Ship from stock request reserves its quantity immediately. Availability is checked inside the same serialized transaction as order creation. All lines succeed or all roll back. Finish corrections and pick confirmation recheck inventory.
- Packing keeps goods physically on hand. Single-job, group, and manifest departures debit stock; reserved stock belonging to other jobs cannot be consumed. Reversing a departure recorded after activation restores its balance and reservation. Pre-activation departures cannot be reversed after activation; record verified usable returns/count corrections instead, so the opening count stays authoritative. ERP approvals and physical checks still apply.
- Opening balance, stock receipt, count correction, damage/scrap and inspected/usable customer return are audited adjustments. Enter a delta, not a replacement total. Negative adjustments cannot consume reserved stock. Duplicate form retries do not create duplicate adjustments.

## Scope and controls

One location: Main stock. Keys are organization, PN, revision and finish identity. A shared finish profile and its linked part variant share a finish key; unrelated variants remain distinct. Unspecified finish remains separate and is never assumed to mean the default finish.

Admin/planner can receive/adjust; management and operators can view. Production/shipment records supporting inventory cannot be deleted. Stored travelers cannot be split/held/scrapped through the original job; use stock adjustment for subsequent shelf-stock corrections. No automatic restocking of customer returns: an authorized person must confirm usable condition first.

Balances are derived from production acceptance records, active physical departures, and append-only organization adjustment/stock-receipt events. Reads do not mutate data. Existing database transaction serialization prevents concurrent overselling. No schema migration is required.

This release does not provide raw-material inventory, valuation/costing, multiple bins or warehouse transfers, ERP writeback, stock-receipt reversal, or subscription billing. It provides the organization-level feature switch for testing the future add-on. Never enable it on a customer's behalf without planning their opening count.
