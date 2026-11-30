# OPS — deploy, tests, line endings (moved from HANDOFF 2026-11-28)

## Key paths
- Chains: `v2/clinical/chains.py`, `clinical/migrations/0011_split_plans_into_chains.py`, `clinical/test_chains.py` (13 tests), `web/teeth.py` (chart_context open_plan), `clinical/services.py` (rename_plan), `web/static/js/dialogs.js` (loadPlans, planItemOf), `book.js`, `walkin.js`, `patients.js`, `templates/web/patient.html`, `_visit_rows.html`, `_dialog_book.html`, `_dialog_walkin.html`.
- Tests: `cd v2; export PATH=/c/work/pgsql/bin:$PATH PSYCOPG_IMPL=python; .venv/Scripts/python.exe manage.py test --noinput -v 1` (~13 min; never two runs at once; write to a log and grep `^(Ran|OK|FAILED)|^(FAIL|ERROR):`).
- Deploy: `deploy5.sh` in `C:/Users/TECHNO~1/AppData/Local/Temp/claude/6410da52230ccd69/bfcb25bc-00ac-4ab7-a0a9-231f41c76a0c/scratchpad/`. It archives **main** (commit first), runs `migrate_all` on Neon, then `vercel --prod`. Its key files sit next to it. Afterwards open dento-jet in **Brave** only.
- Neon plan counter (RLS hides plain counts): `plancount.sh` in this session's scratchpad (`.../e48d24e9-2b5f-41e8-8a38-af5075bd3d1b/scratchpad/`). It reads pg_stat_user_tables.
- Line endings: keep each file as in HEAD. CRLF: chains.py, services.py, selectors.py, test_chains.py, dialogs.js, patients.js, _dialog_walkin.html, scheduling/models.py, clinics/team.py. LF: 0011, teeth.py, app.css, patient.html, test_endpoints.py. services.py mixes both (rename_plan is LF). Edit through Python with `newline=''` (or the Edit tool), and check `git diff --stat` for whole-file churn. Git Bash `sed -i` strips CR.

