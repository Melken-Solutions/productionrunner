# Build plan presets

## Fast path for planners
Parts & drawings → Add PN/drawing revision → Build template → Start from a preset → Use preset.
Review material, stations, drawing-specific instructions and checks, and required DXF; approve and save once. No production order is created by this process. New requests for this PN use its existing approved build template; repeat-job behavior is unchanged.

Starter routes:
- Flat plate: laser, deburr.
- Flat plate — countersunk and tapped: laser, countersink, tap, deburr.
- Strike — countersunk: laser, deburr, countersink.
- Strike — formed: laser, deburr, countersink, bend.

All include final inspection, packing and shipping checks. These are editable suggestions, not drawing approval or equipment qualification. No gauge-to-laser assumption is hard-coded. The operation's explicit default or sole matching active station is suggested; multiple choices remain for the planner.

## Organization controls
Organization settings → Build plan presets. Admins can add, edit, retire and restore presets using ordered operation dropdowns and optional station defaults. Instructions and checks come from the organization's active operation library when the preset is applied. An unavailable operation disables that preset until an admin fixes it. Up to 20 production operations are supported, including any retained outside step.

Replacing a populated plan asks once before replacing internal operations and final-stage checks. Existing outside work, stricter inspection flags, DXF requirements and overlap setting are retained. Part material, drawing and vendor plan are not replaced. The resulting plan must pass existing catalog approval validation.

Presets belong to each organization. Changes record the administrator and timestamp and reject stale edits. Applying copies the plan into the editor; only approving saves a part build template. Existing part templates and jobs are not live-linked to presets.

Inspection, packing and shipping may share any active station in the organization—for example, final inspection at Packing. This assigns the physical location; inspector permissions and independence rules still apply. Production operations retain their supported-station restrictions, or can remain Automatic / planner chooses.
