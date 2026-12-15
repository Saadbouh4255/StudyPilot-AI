# Knowledge DNA Fix Report — 2026-12-15

Commit: `21190cf` (+ this report) on `ui/ux-premium-polish`. `main` untouched.
Dependencies added: **none** (hand-rolled SVG; no graph library).

## Original problems (confirmed in code)

- Graph was a **static SVG**: fixed 400×212 viewBox, circles laid out on an
  ellipse, plain `<line>` edges with no direction.
- Node click only called `scrollIntoView` on the matching card below — no
  selection state, no highlighting, no detail synchronization.
- No zoom, pan, search, reset or fit; labels were absolutely-positioned
  HTML spans over a scaled SVG (clipped/misaligned when zoomed).
- No keyboard access to nodes.

## Root cause

Not a bug in one handler — interactivity was never implemented. The graph
was rendered from the same data the API already provided (concepts +
outgoing relations with direction `from = prerequisite -> to = dependent`,
verified against production data semantics, e.g. *Limites des SGBDR ->
Propriétés des bases NoSQL*), but the frontend used it as a picture.

## Implemented solution (`frontend/src/DnaGraph.jsx`, new)

- **Layered layout** from relation depth (prerequisites left, dependents
  right; cycle-bounded; disconnected concepts get their own row position).
- **Selection**: click/tap/Enter/Space on a node selects it (toggle to
  deselect, background click and a Clear button also deselect). Selected
  node gets a ring; prerequisite edges (into the selection) highlight blue,
  dependent edges (out of it) violet, unrelated edges dim; arrowheads show
  direction. `aria-pressed` reflects state.
- **Navigation**: zoom buttons, mouse-wheel zoom at the cursor, drag pan,
  two-finger pinch, Fit and Reset buttons, scale clamped 0.35-3.0,
  arrow-key pan and +/- zoom when the graph is focused.
- **Search**: filters concepts by title; picking a result selects and
  centers the node.
- **Detail panel** (parent `CourseDetail`): name, rendered detail
  (RichText), mastery + evidence, prerequisite chips, dependent chips,
  linked concepts, source quote (only when stored), Practice action when
  mastery requires it. Clicking a concept card selects the same node and
  centers it (bidirectional sync).
- **Resilience**: duplicate/invalid/self relations dropped; missing
  descriptions/quotes render honest fallback copy; empty graph state and
  loading skeleton unchanged. No backend, API, schema or AI changes —
  existing stored DNA data works unchanged.

## Automated tests

- New `DnaGraph.test.jsx` (7 tests): rendering + invalid-edge dropping,
  click select/deselect, edge highlighting classes, keyboard select,
  zoom/reset/fit transform, search select, empty graph.
- Existing DNA tests updated for the new label+card duplication
  (`getAllByText`) and extended (node click updates detail).
- Results (executed 2026-12-15): frontend **74/74 passed**,
  backend **290/290 passed** (unchanged code), production build OK.

## Real Chrome verification — local (seeded copy of production data)

Local-only account seeded with the production `c2` DNA (8 concepts,
7 relations; deleted afterwards). Desktop 1440px and mobile 390px:

- **PASS** nodes render (8) and edges (7).
- **PASS** click node (83 ms to detail update): selection pressed,
  1 prerequisite + 2 dependent edges highlighted, detail panel shows the
  concept's real detail text.
- **PASS** zoom button 0.90 -> 1.125; mouse-wheel -> 1.26; Reset -> fit
  scale; Fit after zoom -> fit scale; drag pan moved viewport +70/+40px.
- **PASS** search "Formats" selects *Formats de données JSON et BSON*.
- **PASS** card click syncs node selection; keyboard Enter selects;
  background click deselects.
- **PASS** network: a single GET `knowledge-dna` on tab open; **zero**
  generation POSTs during all interactions.
- **PASS** mobile 390px: single-column layout, graph 328x340, no overflow.
- **PASS** Arabic (local profile switched): `dir=rtl`, 8 nodes, no overflow.
- Console: no errors.

## Production verification (real site, owner's existing session)

https://studypilot-ai-dusky-chi.vercel.app/ — course `c2`:

- **PASS** graph renders 8 nodes / 7 edges from existing stored data.
- **PASS** node click selects, highlights 1 prerequisite + 2 dependent
  edges, detail panel updates with real content (~150 ms incl. frame).
- **PASS** Zoom-in button changes scale (0.331 -> 0.414).
- **PASS** mobile 390px: 8 nodes, graph 328x340, single column, no overflow.
- **PASS** network: only GETs; one read `GET knowledge-dna`; no POST.
- Production account and data untouched (no generation triggered).

## Performance

- Interaction latency (click -> painted detail): ~83 ms local, ~150 ms prod.
- Graph renders ≤ dozens of SVG nodes; no heavy work per frame; pan/zoom
  are single transform updates. No measurements needed backend-side
  (unchanged; DNA read is one indexed-by-course query).

## AI/API consumption

- This entire fix: **0 Groq/AI calls**. Development/tests used mocks and a
  read-only local copy of existing production DNA data.

## Deployment status

- Vercel: deployment for `21190cf` READY; production domain serves the
  new asset (hash verified equal to local build of the commit).
- Render: backend code unchanged by this fix; service health 200 at
  verification; redeploy triggered for branch alignment (see git log).

## Remaining limitations

- Touch pinch implemented via pointer events (verified by code path and
  desktop pan/wheel; no physical two-finger gesture test on a real phone).
- Graph labels truncate beyond 24 chars (full title remains in the
  detail panel and aria-label).
- Layout is layered by prerequisite depth, not a force simulation —
  deterministic and stable for the ≤21-concept graphs this app produces.
