# ST-UX · Project tasks and editable profile

## Acceptance plan · 2026-12-25

Baseline ae20855. Keep the existing account, project and analysis flows, billing, import rules and release holds. Verify in a disposable database with synthetic users and files. Never submit a model request in the active workspace. Each check must pass. Keep first failures and rerun the affected checks after fixes.

- With an empty project, distinguish all five destinations. Offer file upload on Data files, explain upcoming checks on Data checks, allow drafting on Analysis studio, and provide distinct paths to reports and question history. Test navigation, project switching, import, file deletion and the return to an empty project. Preserve the selection and avoid fabricated results.
- The active sheet import button uses the dark primary style with white text. Verify disabled state with no selection, recovery on valid selection, two selected sheets and the final row count. Preserve existing overlap, size and sheet limits.
- Edit a name and choose an avatar color in My profile. Provide live preview, save, dismiss without saving, and validation. Verify the sidebar and greeting, retained analysis draft, reload and login. Only the current account can change its own display name. Reject invalid requests, stale changes, missing authentication, missing CSRF or wrong origin. No password, email, permission or schema edits.
- Run both languages in Chrome on desktop and narrow screens, the existing frontend and backend suites, and direct integration checks against isolated PostgreSQL. Distinguish local regression from user acceptance and production deployment.


## Implementation notes

The five tasks explain their purpose before project creation. For a selected project, wait for the scoped file list before showing a first-upload state. Data files offers drag and drop. Data checks lists upcoming checks. Analysis studio pairs data selection with a draft question. Reports introduces findings and slide export. Analysis history explains how to revisit completed questions. After import, keep the revision selector and distinguish a version without saved answers. Only the appearance of the sheet import action changed. Existing selection and cleaning rules still apply.

The local Studio shell advertises profile editing through a capability marker. The editable name follows registration normalization and the 80-character limit. The authenticated write accepts the original and requested display names only. Lock the user and session in that order, verify authorization and expiry again and reject a changed original name. Reopen the dialog to resolve a conflict. The browser saves only a palette choice under an account-specific preference key. If persistent storage is unavailable, the color lasts for the current page. Refresh only the visible account label, avatar and greeting. Older server processes keep the read-only card until restarted.

## Local verification · 2026-12-25

- `python -B -m unittest discover -s tests` passed 1,230 tests.
- `node --test frontend/studio/tests/*.mjs frontend/workspace/tests/*.test.js` passed 247 tests including bilingual empty states, version selection, deletion, normalization, escaping and browser preference isolation.
- `python -B -m scripts.verify_studio_profile_edit` passed with disposable PostgreSQL, two accounts, a stale edit, invalid bodies, rejected origin and session checks, restart and fresh login. No schema migration.
- Chrome with synthetic accounts in English and Simplified Chinese, at 1440 × 900 and 390 × 844, passed navigation, empty actions, profile preview, cancellation, invalid input, saving with a draft, refresh, color-only changes, sheet selection, disabling and re-enabling import, and two sheets yielding 144 rows. Review caught a long email wrapping across three lines. Reduced spacing and adjusted email wrapping.
- The English desktop and Chinese narrow-screen runs also covered a version without answers, two simulated provider responses per run, history with two saved questions, switching projects and deleting the disposable file. No paid calls. Replay checks UI and routing only. Real user acceptance, model quality and production release remain separate.
