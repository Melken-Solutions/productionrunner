# KISS code review and refactoring

Reviewed December 9, 2026. This is a scoped code review and an incremental refactor, not a claim that every workflow has been redesigned or performance-benchmarked.

## What this pass changes

- `stock_orders.py` keeps session checks, authorization, transaction ownership and navigation. `stock_requests.py` owns request parsing and the stock traveler/request/shipping writes. `StockRequest` gives those values names instead of passing parallel arrays through the route. The route no longer contains the full creation transaction implementation.
- `pack_groups.save_group` is the single persistence path for manual groups, group edits and the groups created with multi-part stock requests. It appends the group evidence and each affected job's evidence together. Existing jobs advance their versions, including removed members; brand-new stock jobs retain their initial versions.
- `pack_groups.validate_edit` isolates the stale-version, already-shipped, already-packed and labeled-manifest checks from the page handler. All checks still happen under the existing write lock.
- No schema migration, historical-record rewrite, role change, production-count change or extra operator confirmation is introduced.

## Findings and next priorities

| Area reviewed | Evidence in code | Small next refactor |
| --- | --- | --- |
| Stock creation and pack-together | Creation previously duplicated group audit writes; page handlers combined parsing, persistence and redirects. | Shared persistence and smaller handlers implemented in this pass. |
| TV boards and station queues | `tv_boards.board_data` combines quantity calculations with row construction; a station board also builds the whole-shop board to find stock work. | Extract the stock-board read and reuse batch-loaded data. Verify identical board rows for stock, lots, rework, holds and partial departures before optimizing. |
| Outside processing | `outside_action` branches across send/receive/inspection; `ledger` queries inspection evidence per movement. | Separate each custody command and batch-load inspection evidence while retaining PO, quantity and independent-inspection controls. |
| Planning and release | Guided release already has shared atomic commands, while other intake and creation handlers still coordinate several feature modules. | Extend those existing commands rather than introducing a second workflow framework. Keep saved plans and approved document snapshots authoritative. |
| Templates | Stock and packing forms contain dense, single-line markup. Browser tests caught hidden controls being overridden by display styles during the preceding feature work. | Expand the touched templates into readable sections; use narrowly scoped shared controls only where the same behavior is actually reused. Verify responsive layout and in-app drawings. |
| Notifications | Messages, HOT alerts and connection status have separate polling paths. | Measure request volume, then consolidate shared fetch/reconnect behavior without changing tenant isolation or hiding stale screens. |

## Rules for the next changes

Keep one owner for each business rule. Extract a helper when it has a clear purpose or real reuse; avoid generic frameworks and layers that only forward arguments. Keep HTTP/session concerns at the edge. Writes that belong together must remain in one authorized transaction with current versions and audit evidence. Keep database and file/network work separate. Preserve historical reports' meanings: stock picked is not newly produced, and accepted is not physically shipped.

Use the existing workflow tests first, PostgreSQL coverage for persistence changes, and real-header tablet browser tests for changed screens. Broader changes require the full regression suite. Do not merge without review.
