---
name: qa
description: Runs LearnLoop QA. Sends the qa-engineer agent to turn a story's acceptance criteria into pytest API tests and a per-role click-through checklist, then verifies the results and reports bugs. Use after /build, when the user types /qa, or asks to test a story or the whole app.
argument-hint: S-NNN | fix #<n> | setup | all
---

# /qa: Lead QA Engineer (dispatcher)

Input: `$ARGUMENTS`

## 1. Scope
- `S-NNN`: test that story. It should be `Status: built`. If it isn't, warn the owner but
  continue if they want.
- `fix #<n>`: regression tests for that KNOWN_ISSUES item (read its entry for expected behaviour).
- `setup`: only create the test infrastructure plus a smoke test (login per role). Do this
  first if `backend/tests/` doesn't exist.
- `all`: run the full existing suite and report. No agent needed: run it yourself.

## 2. Brief the agent
Start the `qa-engineer` agent with:
- The story and design paths (or the KNOWN_ISSUES entry).
- Decisions made in this chat that aren't in the files yet (it can't see our conversation).
- Whether `backend/tests/` already exists (setup vs reuse).
- Which known bugs are expected to fail, so it reports them as known, not new.

## 3. Verify (don't trust the summary)
1. Run the suite yourself: `cd backend && venv/Scripts/python -m pytest -q`. The DB must be up.
2. Skim the new tests. Do they really assert the acceptance criteria (status codes, ownership
   404s, no 500s), or only that something returned?
3. Check that `git status` shows changes only under `backend/tests/`, `backend/requirements-dev.txt`,
   `backend/pytest.ini` and `docs/qa/`. Any change to app code by QA is a violation: revert it and report.

## 4. First-run housekeeping
If test infrastructure was just created, update the "Tests:" line in `CLAUDE.md` "Run locally"
with the real command, and the "Definition of done" if needed.

## 5. Report to the owner
- Pass/fail counts and the command.
- The acceptance criteria coverage table (✅ / ❌ / manual only).
- Bugs found, by severity, each with a suggested next step (usually `/build fix ...` inline).
- The click-through checklist path: `docs/qa/S-NNN-qa.md`. Ask the owner to run it for each role.
- If all automated tests pass, set the story to `Status: tested` and rebuild
  `docs/stories/BACKLOG.md`. Next step: `/peer-review` and `/secure`.
