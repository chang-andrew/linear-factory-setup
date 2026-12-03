---
name: task
description: The factory's general plan + implement workflow (task), for tickets the owner writes in any project of the team. Its kind labels (task:build, task:spike), how a ticket is handed over, the stage table, and the outcomes a ticket can end in. Read it, with the factory skill, before running task-plan or task-implement, or when handing a ticket to the factory by hand.
---

# task: general plan + implement

task is two stages of agent work, each a `task-*` skill, that take a ticket the owner wrote, research it, write a
spec and build it. The stages run on the [`factory`](../factory/SKILL.md) skill's mechanics: status names, claiming,
the shared review caps, comments and rejections, holding, failed runs, session links, and the shared steps of spec
and code stages. This file holds what's specific to task.

Nothing upstream generates these tickets. The owner writes them like any other ticket, in any project of the team,
and hands one over by adding a kind label.

## Linear names

The team in `factory.toml`, no project: the scope is the whole team (`factory` skill, Scope).

**Labels.** The kind labels are the single-select group `task` (Linear shows `task:build`). Their IDs are in
`factory.toml`'s `[kinds]`.

| Label   | `[kinds]` key | Ticket                                               |
| ------- | ------------- | ---------------------------------------------------- |
| `build` | `build`       | Research, a spec, then a PR                          |
| `spike` | `spike`       | Research only: the written answer is the deliverable |

**Comments** start with `**task-<stage>:**`.

## Handing a ticket over

1. Write the ticket as you would for a person: what and why, constraints, and links (a spec doc, a PR, an error, a
   Slack thread pasted in). Saying what done looks like gets a better spec.
2. Add `task:build` or `task:spike`.
3. Move it to Todo. Comments added before pickup steer the run.

Only the owner hands a ticket over (moves it to Todo with a `task` label). Agents never create task tickets: a spec
that leaves work out lists it under Follow-ups for the owner to file.

## Stages

| Skill                                          | Picks up                  | Claims by moving to | Skips the run while | Ends at                                      |
| ---------------------------------------------- | ------------------------- | ------------------- | ------------------- | -------------------------------------------- |
| [`task-plan`](../task-plan/SKILL.md)           | Todo + `build` or `spike` | Speccing            | Review Spec is full | Review Spec, assigned to the owner           |
| [`task-implement`](../task-implement/SKILL.md) | Spec complete + `build`   | Implementing        | Review Code is full | Review Code with a PR, assigned to the owner |

Review Spec and Review Code are queues every workflow shares, each with one cap (`factory` skill, "Review queues").
`task-plan` lists Todo once per label (`list_issues` takes one) and merges the two lists before taking the highest
priority, then the oldest (one ticket per run, `factory` skill, "A run").

**The owner's gates.** Handing a ticket over; Review Spec → Spec complete for a build spec; Review Spec → Done for a
spike's answer; and merging PRs. To build what a spike recommends, they swap its label to `task:build`, comment which
option, and move it back to Todo: `task-plan` revises the answer into a build spec.

## Outcomes

Every ticket `task-plan` takes ends in Review Spec with one document, `Spec: {ticket title}`, in one of four forms
(`task-plan`, Templates). Later rounds revise that same document, so it can start as questions and become a spec.

| Outcome       | When                                                 | The owner then                                        |
| ------------- | ---------------------------------------------------- | ----------------------------------------------------- |
| Spec          | A `build` ticket clear enough to choose a change     | Spec complete to build it, or back to Todo to revise  |
| Answer        | A `spike` ticket                                     | Done, back to Todo to dig further, or swap to `build` |
| Questions     | The ticket can't be specced without their call       | Answers in a comment and moves it back to Todo        |
| Nothing to do | `main` already does it, or the bug doesn't reproduce | Cancel, or back to Todo if it was misread             |
