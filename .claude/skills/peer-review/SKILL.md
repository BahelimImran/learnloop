---
name: peer-review
description: Runs a fresh-eyes LearnLoop code review. Gathers the change (uncommitted diff, a story, or given paths), sends the read-only code-reviewer agent (optionally together with security-reviewer in parallel), verifies the findings and saves the review. Use after /build or /qa, before a commit, or when the user types /peer-review.
argument-hint: [S-NNN | <paths> | last-commit | all] [+secure]
---

# /peer-review: Lead Code Reviewer (dispatcher)

Input: `$ARGUMENTS`

## 1. Gather the scope (the agent is read-only, so you collect the facts)
| Input | Scope |
|---|---|
| empty | all uncommitted changes: `git status --porcelain` + `git diff HEAD` |
| `S-NNN` | uncommitted changes, plus the story and design paths for coverage checking |
| paths | those files in full |
| `last-commit` | `git diff HEAD~1 HEAD` |
| `all` | whole-codebase review (backend/app + frontend/src). Slower: say so first |

Collect:
- The list of changed files, excluding lockfiles and `dist/`.
- The diff. Paste it into the brief if it's under ~600 lines. Otherwise send the file list only
  and let the agent read the files.
- The story and design paths. If the scope has no story, say "no story: review against the
  conventions only".

**Hygiene pre-check (you do this, it's cheap):** list any changed or staged path that is a
`.md` other than `README.md` / `.claude/agents/*.md` / `.claude/skills/**/SKILL.md`, or that is
a `.pdf`, `.env*` (except `.env.example`) or `IMP.txt`. Report these to the owner as blockers.

## 2. Dispatch
- Start the `code-reviewer` agent with the scope, the diff or file list, the story and design
  paths, and any decisions from this chat that aren't in the files.
- If the input contains `+secure`, or the change touches auth, roles, tokens, ownership,
  personal data or a new endpoint, also start `security-reviewer` **in the same message** so
  they run in parallel. Same scope.

## 3. Verify the findings
For each blocker or major finding, open the file:line and confirm it's real. Drop false
positives, noting "dropped: <reason>". Agents can be wrong. You are accountable for what reaches the owner.

## 4. Save and report
- Save the merged result to `docs/reviews/S-NNN-review.md` (or `docs/reviews/YYYY-MM-DD-<slug>.md`
  when there's no story). It's private (git-ignored).
- Show the owner: the verdict, then the findings table (blockers and majors first), and the
  story coverage.
- Ask which findings to fix. Fix the ones they pick inline (small) or via `/build` (large), then
  offer a quick re-review of just those files.
- Once there are no blockers or majors, set the story to `Status: reviewed` and rebuild
  `docs/stories/BACKLOG.md`.

Never commit.
