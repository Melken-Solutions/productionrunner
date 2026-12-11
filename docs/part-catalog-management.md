# Parts and drawing management

Planners and organization admins open **Parts & drawings**, select a revision, and choose **Edit / replace / remove**.

- Unused revisions: correct PN, revision or description; upload a replacement PDF or add/replace DXF. Empty file inputs keep existing files. Duplicate identities and stale submissions are rejected.
- Referenced revisions: requests (including historical ones), tickets and saved Job Plans protect the identity and files. Create a replacement revision and select/review it on the appropriate request; existing jobs are not retargeted.
- Remove from catalog: hide the entry from new-work lists without deleting historical files. The Removed entries view supports restoration. This is reversible archival, not physical deletion or storage purging.
- New requests cannot manually select removed identities. Existing requests and jobs retain access to their original documents.

Changes record the actual actor, time, reason, before/after metadata and replacement checksums. Database triggers protect referenced revisions and immutable change history; tenant and role checks apply to every management action. Existing retention controls remain separate from catalog removal. Replaced unused cloud objects are not immediately deleted, avoiding data loss on ambiguous transaction failures.

## Standard and Custom parts

Choose **Part type → Standard / Custom** while adding a PN/drawing revision. Existing and bulk-imported revisions default to Standard. On a part’s detail page, planners/admins can change its type even when the drawing is already in use; this changes catalog metadata, not the drawing or production plan. Each change records the actual user and time in revision history. Stale edits are rejected.

The current catalog classification appears beside the PN/revision on operator production, inspection, packing and departure screens, job overviews/receipts, the work queue, printed travelers and TV job cards. Stock orders use their matching catalog PN/revision. Jobs without a matching catalog part do not claim a classification. This is a current catalog label, not a historical job snapshot.

Parts & drawings can be filtered by Standard or Custom to find one-off revisions for review. Storage inventory also shows the type. Custom does not mean safe to delete: retention policy, permanent-keep settings and active-job/history protections remain unchanged. No automatic purge is introduced. PDF and DXF share the classification of their part revision.
