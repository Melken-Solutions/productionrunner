# Shop-floor tablet review

Reviewed the operator experience at 768 × 1024 portrait and 1024 × 768 landscape using touch-enabled Chrome. This covers Today, station selection and queues, idle/running work, inspection, packing, departure, vendor returns, stock picking (single and multiple parts), grouped packing, shipping labels/manifests, and messaging. Existing browser flows also exercise completion receipts, pause/resume/stop, PDF drawing zoom/page navigation, and saved shipping outcomes.

Changes:

- Portrait navigation uses three columns so Drawing and Messages remain readable. Navigation targets remain at least 64 pixels high; ordinary action controls are at least 56 pixels high.
- Operator shipping and vendor-return pages use the same compact station navigation, including the drawing shortcut when a job drawing is available. Planner/admin pages retain their administrative navigation.
- Checkbox labels are large touch surfaces with larger checkbox indicators. Existing select-all and pass/fail controls remain intact.
- Portrait shipping manifests use labeled cards rather than squeezing columns and action buttons.
- Narrow form grids stack; inputs remain within their cards. Expanded drawers are checked for horizontal overflow.
- The sound-enable button no longer floats over work or inspection controls. HOT notifications themselves remain available.
- Vendor quantities request a numeric keyboard; shipping weights request a decimal keyboard.
- Station card part names are easier to read. The sticky navigation becomes non-sticky on very short landscape viewports to avoid trapping the work area.

No permission, inspection, quantity-accounting, or approval rules were relaxed. Required measurements, serial identification and shipment references still require actual evidence. The layout audit is in `tests/browser/tablet_audit.cjs`; its screenshots and reports are generated under `/tmp/productionrunner-tablet-audit`.

Browser simulation does not establish glove performance or native iPad Safari behavior. On the physical shop tablet, verify drawing zoom, the native dropdown and keyboard, and tap accuracy with the actual gloves used in production.

## Print uploaded PDF drawings

Print PDF is available in the shared in-app drawing viewer across Parts & drawings, jobs, planning and shop screens. It prepares every PDF page in its original orientation, independent of the on-screen page, zoom or rotation, then opens the device print dialog. The output contains drawing pages only, fitted to paper; it is not an exact-scale manufacturing template. Choose the printer and paper size in the device dialog. Closing or cancelling printing leaves the viewer open. External references require a PDF upload first.

The automated touch-browser check verifies two pages are prepared, repeat printing, no app navigation in the output, and disabled printing after a PDF load failure. Physical printer output and iPad/AirPrint still need a device check with an available printer.
