---
name: task-plan
description: task (general plan + implement) stage 1, run by a routine that the dispatcher fires when tickets wait. Claims one ticket the owner handed to the factory (Todo + task:build or task:spike) per run, researches it in the code, the ticket's links and the web, and writes one Linear document on the ticket (a build spec, a spike's answer, the questions that block a spec, or why there's nothing to do), then moves it to Review Spec for the owner. Also revises rejected or answered documents. Use when a routine or a person asks to run the task plan stage, or to plan or spec a task ticket.
---

# task stage 1: plan

Read the [`task`](../task/SKILL.md) and [`factory`](../factory/SKILL.md) skills first, and `factory/project.md`. This
is a spec stage: the `factory` skill's "Spec stages" holds the checkout, the document, finishing and revising, and
its "A run" and "Review queues" the claiming and the shared Review Spec cap. Claim one Todo ticket with `task:build`
or `task:spike` (`task` skill, Stages) by moving it to Speccing, write one document for it and move it to Review
Spec, assigned to `"me"`.

Comments start with `**task-plan:**`.

## Per ticket

### 1. Gather

The ticket is hand-written, with no Agent notes to read: the ask is in its prose, its thread and its links.

- **The ticket.** Title, description and every comment (the owner's steer). Attachments (`get_attachment`), images
  (`extract_images`) and documents (`get_issue` with `documents`). Its parent and sub-issues.
- **Every link in it.** Linear issues and documents, PRs and issues in `{repo}`, and whatever else the connectors
  this session has can open (docs, error trackers, drives). A link you can't open (no connector, no access) goes in
  the document as a gap, never guessed at.
- **Research sources.** The ones `project.md` lists for the area (spec docs, production signals). A spec that
  already decides the question binds the proposal, or the document says why it shouldn't.
- **Related tickets.** `get_issue` with `includeRelations`, then `list_issues` with `team` and a `query` on the key
  terms, every status, every page: earlier attempts, Merged work in the area, an open duplicate.
- **History.** `git log origin/main` over the paths involved, and their recent PRs.

### 2. Research

- **Today's behavior.** Read the code until you can say what it does now and why, with permalinks. Read the
  convention skills `project.md` lists for the area: the proposal must fit them.
- **Reproduce** a bug where you can: a test, a script, the app (as `project.md` says to run it). Keep the commands
  and the lines of output that show it.
- **The web**, for what the code can't tell you: library APIs and behavior, service limits, prior art. Prefer
  primary docs, and cite each source with its date. Check the installed version in the lockfile before relying on a
  library's docs.
- **Prototype** when it's cheap and settles whether a mechanism works. Do it outside the checkout (a scratch
  worktree) and delete it before finishing: a spec stage never commits.

### 3. Choose the outcome

One of the four in the `task` skill's Outcomes:

- **Spec** (`build`) or **Answer** (`spike`): the usual case.
- **Questions**, only when guessing would waste a build: the goal is ambiguous and readings lead to different
  changes, it needs a product decision, or it needs access the factory doesn't have (a credential, a host). Never ask
  what you can find out yourself or what a sensible default covers: pick the default and list it under Decisions to
  confirm. Each question gets options and your recommendation, so the owner can answer them all in one comment.
- **Nothing to do**: `main` already does what the ticket asks, or the bug doesn't reproduce. Show the evidence (the
  commands and output, the commit that did it) and recommend Cancel.

### 4. Weigh the options

For a spec, or an answer that's a choice: two or more options where there are any, including a smaller version,
compared on how fully each meets the ask, size, risk, upkeep and fit with the code's existing patterns. Prefer the
smallest change that fully meets the ask.

One spec is one PR the owner can review in a sitting. If the ask is bigger, spec the first slice that can ship on
its own and list the rest under Follow-ups. Leave the ticket's priority alone: it's the owner's.

### 5. Write the document and finish

As the `factory` skill's "Spec stages" says, with the outcome's [template](#templates). The finish comment's first
words name the outcome:

- `**task-plan:** Spec ready: [Spec: {title}]({URL}). {The change in one line.}`
- `**task-plan:** Answer ready: [Spec: {title}]({URL}). {The answer in one line.}`
- `**task-plan:** Questions: [Spec: {title}]({URL}). {n} questions block the spec: answer in a comment and move the
ticket back to Todo.`
- `**task-plan:** Nothing to do: [Spec: {title}]({URL}). {Why, in one line.} Recommend Cancel.`

Then one `save_issue`: `state: "Review Spec"`, `assignee: "me"`.

If research can't go on (a tool or connector missing, the checkout won't set up), it's a failed run (`factory`
skill): comment, and leave the ticket in Speccing.

## Revising

As the `factory` skill's "Spec stages" says. Answered questions are reasons too: turn the document into a spec (or
an answer) that applies them, and note the answers under Revisions. A spike swapped to `task:build` turns its answer
into a build spec for the option the owner chose.

## Templates

Placeholders are in `{braces}`. Delete an optional section rather than leave a placeholder. Every form keeps the same
title, `Spec: {ticket title}`, so later rounds revise it in place. Agent notes are read by `task-implement`, so keep
the keys exactly as written.

### Spec

```markdown
{Two or three sentences: the ask, the proposed change, and why it's the right one.}

**Ask**

{What the ticket wants, in your words, and what done looks like. Name any reading you chose between.}

**Today**

{What the code does now and why, with permalinks (https://github.com/{repo}/blob/{SHA}/{path}#L{a}-L{b}). For a bug,
the reproduction: the commands, then the output lines that show it, at most 15.}

**Findings**

{What the change depends on: library or service facts with sources and dates, earlier attempts, related tickets.}

**Proposed change**

{The mechanism in a few sentences, and what users or developers see afterward.}

**Options**

| Option   | Covers                | Cost                            | Verdict              |
| -------- | --------------------- | ------------------------------- | -------------------- |
| {option} | {how much of the ask} | {code, risk, migration, upkeep} | {Chosen, or why not} |

**Risks**

{What else could change or break, and rollout: a migration on prod data, deploy order, a flag.}

**Tests**

{The tests that prove it, and for UI what to check by hand.}

**Follow-ups**

{Optional: work this leaves out, as ticket titles for the owner to file.}

**Decisions to confirm**

{Optional: defaults you picked where the ticket was silent. Approving the spec accepts them.}

**Revisions**

{Optional, after a rejection or answers: one line per round, what changed and why.}

**Decision**

Move the ticket to Spec complete to build it. To revise it, comment and move the ticket back to Todo. Cancel to drop
it.

+++ Agent notes

- Ticket: {TEAM-n}
- Repo commit: {40-character SHA of main that the permalinks refer to}
- Files: {paths to change}
- Tests: {test modules to add to}
- Reproduce: {optional, for a bug: the commands that show it on main, one per line, then `Expect:` and the output
  that shows it}
- Verify: {how task-implement shows the change working in the PR: tests, commands with before and after output, or
  screens to capture before and after}
- Migration: {none | why one is needed}
- New dependencies: {none | each package and why}

+++
```

### Answer

```markdown
{Two or three sentences: the question and the answer.}

**Question**

{What the ticket asks, in your words.}

**Answer**

{The answer with its evidence: permalinks, measurements, sources with dates.}

**Options**

{Optional, when the answer is a choice: the Spec template's Options table.}

**Recommendation**

{What to do next: build an option, file follow-ups, or nothing.}

**Sources**

{Each source with its date.}

**Revisions**

{Optional: one line per round.}

**Decision**

Move the ticket to Done to accept it. To dig further, comment and move it back to Todo. To build the recommendation,
swap the label to `task:build`, comment which option, and move it back to Todo.

+++ Agent notes

- Ticket: {TEAM-n}
- Repo commit: {40-character SHA}

+++
```

### Questions

```markdown
{One or two sentences: what the ticket asks, and why it can't be specced yet.}

**What I found**

{What research settled so far, with permalinks and sources, enough that the answers are informed.}

**Questions**

1. **{The question.}** {Option A: … Option B: …} Recommend {A}, because {…}.

**Revisions**

{Optional: one line per round.}

**Decision**

Answer in a comment (numbered as above) and move the ticket back to Todo; the next round writes the spec. Cancel to
drop it.

+++ Agent notes

- Ticket: {TEAM-n}
- Repo commit: {40-character SHA}

+++
```

### Nothing to do

```markdown
{One or two sentences: what the ticket asks, and why nothing needs doing.}

**Evidence**

{The commands and output, permalinks, or the commit or PR that already did it.}

**Revisions**

{Optional: one line per round.}

**Decision**

Cancel the ticket. If this misreads it, comment what it should do and move it back to Todo.

+++ Agent notes

- Ticket: {TEAM-n}
- Repo commit: {40-character SHA}

+++
```
