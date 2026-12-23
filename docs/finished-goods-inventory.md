# Finished-goods inventory — first version

Platform → Organization → Finished-goods Inventory activates this optional add-on once per organization. Organization admins and planners cannot activate it, including through direct POST requests. It is disabled by default. Activation is audited and does not backfill historical production. No upfront stockroom count is required. Admins and planners can count individual parts as needed. Count on hand records the total usable pieces physically present, including reserved or packed pieces, and calculates the adjustment. Adjustment mode accepts a signed difference. Stock changes since the count form was loaded require a refresh to prevent stale counts overwriting movements. Unrecorded stock is not assumed available; count or receive that part before reserving or shipping it.

## Find and adjust stock

Use **Receive stock / adjust count** above the balances for a new count or receipt. For an existing balance, search by part, revision or finish and select **Adjust** on that row. Check the current balance and choose **Count on hand** for a physical count or **Add or remove pieces** for a signed change. If a finish is no longer available, review its catalog settings before adjusting. Expand reserved orders or stock movement history below the balances when needed.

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

## Production for local stock

In Organization Admin → Shipping setup, add the physical destination if needed and select it as the Local inventory destination (for example, FLM Local Stock). Inventory must be activated by Platform Admin before the planner uses it. Only one local inventory location is tracked; an external warehouse such as Plano remains a shipping destination.

On New production request, select the saved Delivery destination. Source (ERP, email, etc.) does not decide inventory treatment. Free text alone never enables automatic local receipt. The choice is snapshotted on the job at release; subsequent setup changes do not reroute existing jobs.

For Local Stock, the final accepted production quantity is automatically released from the original order reservation into available inventory, within the completion/inspection transaction. Full/Standard QC waits for acceptance; No QC receives on final operation completion. Serial/lot travelers are received as each finishes. Receipts are idempotent and retain the actual actor and traveler IDs. They close the stored portion without creating shipped quantities. Local-stock production cannot join a pack-together group; use a later Ship from stock request for outbound orders.

Historical jobs are not automatically converted or backfilled.

## Delivery choices by request source

Each organization configures source delivery defaults under ERP & demand settings → When the request source is. Choose **Warehouse**, **Customer / other recipient**, or **Planner chooses** for each source. There is no global ERP or Smartsheet delivery assumption; unconfigured sources require the planner to choose. Planners may change the delivery type for exceptions, such as an ERP order going directly to a customer. Changing the source clears the previous delivery selection to avoid carrying a warehouse into a customer order.

Under Organization Admin → Shipping setup, classify each destination as Warehouse or Customer / other recipient, either when adding it or with Save type. The configured local inventory destination is always a warehouse. Existing unclassified destinations remain customer/other until an admin classifies them; warehouse status is never inferred from its name. For FLM/Plano, mark Plano as Warehouse and configure FLM as the Local inventory destination. Only FLM receipts enter locally tracked stock.


### Production to local stock

Select the organization's configured Local Stock warehouse on the request. The job ends after production and its required quality acceptance, when accepted quantities are automatically received into available inventory. Packing and shipping stations/checks are not required for release and are hidden from the job's plan and workspace. Saved part templates can still carry delivery defaults for future customer orders; choosing local stock skips those stages for this request. Outside vendor return approval uses the local-stock job's inspection station. Other warehouses and customer destinations retain packing and shipping.

For shelf jobs, the traveler shows **Put away on shelf** and the destination after acceptance. Move the pieces to that shelf. The system has already added them to inventory, so no extra count or confirmation is needed. **In stock** and **Left to stock** track progress across lots.

### Finish a local stock order short

For a whole batch, open **Producing fewer pieces?** and enable partial production before finishing the run. Stop any open session before converting. Quantity travelers already allow the operator to enter the actual finished count.

Put away the good pieces through the normal acceptance process. Stop remaining sessions and resolve holds, inspections and vendor returns. A planner or admin can then choose **Close short** on the order, select a reason and confirm the balance. **Other** requires details.

For 100 requested and 98 received, the order closes with 98 in stock and 2 short. The record keeps the original request, reason, user and date. Closing adds no inventory, shipment or scrap. Record actual scrap separately. Use cancellation for an order with no receipts. Shipments and stock picks are excluded.
