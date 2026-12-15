# Sidebar Navigation Audit — 2026-12-15

## Original sidebar inventory (14 items + sign-out)

| # | Label (EN) | Destination (actual) | Component |
|---|---|---|---|
| 1 | Dashboard | view `dashboard` | Dashboard |
| 2 | My courses | view `courses` | CourseList |
| 3 | Search | view `search` | SearchPage |
| 4 | Progress | view `progress` | ProgressPage |
| 5 | AI Tutor | view `tutor` (global) | TutorPanel (course=null) |
| 6 | Study plan | view `plan`, regular mode | PlanPage |
| 7 | Add a course | view `courses` + focus upload/title | CourseList (same page as #2) |
| 8 | Knowledge DNA | first course, tab 4 | CourseDetail DNA tab |
| 9 | Mistake Detective | view `mistakes` (global) | MistakeDetectivePage |
| 10 | Teach Back AI | first course, tutor tab (teach_back) | CourseDetail/TutorPanel |
| 11 | Exam Rescue Mode | view `plan`, exam_rescue mode | PlanPage (same page as #6) |
| 12 | Offline Study Pack | view `exports` + offline focus | ExportPage (same page as #13) |
| 13 | Export center | view `exports` | ExportPage |
| 14 | Preferences | view `preferences` | PreferencesPage |

## Duplicate destinations confirmed

- **Study plan (#6) = Exam Rescue Mode (#11)** — identical page/component;
  only the in-page mode flag differs.
- **Offline Study Pack (#12) = Export center (#13)** — identical page;
  only an initial scroll/focus flag differs.
- **Add a course (#7) → same page as My courses (#2)** with upload focus;
  the courses page already exposes its own "Add course" toggle button.
- Knowledge DNA / Teach Back (#8/#10) open course-workspace tabs — distinct
  destinations, kept. Mistake Detective global page (#9) differs from the
  course-embedded tab (unlocked vs locked course) — kept separate.

## Consolidated sidebar (11 items + sign-out)

| Before | After (EN) | FR | AR |
|---|---|---|---|
| Study plan + Exam Rescue Mode | **Study Plan & Exam Rescue** | Plan d’étude et révision d’urgence | خطة الدراسة والإنقاذ قبل الامتحان |
| Export center + Offline Study Pack | **Export Center & Offline Pack** | Centre d’export et pack hors ligne | مركز التصدير وحزمة دون اتصال |
| Add a course | *(removed; upload lives on My courses page with its own Add course button; dashboard CTAs unchanged)* | | |

Item count: **14 -> 11** (+ sign-out unchanged).

## Preserved functionality

- Plan page keeps both modes; the in-page Regular/Exam Rescue toggle is
  verified reachable and selectable after merging (Chrome prod, FR).
- Export page keeps the full offline pack section (heading "Available
  offline" verified after clicking the merged item).
- `focusCourseTitle` deep behaviour still works from dashboard CTAs;
  Add-course remains one click on the courses page.
- Active state: merged items highlight for any mode of their page
  (`plan`/`exports` active ids simplified); exactly one `.nav-item.active`
  at a time (asserted in tests + Chrome).
- No routes/endpoints removed; back/forward behaviour unchanged (SPA
  view state, no URL routing changes).

## Verification

- Automated: updated sidebar integration test — separate Exam Rescue /
  Offline / Export entries asserted absent, combined entries navigate to
  the right pages with correct active state; full frontend suite 74/74.
- Chrome local: sidebar in EN/FR/AR (combined labels, no duplicates),
  drawer + bottom nav unaffected.
- Chrome production: combined labels present in EN, FR and AR; old
  entries absent; clicking merged items opens the correct pages with the
  exam toggle reachable.
- Zero AI calls for navigation/language switching (network shows only
  preference saves).

## Remaining limitations

- "Add a course" as a sidebar quick-action was intentionally merged into
  My courses; the courses page keeps its own Add course toggle button.
