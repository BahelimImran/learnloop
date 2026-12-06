---
name: secure
description: Runs a LearnLoop security and privacy review (India DPDP aware) using the read-only security-reviewer agent, on the current change, a story, or the whole app before launch. Verifies findings and records them. Use when the user types /secure, before a release, or when a change touches auth, roles, ownership, tokens, personal data or new endpoints.
argument-hint: [S-NNN | <paths> | all | launch]
---

# /secure: security and privacy review (dispatcher)

Input: `$ARGUMENTS`

## 1. Scope
| Input | Scope |
|---|---|
| empty | uncommitted changes (`git status --porcelain`, `git diff HEAD`) |
| `S-NNN` | uncommitted changes plus the story and design (check their privacy section) |
| paths | those files |
| `all` | whole app: `backend/app/**`, `frontend/src/**`, `docker-compose.yml`, `backend/Dockerfile`, `.env.example` files |
| `launch` | `all`, plus a go/no-go list of everything that must be fixed before public launch |

Collect the changed files and the diff (inline if under ~600 lines), exactly as `/peer-review` does.

## 2. Dispatch
Start the `security-reviewer` agent with:
- The scope, the diff or file list, and the story and design paths.
- Decisions from this chat that aren't in the files (e.g. deployment target, whether dev-mode
  token returns are still on).
- For `launch`: "produce a go/no-go list. Every critical/high finding and every launch-relevant
  open KNOWN_ISSUES item is a no-go until fixed or explicitly accepted by the owner."

## 3. Verify
For each critical or high finding, open the code and walk the attack scenario yourself. If you
can confirm it cheaply with a test or a request against the local API, do it and say so. Drop
false positives with a reason.

## 4. Record and report
- Save to `docs/reviews/S-NNN-security.md` or `docs/reviews/YYYY-MM-DD-security.md` (private).
- **Never write open-vulnerability details into tracked files** (code comments, README, `.claude/`).
  New confirmed issues go into `KNOWN_ISSUES.md` (local) with location, severity and fix.
- Show the owner: the verdict, then critical/high first with a one-line attack each, then the
  privacy notes.
- Ask which to fix now. Fixes go through `/build` (or inline for small ones), followed by a re-check.
- If anything implies users outside India, remind the owner that the privacy review must be redone for that country.
