# Return inspection and continuing vendor work

Open **Outside returns** from the main navigation, the shop-floor More menu, or the admin view switcher. This list shows physical receipts that are awaiting return inspection or on hold. Planner/admin Today also shows received quantities needing approval; it no longer only highlights shipments still at the vendor.

Returned parts also appear in an **Outside returns** section at the job’s configured **Packing station**, including its Today view and station TV board. This uses the station assigned in the job plan, regardless of its name. Pending and held receipt quantities remain visible until accepted; they are not counted as packed or ready for packing.

1. Select **Review returned parts** (or **Review & approve return** from the Packing station). Pending receipts appear above shipment history, with vendor, received quantity, receiver and return requirements. Open the approved drawing without leaving the application.
2. An authorized **Inspector** chooses the return inspection result, then **Accept returned parts** or **Hold returned parts**. Routine specified checks can be confirmed without typing. Choose measured results or a completed check sheet when evidence must be recorded, and enter the results/reference. Explicit recorded-measurement requirements cannot use checks-only acceptance. Hold reasons include damage, finish/vendor work and quantity/identity discrepancies; Other requires details.
3. On acceptance, select **Continue job**. Operators go to the next available station controls; planners/inspectors can open the traveler. Individual serial/lot links let accepted travelers advance independently. A whole-batch job waits until its entire quantity is returned and accepted. Final production inspection and packing/shipping checks still apply.

Receiving is not inspection approval. Outside-return inspection still requires the Inspector role and a person who did not send, receive or contribute to production of those parts. The screen explains when the logged-in person cannot approve. A combined admin/planner role does not automatically grant inspection authority; an admin can assign Inspector to the responsible qualified person in People & access. Small-shop final-inspection policy does not override the separate outside-return independence rule.

Each receipt is accepted or held as a whole. Partial receipts keep outstanding vendor quantities open. Failed receipts remain visible for documented reinspection. No routine click fabricates a receipt, changes actual quantities, starts work time or records shipment. The existing transaction, tenant checks, version checks, person/time records and immutable custody evidence remain in place.

Sending and receiving controls plus previous inspection evidence are under **Vendor shipments, receiving & history**. Expand this section to record the physical return before inspection. No historical records or permissions are changed by this update.

## Plan the outside operation once

In a new production request or part build template, selecting **Outside processing** automatically adds one named service operation. It starts at the end of the production route; move it up or down to the required position. The chosen position is preserved when saving and loading the plan. Choose the vendor/service and enter instructions and inbound checks once; the route step uses those details. Applying a finishing variant follows the same route. Changing the service updates the step, and clearing outside processing removes it from the draft.

The saved request also normalizes this operation on the server, so conversion cannot omit the vendor work from the JobRunner route. The operation owns the sending, receiving and return-inspection records. Full vendor instructions remain available when long text is represented by a concise reference in the route. Stock shipments still describe already-finished inventory and do not create this operation. Existing released jobs are not rewritten.
