# ProductionRunner brand kit

ProductionRunner by Melken TechWork. Tagline: **Keep production moving.**

## Files and use

- `productionrunner-color-full.svg`: primary logo, tagline and endorsement on white/light backgrounds.
- `productionrunner-white-full.svg`: reversed logo on dark navy backgrounds.
- `productionrunner-mono-full.svg`: one-color printing.
- Files without `-full`: compact wordmark for navigation.
- `productionrunner-mark-*.svg`: standalone PR emblem.
- `productionrunner-icon.svg`, PNG sizes and favicon.ico: simplified emblem without the small progress bars, for tabs and app shortcuts.
- Transparent PNG counterparts are 2400 pixels wide. SVG masters contain outlined lettering and scale without fonts.

Allow clear space of at least the width of the P stem on every side. Do not stretch, tilt, add effects, or change individual logo colors. Use full lockups at 320px wide or larger; use the compact wordmark or icon below that size. Keep customer names and uploaded logos prominent inside organization workspaces.

## Palette and type

- Deep navy: #122F3C
- Teal: #007C80
- White: #FFFFFF
- Small dark-background icon accent: #20B8B8
- Typeface: Geist, regular and bold. The included font files are licensed under the SIL Open Font License; see source/FONT-LICENSE.txt. UI fallbacks: system sans-serif.

The logo is a clean vector interpretation of the approved concept. The detailed emblem is for full-size use; the simplified icon is for small screens.

## Messaging

Headline: **Know what’s moving. Know what’s next.**

Connect planning, production, outside processing, packing, and shipping in one straightforward workflow. Give operators clear instructions and drawings, planners remote visibility, and managers meaningful production results.

Lead with reusable job plans, tablet-friendly station controls, drawings in the app, partial production and shipping, and live management visibility. Use **Request a demo** as the primary marketing action. Avoid unmeasured speed guarantees, automatic ERP integration claims, or compliance-certification claims.

## Rebuilding

Run `python brand/build.py` from the repository after installing the development-only packages fonttools, brotli, cairosvg and Pillow. Cairo must be available on the system (on Homebrew macOS, set DYLD_FALLBACK_LIBRARY_PATH=/opt/homebrew/lib). These tools are not application runtime dependencies. Source fonts and master geometry are retained here for reproducibility. The build writes static/brand assets and the ZIP kit; product-brand.css is maintained separately.
