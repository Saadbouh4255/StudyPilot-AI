# StudyPilot AI — Mobile UI/UX Redesign Report

Date: 2026-12-14 · Branch: `ui/ux-premium-polish` (desktop preserved; changes
are scoped to ≤900px / ≤690px media queries plus targeted JSX a11y fixes)

## Method

- Chrome DevTools device emulation (390×844 primary; sweeps at 320/360/414/
  768/1024/1440), DOM geometry measurements (bounding rects, scrollWidth vs
  clientWidth, computed styles) and accessibility-tree snapshots. **No
  screenshots were captured** (per instructions) and **no physical device**
  was used — results are viewport-emulation evidence, not real-device proof.
- Authenticated pages were audited locally with a temporary local-only
  account seeded with a copy of the production `c2` analysis (local SQLite
  only; deleted afterwards). Production was audited logged-out (auth
  screens) — the owner's production account/courses were never touched.
- **Zero AI calls** were made for this redesign: no uploads re-analyzed, no
  quiz/tutor/DNA generation triggered. All measurements are layout-only.

## Mobile problems discovered (measured @390px)

1. **Course Overview horizontal overflow** — `.course-content-grid` keeps
   two columns at every width (`grid-template-columns:1.1fr .9fr`, no media
   query). The "Key concepts" card started at x=325 and ended at 610px;
   page scrollWidth = 610px at a 390px viewport.
2. **Tutor composer hidden behind bottom nav** — sticky `.chat-form`
   bottom:827px vs mobile-nav top:771px (overlap ≈56px; Send button under
   the nav). Same class of bug: `.main-content` bottom padding 18px vs
   73px fixed bottom nav → page footers/forms obscured at scroll end.
3. **Drawer gaps** — open/backdrop/nav-item close worked, but: Escape did
   not close; focus was not moved into the drawer or returned on close;
   background scrolled (no scroll lock); toggle had no `aria-expanded`.
4. **Processing page** — progress track had **no CSS rule at all** (bar
   effectively invisible); the "updates automatically" reassurance was
   duplicated (page heading + card); stage text duplicated with the % line.
5. Long-content risks verified/now guarded: source quotes and code/table
   content needed explicit wrap/scroll containment in their own boxes.

Pages measured clean before changes (390px, scrollW == viewport):
Dashboard, My courses, Add-course/upload panel, Revision notes, Practice
quiz (stored fixture), Knowledge DNA, Mistake Detective, Progress, Search,
Study plan, AI Tutor shell, Teach Back, Exam Rescue, Offline/Export,
Preferences. Existing mobile layer already provided 44-52px touch targets,
single-column stats/tools grids and a safe-area-aware bottom nav.

## Redesign decisions

Preserve the existing identity exactly (palette, typography, dark sidebar,
bottom nav). Mobile becomes *intentional* through structure, not repaint:

- **Navigation**: desktop sidebar becomes a proper drawer ≤850px —
  width `min(280px, 85vw)`, own scrolling with overscroll containment,
  backdrop, scroll lock, Escape close, focus in/out, `aria-expanded`,
  RTL-correct side (verified: closed x=390, open flush right x=110 @390).
  Bottom nav stays (compact, 56px targets, safe-area padding) and content
  now clears it everywhere (main bottom padding + composer sits above it).
- **Course pages**: content grid collapses to one column ≤900px; overview
  cards, concepts, quotes wrap inside their cards. Processing page: one
  reassurance message, full-width 10px progress track with real backend
  %/stage (polling logic untouched), failure state unchanged.
- **Tutor**: composer sticks above the bottom nav (clearance measured 0px
  overlap after fix); messages/code/tables contained in their bubbles.
- **Forms**: 16px inputs ≤690px (blocks iOS focus zoom), buttons already
  ≥44px kept, tabs scroll horizontally with 44px targets.
- Reduced-motion: progress transition disabled under
  `prefers-reduced-motion` (existing rules preserved).

## Viewport / language verification (after fix)

- 320 / 360 / 390 / 414 / 768 / 1024(px): `scrollWidth == clientWidth`,
  zero elements crossing the viewport on Overview (the previously broken
  page) and spot-checked pages. 1440px desktop: two-column grid preserved
  (584px + 478px tracks), main bottom padding unchanged (45px) — desktop
  visually unchanged; all new CSS is inside ≤900px/≤690px media queries.
- Arabic RTL @390: `dir=rtl`, drawer on the correct side, no left overflow;
  French long labels measured inside the same containers (seeded course is
  French content).
- Accessibility: drawer Escape + scroll lock + focus return verified in
  Chrome and by regression test; `aria-expanded` on both openers; progress
  bar keeps `role=progressbar` with real aria-valuenow; existing profiles/
  labels untouched.

## Files modified

- `frontend/src/styles.css` — mobile refinement layer appended (grid
  collapse, bottom-nav clearance, composer offset, progress track,
  wrap/containment, 16px inputs); desktop rules untouched.
- `frontend/src/App.jsx` — drawer effect (scroll lock, Escape, focus),
  `aria-expanded`/`aria-haspopup` on openers, duplicate processing
  message removed.
- `frontend/src/App.test.jsx` — 2 regression tests (drawer Escape/scroll
  lock/aria; processing message shown once).

## Tests

- Frontend: **66/66 passed** (`npm test -- --run`), `npm run build` OK.
- Backend (unchanged code, regression confirmation): **290/290 passed**.
- Console: no errors on audited pages after changes.

## Deployment

Frontend-only commit pushed to `ui/ux-premium-polish`; Vercel
auto-deploys and the production domain (assigned to this branch) serves
the new build — verified by asset hash equality between the production
domain and the branch deployment, plus a mobile-emulation pass on
https://studypilot-ai-dusky-chi.vercel.app/ after deployment. No Render/
Supabase configuration was changed; the backend redeploy triggered by the
push was health-checked only (no AI jobs). Production account `saadbouh`
and course `c2` untouched.

## Remaining limitations

- Verification is Chromium device emulation, not physical iOS/Android
  hardware (notch/dynamic-toolbar/keyboard behaviour inferred from
  safe-area + sticky geometry, not observed on a real phone).
- The desktop progress track remains unstyled by design in this change
  (preserve-desktop constraint); on mobile it is now fully styled.
- Between 691-850px the app uses the drawer + topbar pattern (no bottom
  nav) — pre-existing behaviour, kept.
