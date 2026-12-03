---
name: task-implement
description: task (general plan + implement) stage 2, run by a routine that the dispatcher fires when tickets wait. Claims one approved task spec (Spec complete + task:build) per run, builds the change on a branch, self-reviews with /code-review, passes the gates in factory/project.md, shows the change working as the spec's Verify says, opens a PR, moves the ticket to Review Code for the owner, and answers the PR's review comments. Also reworks rejected PRs. Use when a routine or a person asks to run the task implement stage, or to implement a task ticket's approved spec.
---

# task stage 2: implement

Read the [`task`](../task/SKILL.md) skill first, the [`factory`](../factory/SKILL.md) skill it builds on, and
`factory/project.md`. This is a code stage: the `factory` skill's "Code stages" holds picking up a ticket, starting
it, building, self-review, gates, screenshots, opening the PR, review comments, rework and stops, with `{stage}` =
`task-implement` and `{kind}` = `task:build`. This file holds the steps in order, the Verify step and the PR's form.
**Never merge, approve, enable auto-merge or dismiss a review.**

Comments start with `**task-implement:**`, on Linear and on GitHub.

## Pickup

The `factory` skill's "Code stages", Pickup: one ticket a run, within the shared Review Code cap, listed across the
team.

## Per ticket

### 1. Start

As the `factory` skill's "Code stages", Per ticket, Start, then:

- **The spec's Agent notes** (`task-plan`'s Spec template):

  | Key                         | Use                                                                |
  | --------------------------- | ------------------------------------------------------------------ |
  | Ticket, Repo commit         | What the spec's permalinks refer to                                |
  | Files                       | Where to start; not a limit                                        |
  | Tests                       | Test modules to add to                                             |
  | Reproduce                   | For a bug: the commands and the output that shows it, for step 2   |
  | Verify                      | What step 7 shows in the PR                                        |
  | Migration, New dependencies | `none`, or what the spec allows. Anything else is a [stop](#stops) |

  A document without these keys (an answer, questions, nothing to do) isn't a spec to build: a [stop](#stops).

- **The ask.** Read the ticket's own description too: the owner wrote the ask there, and the spec is how to meet it.
  The spec's Decisions to confirm stand as written unless the owner's comments change them.

A branch new from `origin/main` starts at step 2.

### 2. Reproduce on main

Only with a Reproduce key. While the branch is still `origin/main`, run its commands and check the output shows what
its `Expect:` says. If it doesn't, the bug may be fixed already or the spec misread it: a [stop](#stops).

### 3. Test first

For a bug, write the test that shows it and watch it fail before the fix. For new behavior, write tests alongside the
change, in the spec's Tests modules.

### 4. Build

As the `factory` skill's "Code stages", Build.

### 5. Self-review

As the `factory` skill's "Code stages", Self-review.

### 6. Gates

As the `factory` skill's "Code stages", Gates.

### 7. Verify

Show the change working as the spec's Verify says, so the owner can judge the PR from its body:

- **Tests:** name the tests added and what each asserts.
- **Commands:** run them on `origin/main` and on the branch (a worktree for main), and keep the output lines that
  differ.
- **Screens:** with the app running (as `project.md` says), capture the same view on `origin/main` and on the branch
  with Playwright at `deviceScaleFactor: 2`, as `{dir}/base/{view}.png` and `{dir}/head/{view}.png`, and publish them
  as the `factory` skill's "Code stages", Screenshots says. Look at each before using it.

Anything that doesn't match what the spec says users will see is a bug to fix, or a stop if it can't be fixed within
the spec.

### 8. Open the PR

As the `factory` skill's "Code stages", Open the PR. Title: as `project.md`'s Pull requests says. Body: its template,
else the [template](#pr-template) below. The summary comment:

```markdown
**task-implement:** PR ready: [#{number} {title}]({PR URL}). {The change in one line.}

- Verify: {what step 7 showed, in a line}
- Gates: {each gate and its result}, self-review ({n} findings, {n} fixed)
- Branch: `{branch}`
```

### 9. Review comments

As the `factory` skill's "Code stages", Review comments. The evidence step to rerun is step 7, then update the PR
body's Verification.

## Rework after a rejection

As the `factory` skill's "Code stages", Rework. A fresh branch starts at step 2. Rerun steps 5 to 7.

## Stops

As the `factory` skill's "Code stages", Stops. Also when the ticket's document isn't a build spec, or the change needs
access the factory doesn't have (a credential, a host): name what's missing.

## PR template

Placeholders are in `{braces}`. Delete an optional section rather than leave a placeholder. End the body with the
attribution lines your session's instructions give.

```markdown
## Summary

{Two or three sentences: the ask, what changed, and why this approach (the spec's reasoning, briefly).}
Ticket [{TEAM}-{n}]({ticket URL}); spec [Spec: {title}]({document URL}).

- {What changed, one bullet per part: the mechanism and its files.}

## Verification

{What step 7 showed: the tests and what they assert, command output on main and on the branch, screenshots as
before | after.}

## Self-review

{`/code-review medium`: each finding, fixed or why not. "No findings" when there were none.}

## Gates

- {Each gate from project.md and its result.}

## Rollout

{Optional: the migration and what it does to prod data, a new dependency, deploy order, a flag.}

## Decisions

{Optional: what the spec left open and how you chose, and any difference from the spec, with why.}

## Revisions

{Optional, after a rejection: one line per round, what changed and why.}
```
