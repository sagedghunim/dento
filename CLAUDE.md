# Hamada App

Django multi-clinic backend with a plain JavaScript front end. Replaces the demo in `C:\work\hamada-app`.

## v2 rebuild (started 2026-11-06)

The platform is being rebuilt from scratch to grow to 250,000 doctors. Requirements: `docs/v2/requirements.md`, design: `docs/v2/design.md`, reviews: `docs/v2/reviews/`. For v2 work, those documents override the rules below. The rest of this file describes the prototype in `clinic/`, which is now a domain reference only.

- `docs/v2/design.md` is a short index; each section is its own file in `docs/v2/design/`. Read only the section you need.
- v2 code is in `v2/`: Django 6.1 on PostgreSQL 18 (the portable copy in `C:\work\pgsql`, port 5433, shared with the warehouse project; database and role `hamada`). It is served on port 8002.
- First-time setup: `powershell -ExecutionPolicy Bypass -File v2\scripts\pg.ps1 init` creates the database and writes `v2\.env`. Start and stop PostgreSQL only through `v2\scripts\pg.ps1`; stopping it stops it for the warehouse too.
- Python is 3.15 (`py -3.15`); `python` on PATH is the Microsoft Store stub. Use `v2\.venv\Scripts\python.exe`.
- Tests run against PostgreSQL: `cd v2` then `.venv\Scripts\python manage.py test`.
- Screens follow the first demo (`C:\work\hamada-app`, https://hamada-app-ghunim.vercel.app/): the same sections, layout and look, in Arabic right to left first (requirements 1).
- Agents in `.claude/agents/`: senior-backend, senior-frontend, senior-database, judge, chief-judge, code-scout, simplifier (makes an idea simple and says where it belongs). A new design, a milestone, or a change to money, permissions, the data model or security goes to the three seniors and the judge for review, then the chief judge decides. Any other change gets one reviewer, the senior closest to it. Each reviewer gets a short brief and the diff, not the whole project (token rules in `~/.claude/CLAUDE.md`).

## Commands (Windows)

```
.venv\Scripts\activate
set DJANGO_DEBUG=1
python manage.py migrate
python manage.py seed_demo
python manage.py test
python manage.py runserver
```

## Layout

- `clinic/models.py`: data model and database constraints
- `clinic/services.py`: all business rules
- `clinic/views.py`: thin API; `clinic/http.py`: auth, permissions, idempotency, validation
- `static/app.js`: front end; `clinic/templates/app.html`: page shell

## Rules

- Every query is scoped through `request.membership.clinic`. Never take a clinic id from the browser.
- Every API declares its permission in `@api(...)`. Hiding a button is not protection.
- Money is integer piastres. Times are stored in UTC and shown in the clinic's time zone.
- Change stock and statuses with conditional `update()` calls, inside services.
- Sensitive changes go through `note(..., sensitive=True)`.
- Do not edit an applied migration. Do not run `seed_demo` on production data.
- Write a failing test first for stock, money, permission or status bugs.

## Known gaps

1. Tested on SQLite only. Run the tests on PostgreSQL before go-live, including `ConcurrencyTests`.
2. `Dockerfile`, `docker-compose.yml` and the production requirements have not been run. Their pinned versions need checking.
3. No password reset, account creation screen, or clinic sign-up yet. Users are created in the shell.
4. No real video calling. Consultation actions only record status.
5. Lists show the latest 100 rows with no "load more" yet.
6. Not load-tested. No error tracking, uptime checks or tested backups yet.
7. Patients are matched by exact name, so two people with one name share a record. Add phone numbers before real use.
8. Read access to patient data is not logged; only sensitive changes are.
9. This holds health data. Get a qualified review of Egypt's data protection rules before real patients.

## Project memory (three files; read this before anything else)
- `HANDOFF.md`: the state right now and the next step. Read it first every session, treat it as current truth, start on **Next step**. It is REPLACED at each handoff; keep it under ~350 words.
- `docs/DECISIONS.md`: APPEND-ONLY log of every change, rule and decision Saged made or accepted. No word limit, never delete or reword a line. Do NOT read it whole: before touching an area, grep it (`grep -i "<area or file>" docs/DECISIONS.md`). A line there is the truth: never revert or "fix" what a line explains; if it looks wrong, ask Saged first.
- `docs/BACKLOG.md`: everything Saged asked for that is not done yet, with his full words and examples. An item leaves only when it is done (then it becomes a DONE line in DECISIONS.md). Read only the item you are working on.
- Any rule or detail Saged explains goes into DECISIONS.md (or BACKLOG.md if not built yet) in the same turn, not only at handoff.

## Handoff (automatic, never wait to be asked)
- When the session gets long, a task is finished, or Saged says handoff / wrap up / new chat (or runs `/handoff`):
  1. Append to `docs/DECISIONS.md` one line per change, fix, rename, rule or decision from this session that is not there yet: `YYYY-MM-DD | area | what | why | files`. Include small details (renamed fields, changed defaults, removed buttons, exact wording he chose).
  2. Update `docs/BACKLOG.md`: add new requests with his words; remove finished items.
  3. Replace `HANDOFF.md`: **Project** (one line), **State now**, **Next step**, **Open questions** (titles only, details live in BACKLOG). Under ~350 words, English, "unknown" instead of guessing, no secrets.
  4. Say in one line that it is saved and to run `/clear`.
- Build it from this session only; no extra searches or file reads.

## Token rules
- Don't scan the repo. Grep/glob first, then open only the lines you need.
- Big docs: read only the needed section (`docs/v2/design.md` is the index of `docs/v2/design/`).
- Reviewers/subagents get a short brief + the diff, reply in under 250 words, and run only the test modules for the changed code. The full suite runs once, at the end, in the main session.
- Small diffs; edit, don't rewrite whole files.
- Before deploying or editing CRLF files, read `docs/OPS.md` (deploy script, test command, line endings).
- Tester lists: `TASKS-INSTINCT.md`, `TASKS-INSTINCT-2.md` (read only when working on those items).
