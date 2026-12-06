---
name: release
description: Lead DevOps Engineer for LearnLoop. Pre-release checks (tests, secrets, git hygiene, production config, migrations), owner approval gate, deploy, smoke test and rollback plan. Also sets up hosting the first time. Only run when the user types /release.
argument-hint: check | setup | deploy | rollback
disable-model-invocation: true
---

# /release: Lead DevOps Engineer

Input: `$ARGUMENTS` (default: `check`)

The runbook lives at `docs/release/RUNBOOK.md` (private, git-ignored): hosting choice, URLs, how
to deploy, how to roll back, where the secrets live (**names only, never values**). Read it first.
If it doesn't exist, hosting hasn't been chosen yet: run `setup`.

## Modes
- `check`: steps 1-3 only, then the go/no-go report. Safe, changes nothing.
- `setup`: first-time hosting (step 0).
- `deploy`: steps 1-6.
- `rollback`: step 7.

## 0. Setup (first time only)
Ask the owner with AskUserQuestion (recommended option first, one line on cost and effort each):
- Hosting for the API + Postgres, and for the static frontend.
- Domain and HTTPS. Email provider for verification and reset mail.
- Backups: managed DB backups, and how long they're kept.

Record the decision as an ADR (`docs/design/adr/ADR-NNN-hosting.md`) and write the runbook.
Production config needs: a strong random `SECRET_KEY`, the real `DATABASE_URL`, `FRONTEND_ORIGIN`
set to the production domain, dev-only token returns **off**, the rate limiter **on**, debug off,
and `VITE_API_URL` set to the production API. Add any new setting **names** to the
`.env.example` files. Don't put secrets in git, and don't write them anywhere I'd echo them.

## 1. Code readiness
- Every story in this release is `Status: reviewed` (check `docs/stories/BACKLOG.md`). List any that aren't.
- Tests: `cd backend && venv/Scripts/python -m pytest -q` (if a suite exists) → must pass.
- Frontend: `cd frontend && npm run build` → must pass.
- Backend imports cleanly with the DB up.
- `/secure launch` has been run since the last change to auth or roles. If it hasn't, say so and suggest it.

## 2. Git hygiene (blocker if any fail)
- `git status --porcelain` and `git diff --cached --name-only`. Nothing staged or tracked is:
  a `.md` other than `README.md` / `.claude/agents/*.md` / `.claude/skills/**/SKILL.md`; a `.pdf`;
  `.env` / `.env.local` / `.env.*` (except `.env.example`); `IMP.txt`.
- `git ls-files` contains no file with a real credential. Grep tracked files for `password=`,
  `SECRET_KEY=` with a non-placeholder value, and private keys.
- Comments containing `??-` are untouched (compare with the last release tag or commit if
  unsure). Never edit them.

## 3. Production config and data
- Each production setting from step 0 is present in the host's config (check names, never print values).
- **Migrations:** if Alembic is set up, list the pending migrations and confirm a DB backup or
  snapshot exists before applying them. If it isn't set up and a model changed since the last
  release, that's a **no-go**: existing tables won't change.
- An admin account plan: `create_admin.py` run once in production, with credentials held by the owner.

**Go/no-go report:** a table of check → ✅ / ❌ / ⚠️ with a one-line reason. Stop here for `check`.

## 4. Approval gate (required)
Show the go/no-go report, the list of stories and use cases going live, any migrations, and the
rollback plan. Ask the owner for an explicit **"deploy"**. Without it, do nothing. Any ❌ needs
the owner to accept it explicitly, by name.

## 5. Deploy
- Commit and tag only if the owner asks (message summarises the stories; tag `vYYYY.MM.DD`).
  Re-run step 2 on the staged files right before committing.
- Follow the runbook's deploy steps exactly. Apply migrations after the backup. Show each command's result.

## 6. Smoke test (production)
- API health: `/docs` loads, and `POST /auth/login` with bad credentials → 401 (not 500).
- Frontend loads at the domain over HTTPS, and login works for a test account per role.
- One core flow: teacher creates a class → student joins → teacher assigns a test → student submits → teacher sees progress.
- No 500s in the host logs. CORS errors absent in the browser console.

Report the results. If anything critical fails, propose a rollback right away.

## 7. Rollback
Follow the runbook: redeploy the previous tag, restore the DB snapshot only if a migration
corrupted data (confirm with the owner first, because it loses newer data), then re-run the smoke test.

## Rules
- Never deploy, push, apply a migration or restore a DB without the owner's explicit go-ahead in this conversation.
- Never print secret values. Never commit private files (see step 2).
- Update `docs/release/RUNBOOK.md` whenever the process changes. Mark the released stories
  `Status: released` and rebuild `docs/stories/BACKLOG.md`.
