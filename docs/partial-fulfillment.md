# Partial production and shipment after a job starts

A planner or admin opens the job's Progress/overview, expands **Need to finish or ship part of this job?**, and selects **Allow partial production & shipping**. No new order is required. The approval is recorded on this job; it does not change the saved part template or original required date.

At a station, **Pieces ready for the next step** accepts the quantity completed now. Only those pieces advance; the rest remain at the current operation. A running quantity session stays with the remaining pieces. The next station can work on the released quantity. Confirming the last pieces finishes the session. Keep each generated traveler with its physical pieces.

Each released quantity still needs the job's inspection acceptance and applicable business checkpoints before packing and shipping. Pack and depart selected accepted travelers using the existing screens. The order stays open while any quantity is still owed.

For an accepted, unpacked quantity traveler, Packing offers **Pack fewer pieces from an accepted traveler**. Enter the smaller shipment quantity and choose **Prepare smaller shipment**, then select the new traveler and confirm physical packing. Completed operations and the existing passing inspection are inherited with their original people and timestamps; this is not a new inspection or additional production. Pack-together groups still require their existing planner-approved split or group shipment.

Whole-batch jobs with started production can switch to quantity tracking after open batch work sessions are stopped. Completed route steps and recorded time are retained. Old batch work contributors remain in inspection-accountability checks. The application blocks automatic conversion of consolidated batches or batches with vendor, inspection, rework, shipping or return records; those need a reviewed correction. Accepted whole batches already support quantity packing without conversion. Serial-number jobs retain their individual identities.

Packed, vendor-tracked or reworked quantity travelers cannot be split through this shortcut. Holds do not become accepted by splitting. Existing shipments, labels, approvals and destination rules are not bypassed. Invalid or stale submissions roll back; a repeated successful submission cannot create duplicate quantities.
