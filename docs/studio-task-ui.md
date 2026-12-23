# ST-UI · Project workspace

## Acceptance plan

Baseline 4bf04d4, 2026-12-23. Frontend only. No change to authentication, API contracts, permissions, retention, migrations, planner, accounting, or calculations. Original Studio and local-tables profiles keep their own capabilities. Existing failures and release holds stand.

- Seven stable task destinations and an account menu. Home greets the signed-in user and shows only authorized projects. No sample gallery. Create goes to a project with a file chooser and question area. Settings, language, recovery when enabled, retention and sign-out remain reachable. The existing authentication shell stays in place.
- Check desktop and narrow layouts including English and Chinese, keyboard and dialog dismissal, project switching, account menu, no page overflow and no remote resources. Compare against the approved light navigation, orbital illustration, serif headings, roughly 210px rail, 14–15px body, and project-scoped analysis sheets. Visual match is a design check, not human acceptance.
- Run the existing Workspace and Studio Node suites unchanged. Use isolated loopback and synthetic fixtures for ordinary Studio (CSV and XLSX, mapping, source version, chart, follow-up, history, pins and evidence) and raw tables (import, questions, saved revision, reports, deletion). Validate that previous report links still reopen. Keep failure and rerun outcomes separate. No testing in a user's account, no production or paid calls.
- A check only passes when its original asserted behavior holds. Record skipped and blocked cases. Human review is still open. No main promotion.

## Implementation and test record

The logged-in route remains `/studio/`. Authentication, recovery and the retention workspace continue to use the existing application. The navigation shell loads only local SVGs, modules and styles. Home and Projects open a project, Data library and Data checks are scoped to it, Analysis studio owns questions and result tabs, and Reports and History reuse the existing authorized records. Open Account for Settings or sign-out. Synthetic practice files in monthly Studio moved into the data library.

The browser keeps display preferences on this device. Data and report authorizations are checked by the existing service. The view retains the selected raw revision and question in memory while switching tasks. It discards that selection when the project or revision changes. Reopening a previous result reads history and does not submit another question. An unavailable selected revision requires a new choice. Project navigation discards the old mounted panel so delayed polling cannot render into the replacement. No server, schema, authentication, planner, calculation or export code was modified.

### Checks on synthetic data

- `node --test frontend/workspace/tests/*.test.js frontend/studio/tests/*.mjs` passed 221/221, including eight new task UI cases. The existing Studio and local-tables Python tests passed 17/17 with `python -B -m unittest discover -s tests` separately using `-p 'test_studio*.py'` and `-p 'test_local_tables.py'`.
- `scripts.verify_tables.test_browser()` passed on 6,001 CSV rows, three questions, independent sum and panel checks, page reload and logout.
- `python -B -m scripts.verify_foundation browser <fresh-path>` initially failed in both formats after the insights step. Collapsing the record hid the expected linked amount. The follow-up record now opens at the selected result. CSV passed all eight milestones on the second pass. XLSX encountered a validation worker failure at upload on that pass. The unchanged XLSX journey in a clean profile then passed all eight, including the 1,130.00 inherited selection, report pin/restore, 300.15 revision difference, search, reload, keyboard activation, stale response isolation and logout. The worker failure is retained as intermittent, with no change to the worker or timeout.
- `python -B -m scripts.verify_foundation pair-ui <fresh-path>` passed both CSV and XLSX for order/settlement matching, differences and historical re-open.
- A separate Chrome walk-through on loopback 8836 used fresh PostgreSQL instances and accounts. At 1440 and 390 CSS pixels the inspected pages fit the viewport. It checked seven fixed destinations, profile menu, Escape, Chinese and English settings, creation and switching projects, CSV upload, question submission and sign-out in both profiles. Independent calculations matched 170.98 USD over 216 positive orders from the 339-row fixture and 4,446.00 USD for 2024-12 from the monthly fixture.

- In the extended monthly walk the first rapid confirmation timed out with zero uploads. A mapping form could appear before the trailing identity check completed, so a fast submit would be ignored by the busy-state guard. The mapping and reconciliation forms now open after the shared final session check and rendering. The same walk and the CSV reconciliation case were repeated with the guard and assertions intact.
- Extended both walks to 21 viewport checks per profile, including the library, checks, history, reports, project list, mobile navigation and an empty second project. Raw Studio preserved a language-switch draft, reopened the first of two results from History without a third analysis, downloaded a PPTX with a slide entry, and deleted the disposable revision. Monthly Studio re-opened a pinned report, inspected quality counts and verified masked preview cells. Deck content fidelity, full time-based expiry, production deployment and human sign-off were outside this walk.

### Local handoff

The two existing loopback deployments were checked for HTTP and matching static assets only. Port 8846 is the private raw-table experience with one-hour table access. Port 8826 retains the original account and monthly history. Logins are separate. No new remote resources, external model requests, account fixtures on either existing deployment, or backend modifications. All existing product holds remain in place. To roll back the UI, restore only the Studio files from the pre-change revision and reload the browser.
