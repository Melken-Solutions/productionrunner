# Parts and drawing categories

Open Parts & drawings → Manage categories (organization admin). Create a part family, then optionally choose an existing parent: Strikes → Flat or Strikes → Bent. Admins can rename or reparent categories. Duplicate sibling names, cycles, foreign categories and stale edits are rejected. Empty categories can be removed after their parts and child categories are moved.

The category sidebar includes All parts and Uncategorized. Parent selections include descendants. Search PN/description within the category and combine with Standard / Custom. Counts represent distinct PNs matching the current search/type, not revision counts. Classification remains the existing per-revision metadata.

Planners and admins select rows, choose a destination and click Move selected once. Select all shown selects the current filtered results (maximum 500 revisions per submission). Moving any revision moves the PN and all its revisions. Selecting Uncategorized clears the assignment. Operators can browse/filter/open drawings but cannot organize the catalog or administer categories.

Add PN / drawing revision has an optional category. Leaving it blank preserves the existing PN category; a new PN is Uncategorized. Choosing a category assigns all revisions of that PN. Correcting an unused PN retains its category unless the target PN already has an assignment. No part, drawing, DXF, build template or job is moved, rewritten or deleted. Drawing links stay unchanged and open in the in-app viewer.

Categories are organization-specific metadata in the existing append-only auth_events ledger. Changes record the actor, timestamp and prior PN assignments. Existing parts need no migration or backfill. Import continues to place new PNs in Uncategorized and existing-PN revisions inherit their category. Bulk assignment and tree edits use optimistic version checks and transactions.
