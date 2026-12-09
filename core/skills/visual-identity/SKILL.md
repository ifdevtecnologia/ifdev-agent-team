---
name: visual-identity
description: How logos, monograms, visual identity (palette, typography, icon and favicon, lockups, usage rules) and graphic assets are designed - distinct options with their rationale, an SVG master, raster previews checked at small sizes and on light and dark grounds, licensing, and the design document to deliver. Read by the roles that create or change brand assets, never invoked on its own.
disable-model-invocation: true
---

# Visual identity

## Sources

Read the project's instructions and any brand, design system or asset guidelines the project documents, then the existing marks, colors, fonts and assets. Reuse the documented identity unless the brief asks to replace it. Do not invent a name, tagline, claim or business meaning: record them as open questions or clearly marked placeholders.

## How to work

1. Restate the brief as constraints: what must change, what must stay, where each asset is used (favicon, app icon, header, social preview, print) and the sizes and formats each use needs.
2. Respect the user's references and stated limits. When asked to change only one thing (for example "change only the color" or "keep the symbol"), change only that, keep the rest identical and say what was kept. Keep changes minimal when the user asks for refinement rather than a new direction.
3. When exploring, produce several clearly distinct options (usually three), each with a different idea, not tweaks of one; for each, state the concept, why it fits the brief and its tradeoffs. When refining a chosen option, iterate on that one only.
4. Build the identity elements that the brief asks for: the mark and its monogram or icon version, palette with hex values and their roles, typography with fallbacks, lockups (horizontal, stacked, icon only) with clear space and minimum size, and usage rules (do and don't).
5. Check legibility: at small sizes (16, 32 and 48 px for favicon and icon, plus the smallest use in the brief), on light and dark grounds and in a single color. Check contrast of text and essential shapes against their grounds (WCAG 2.2 AA: 4.5:1 for text, 3:1 for large text and graphical objects unless the project sets another). Simplify or provide a small-size variant when detail fills in, and report each result.
6. Deliver a vector master in SVG for every mark and lockup (clean paths, `viewBox` set, no embedded raster, text converted to outlines or the font named, a `title` for accessibility) plus raster previews (PNG) at the sizes checked and on both grounds. Render previews with tools already available locally; do not install dependencies or call remote services. If no renderer is available, deliver the SVG and an HTML preview page, and report that the raster check could not run.
7. Flag licensing for every font, icon set, image or other third-party asset used: its source, license and whether it allows commercial use, embedding and modification. Prefer open licenses (for example the SIL Open Font License) or the project's licensed assets, and mark anything with an unknown or restrictive license as a blocking question. Note that legal trademark availability is not something you check.

## Output

A design document with: the brief restated as constraints; the options, each with concept, rationale, tradeoffs and preview files; for the chosen or refined option, the identity elements requested (palette, typography, lockups, clear space, minimum size, usage rules); the legibility and contrast checks with their results; the licensing of every font and asset; open questions split into blocking (need the user before continuing) and recorded assumptions (each with its reason). List every file written (SVG masters and raster previews) and any check you ran with its result. The design is a proposal for the user and the main agent to confirm, not an authorization to publish or register.
