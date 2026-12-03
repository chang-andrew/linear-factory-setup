---
name: factory
description: Shared mechanics for the factory's workflows, whose stage skills hand Linear tickets to each other by status. Where its values live (factory.toml, project.md), status names, kind labels, claiming one ticket per run, named runs, the review-queue caps, comment threads and rejections, holding, failed runs, session links, what scheduled sessions can't do and stalled runs, target repositories, and the shared steps of spec stages (writing and revising a spec document) and code stages (picking up a ticket, branches, gates, PRs, review comments, rework and stops). Read it with the workflow's own skill (task) before running any of its stage skills, or when changing a factory ticket by hand.
---

# Factory

The factory runs workflows: stages of agent work that hand tickets to each other through Linear statuses. Each stage
is a `<workflow>-<stage>` skill. Each workflow has a skill with what's specific to it: its kind labels, the stage
table (pickup and claim statuses, end statuses) and its outcomes. This file holds the mechanics every workflow
shares.

| Workflow | Skill | Stages |
| --- | --- | --- |
| General plan + implement | [`task`](../task/SKILL.md) | `task-plan`, `task-implement` |

To add a workflow: a `<workflow>` skill, its `<workflow>-<stage>` skills, its kinds in `factory.toml`'s `[kinds]`
and queues, and one `[[stages]]` entry per stage (plus a routine for each, see the README).

## Your values

Two files hold everything specific to the repository this runs in. Read both before a run.

- **`factory.toml`** (repo root): the Linear team key (`[linear] team`, the prefix of ticket IDs, written `{TEAM}`
  below), the owner's name (`[linear] owner`), the status names (`[statuses]`), the kind label IDs (`[kinds]`), the
  review queues and their caps (`[[queues]]`), and each stage's pickup status and kinds (`[[stages]]`). Below, a
  status is named by its default (Todo, Spec complete, …); use the name `factory.toml` gives.
- **[`project.md`](project.md)**: the repository (`{repo}`, as `owner/name` on GitHub), the setup command, the gates,
  the convention skills to follow, the research sources, the PR title and template.

## Linear

Agents act through the owner's Linear account, so `assignee: "me"` is the owner and every comment shows them as the
author (see [Comments](#comments-and-rejections)). Every workflow is in the team `factory.toml` names.

**Statuses.** Filter and set them by **name**, never by type: Merged and Done are both "completed", and Speccing,
Review Spec, Spec complete and Implementing are all "started". The dev flow is Backlog → Todo → Speccing → Review Spec
→ Spec complete → Implementing → Review Code → Merged. Done closes tickets outside that flow. Canceled ends any ticket:
never touch a Canceled ticket.

**Scope.** Where a workflow's stages look: the whole team, or one project when its `[[stages]]` entry sets
`project`. Always pass `team`, plus `project` when the stage has one.

**Labels.** Each ticket a stage picks up has exactly one kind label, from its workflow's single-select label group
(Linear shows `<group>:<kind>`, such as `task:build`). Pass label IDs from `factory.toml`'s `[kinds]`, since names can
clash with other teams' labels.

## Review queues

The owner reviews specs in Review Spec and PRs in Review Code for every workflow, so each queue has one cap that all
workflows share (`factory.toml`, `[[queues]]`). A queue's count is its tickets plus the tickets in flight toward it
(its `in_flight_state`, the status the feeding stage claims by), over every kind the queue lists.

Count with `list_issues`, `team`, `state` and `label` (one ID per call), every page, once for the queue's status and
once for its in-flight status per kind, and add them up. Held tickets (no kind label) don't count, nor do the owner's
own tickets outside the factory.

## A run

Every stage that claims tickets takes **one ticket per run**. Runs are fired often (the dispatcher, or the
schedule), so more tickets come from more runs, and each ticket gets a run's whole context.

**Named runs.** A run whose start text or request names a ticket (the dispatcher's
`Started by the factory dispatcher for {TEAM}-123. Named run: work on {TEAM}-123 only.`, or "Run the task-implement
skill on {TEAM}-230") works on that ticket only. It skips steps 2 (the dispatcher checked the cap; a person chose to
go over it) and 3, and in step 4 reads the named ticket. If it isn't in the pickup status with the kind label (another
run claimed it, the owner held it), stop without claiming another: the dispatcher starts one run per waiting ticket,
so taking the next would collide with that ticket's own run. A dispatcher run still does its stage's stalled-runs
check; a person's hand run may skip it.

1. **Session link.** Build it now ([Session links](#session-links)), so every claim carries it.
2. **Cap.** Only for a stage that feeds a review queue (its stage table says which). Count the queue as
   [Review queues](#review-queues) says, right before claiming, and stop if `cap − count` is 0 or less. Two stages
   counting at the same moment can overshoot by a ticket or two; that's fine.
3. **List.** `list_issues` with `team`, the stage's `project` if it has one, `state` (the pickup status name) and
   `label` (the kind label ID). One status can hold several kinds, so always filter by both. Take the highest
   priority (Urgent, High, Medium, Low, then none), then the oldest. Stop if there's none.
4. **Read.** `get_issue` (confirm it's still in the pickup status and still has the kind label; if not, take the
   next one) and `list_comments`, every page. Read the whole thread before deciding anything ([Comments](#comments-and-rejections)).
5. **Claim.** One `save_issue` call: `state` to the claim status and `links` with the session link. Moving the status
   is the lock, so claim right before working, never in bulk ahead of time.
6. **Work**, as the stage skill says.
7. **Finish.** One summary comment, then move the ticket to its end status (and assign it to `"me"` where the stage
   table says so).

**Never touch a ticket in a status your stage doesn't own.** **If the run fails** after a claim, comment what failed
and what was done, and leave the ticket in the claim status. Moving it back would retry the failure on every
scheduled run. The owner moves it back to retry.

**Holding.** A ticket without its kind label is held: no stage lists, claims, moves or comments on it. The owner
holds a ticket by removing its kind label, and releases it by adding the label back.

## Comments and rejections

Every comment an agent writes starts with its stage skill's name in bold, `**<workflow>-<stage>:**`, such as
`**task-plan:** Spec ready.`. Since agents comment as the owner, a comment without that prefix is the owner's.

**Rejecting.** The owner comments, then moves the ticket back: to Todo for a spec, to Spec complete for code. A
ticket is back from a rejection when its thread already has a comment from your stage. Then:

- Their comments after your stage's last comment are the reasons. Address each one.
- Build on your earlier output (the spec document, the branch and PR) rather than starting a second one, unless they
  say to start over.
- In your summary comment, answer their points one by one.

The owner may also comment on a ticket before it's ever been worked, to steer it (for example, "skip the admin
app"). Treat those comments as part of the ticket.

## Session links

Each session posts its own URL on every ticket it claims, so a ticket collects one link per stage.

1. Build it from the `CLAUDE_CODE_REMOTE_SESSION_ID` environment variable, which holds `cse_<X>` for the session
   `session_<X>`: `echo "https://claude.ai/code/session_${CLAUDE_CODE_REMOTE_SESSION_ID#cse_}"`. Don't call
   `get_session`: scheduled sessions don't have it ([Scheduled sessions](#scheduled-sessions)).
2. Post it with `save_issue`'s `links`, `[{url, title: "<skill> session"}]`, in the same call that claims the
   ticket. It shows under the ticket's Resources.
3. If the variable is empty or doesn't start with `cse_` (not a cloud session), post no link and say so in your
   summary comment.

## Scheduled sessions

A session a routine (scheduled task) starts loads only `add_repo`, `subscribe_pr_activity` and
`unsubscribe_pr_activity` from the claude-code-remote MCP: no `create_session`, `get_session`, `list_sessions` or
`send_message`. So no stage starts child sessions or checks on other sessions. Each run claims its ticket and does
the work itself. Every firing (the schedule, or the dispatcher when tickets wait) is a new session, so a long run
overlaps the next one rather than blocking it.

**Stalled runs.** A run can't see whether an earlier one is still working, so a stage with a stall time checks its
kind's tickets in its claim status (in the stage's scope). When a ticket entered that status (`get_issue` with
`stateHistory`: the last entry's `startedAt`) longer ago than the stall time, and its thread has no comment from the
stage since then, comment `**<stage>:** No report from {the newest <stage> session link} in {n} hours since the
claim; the session may have stopped.` Leave the ticket where it is: the owner moves it back to retry. That comment
keeps later runs from repeating it.

## Target repositories

A ticket's target is the repository its work runs on: `{repo}` by default, or another repo the ticket names. A cloud
session reaches GitHub only through its git proxy.

- **Attach it first.** Before the first `git clone` of a github.com repository other than the session's own, call
  `add_repo` with `access: "read"`. For a public repository it attaches nothing and says the proxy already serves it:
  that's success, so do it for every target. Only an authorization or policy error is a refusal.
- **Measure on the target.** A spec or answer measures on the ticket's own target. If `add_repo` refuses, or the
  clone still fails for access, it's a failed run ([A run](#a-run)): comment what failed and leave the ticket in its
  claim status. Never estimate, or substitute a synthetic benchmark, instead.

## Spec stages

A spec stage (`task-plan`) claims Todo tickets of its kind by moving them to Speccing, writes a spec for each as a
Linear document on the ticket, and moves the ticket to Review Spec, assigned to `"me"`. It feeds the Review Spec
queue. The owner approves a spec by moving the ticket to Spec complete, which hands it to the workflow's code stage,
and rejects one by commenting and moving it back to Todo. The stage skill says how to research and gives the spec
template.

- **Checkout.** Run from an up-to-date checkout of `{repo}`'s default branch (`git fetch origin main`, work on
  `origin/main`), and record its SHA: the spec's permalinks
  (`https://github.com/{repo}/blob/{SHA}/{path}#L{a}-L{b}`) refer to it. A spec stage never commits or pushes.
  Scratch work (a trial case, a prototype) stays out of the checkout or is deleted before you finish.
- **The document.** `save_document` with `issue` (the ticket), title `Spec: {ticket title}`, and the body from the
  stage's template. Keep the part for people to about a page: the owner should approve or reject it on its merits,
  never for missing information. Embed a screenshot (`prepare_file_upload`) where a picture shows the issue. The
  template's Agent notes (a collapsible `+++ Agent notes` … `+++` section of `* Key: value` lines) are read by the
  code stage, so keep their keys exactly as written. A spec the code stage builds from always has `Migration`
  (`none`, or why one is needed) and `New dependencies` (`none`, or each package and why): the code stage
  [stops](#stops) on either one the spec didn't name.
- **Every spec ends** with **Revisions** (optional, after a rejection: one line per round, what changed and why) and
  **Decision** (what each of the owner's moves does: Spec complete to build it, back to Todo with a comment to revise
  it, Cancel to drop it), before the Agent notes.
- **Finish.** Comment `**{stage}:** Spec ready: [Spec: {title}]({document URL}). {The proposal in one line.}` (a
  stage with other outcomes names them instead of `Spec ready`). Then one `save_issue`: `state: "Review Spec"`,
  `assignee: "me"`.

**Revising a rejected spec.** A ticket back in Todo whose thread has a `**{stage}:**` comment was rejected
([Comments and rejections](#comments-and-rejections)).

- **Their reasons** are their ticket comments after your stage's last one, plus their comments on the spec document
  (`list_comments` with `documentId`).
- **Revise the same document.** Find it with `get_issue` (`documents`), read it with `get_document`, and update it
  with `save_document` and its `id` (`patch` for small edits). Never create a second one. If they say to start over,
  replace its content. If the earlier round wrote no document, write one.
- Redo only the research their points need.
- Add a line under Revisions. In the summary comment, answer their points one by one, then finish as above.

## Code stages

A code stage (`task-implement`) takes a ticket whose spec the owner approved (Spec complete + its kind), builds what
the spec describes, and opens a PR. The ticket ends in Review Code, assigned to `"me"`. It feeds the Review Code
queue. The owner merges. **Never merge, approve, enable auto-merge or dismiss a review.** They reject a PR by
commenting and moving the ticket back to Spec complete ([Rework](#rework-after-a-rejection)).

A run is one session, from the routine or by hand ("Run the task-implement skill on {TEAM}-230"). It claims one
ticket ([Pickup](#pickup)), builds it ([Per ticket](#per-ticket)), opens the PR, then stays to answer its review. A
scheduled session can't start or check other sessions ([Scheduled sessions](#scheduled-sessions)), so the run does
all of it itself.

Below, `{stage}` is the stage skill's name (`task-implement`) and `{kind}` its kind label. Comments start with
`**{stage}:**`, on Linear and on GitHub. The stage skill adds its own steps (evidence, regression cases), its PR
title and template, and its summary comment. `{n}` is the ticket's number and `{team}` the team key in lower case.

### Pickup

If the Linear tools are missing, stop before claiming anything. A named run ([A run](#a-run), Named runs) skips
steps 3 and 4, and a person's also step 2; the ticket must be in Spec complete with `{kind}`, or the run stops.

1. **Session link** ([Session links](#session-links)).
2. **Stalled runs** ([Scheduled sessions](#scheduled-sessions)): Implementing + `{kind}`, stall time 6 hours.
3. **Cap.** Count the Review Code queue as [A run](#a-run) says. Stop if `cap − count` is 0 or less.
4. **List** Spec complete + `{kind}` ([A run](#a-run)), highest priority first, and take the first. Stop if there's
   none.
5. **Read** it (`get_issue` with `documents`, every page of `list_comments`), then **claim** it: one `save_issue`
   with `state: "Implementing"` and your session link (`title: "{stage} session"`).
6. **Pick its branch.** An earlier round's branch is on `origin`:
   `git ls-remote --heads origin 'refs/heads/claude/{team}-{n}-*'`, leaving out `claude/{team}-{n}-evidence`. Keep
   the newest of them, unless the owner closed its PR or says to start over: then that name plus `-2` (or the next
   number). With none, `claude/{team}-{n}-{slug}`, the slug 2 to 5 words of the ticket's title in kebab case
   (`claude/eng-217-decorator-only-change`).

Then build it, as [Per ticket](#per-ticket) and the stage skill say.

### Per ticket

The stage skill lists its steps; these are the shared ones.

**Start.**

- **The spec.** The ticket's `Spec: …` document (`get_document`), and the owner's comments on it (`list_comments`
  with `documentId`): an approval can come with conditions ("ship it without the TypeScript half"), and those win
  over the spec. No spec document is a failed run. Read its Agent notes; the stage skill says what each key is for.
- **The repo.** Work on the branch from [Pickup](#pickup)'s step 6: `git fetch origin main`, then check it out if
  it's on `origin`, else `git switch -c {branch} origin/main`. Keep scratch files in `/tmp/{stage}/{TEAM}-{n}/`,
  never in the checkout. Shell variables don't carry over between tool calls, so run each code block in one call;
  each sets its own.
- **Where the branch stands.** A branch new from `origin/main` starts at the stage's first step. One that's already
  on `origin` holds an earlier round's work: read its commits (`git log origin/main..`) and continue from there. With
  a `**{stage}:** PR ready` or `Stopped` comment in the thread, it's a [rework](#rework-after-a-rejection); otherwise
  an earlier run stopped, and you finish its work.

**Build.** Build what the spec proposes, following the convention skills `project.md` lists for what you touch,
with tests in the spec's Tests modules. If the spec's mechanism turns out not to work, a different one of the same
reach is fine: say why in the PR's Decisions. One that widens the reach or changes the approach is a
[stop](#stops). Commit as you go, with the attribution lines your session's instructions give.

**Self-review.** Run the `code-review` skill on the branch, `/code-review medium {branch}`; it starts reviewer
subagents. Fix each real finding. For one you don't fix, keep a line for the PR's Self-review: the finding and why.
If the fixes were more than small, review again.

**Gates.** All must pass before the PR. Never skip, disable or loosen a test to get there.

First bring the branch up to date, so the gates and the stage's evidence run on the commits the PR will have:
`git fetch origin main`, then rebase onto `origin/main` if the branch isn't on `origin` yet, else merge `origin/main`
in. Never force-push.

Then run `project.md`'s **Setup** (if it has one) and every command in its **Gates**. If setup fails, it's a
[stop](#stops) with its error: never skip a gate or report it as not run. A test that fails the same way on
`origin/main` in this container is the environment's: name it in the PR. Anything else is yours.

**Screenshots.** Before and after screenshots go to the ticket's evidence branch, `claude/{team}-{n}-evidence`,
which holds PNGs only and never merges, so nothing binary reaches `main`. The PR's images load from it for anyone who
can read the repository, at `https://github.com/{repo}/raw/claude/{team}-{n}-evidence/{sha7}/{base|head}/{file}.png`,
`{sha7}` being the branch's HEAD when they were taken. With the PNGs in `{dir}/base/` and `{dir}/head/`:

```bash
SRC={dir}; E=/tmp/{stage}/{TEAM}-{n}; EV=$E/evidence; B=claude/{team}-{n}-evidence; H=$(git rev-parse --short=7 HEAD)
git worktree remove --force $EV 2>/dev/null; rm -rf $EV; git branch -D $B 2>/dev/null
git ls-remote --exit-code --heads origin $B >/dev/null; rc=$?   # 0: it exists, 2: it doesn't, else: retry
if [ $rc = 0 ]; then git fetch -q origin $B && git worktree add -b $B $EV FETCH_HEAD
elif [ $rc = 2 ]; then git worktree add --orphan -b $B $EV
else echo "ls-remote failed ($rc): retry"; exit 1; fi
mkdir -p $EV/$H/base $EV/$H/head && cp $SRC/base/*.png $EV/$H/base/ && cp $SRC/head/*.png $EV/$H/head/
git -C $EV add -A && git -C $EV commit -qm "evidence: {TEAM}-{n} screenshots at $H" && git -C $EV push -u origin $B
git worktree remove --force $EV
```

If the push is refused, or the images don't show on the PR, upload the PNGs to the ticket instead
(`prepare_file_upload`, then `curl -X PUT --data-binary @file` with every returned header), embed the returned
markdown in your summary comment, and in the PR replace the images with a link to that comment.

**Open the PR.** Push the branch (retry network errors up to 4 times, backing off), and open the PR into `main` with
`create_pull_request`, with the stage's title. Body: the template `project.md` names, else the stage's. It must let
the owner review the PR from its description and evidence alone. Apart from the attribution lines, keep model names
out of code, commits and the PR. Then on Linear:

1. `save_issue` with `links: [{url: {PR URL}, title: "PR #{number}"}]` (Linear may also link it from the branch
   name).
2. The stage's summary comment, starting `**{stage}:** PR ready: [#{number} {title}]({PR URL}). {The change in one
   line.}`
3. `save_issue` with `state: "Review Code"` and `assignee: "me"`.
4. `subscribe_pr_activity` on the PR, so its reviews and CI results come to this session. If it says another agent
   is watching, that's an earlier round's session: it lets go at its next PR event (Review comments), such as this
   push's CI result. Subscribe again once that CI run has finished. If it still refuses, say in the summary comment
   that the PR's events go to that earlier session.

**Review comments.** Each PR event arrives as a `<wake reason="external-event">` turn. For each:

- **Check the ticket first** (`get_issue`). Act only while it's in Review Code and the PR is open. Otherwise
  (rejected back to Spec complete, claimed again for a rework, merged or closed), `unsubscribe_pr_activity` and
  stop. The ticket's status is the owner's, and a later run reworks a rejection with fresh context and takes the
  PR's events over.
- **A review or comment from the owner:** address each point. Change the code (commit, rerun the gates the change
  touches, merge `origin/main` in if needed, push), or answer why not. Reply in the thread
  (`add_reply_to_pull_request_comment` for a line comment), starting `**{stage}:**`, naming the commit that
  addresses it. Leave resolving threads to them.
- **CI failed:** read the job's log, fix, push. A flake gets one rerun, noted in a PR comment.
- If a change alters behavior, rerun the stage's evidence step and update the PR body (`update_pull_request`).
- Other bots' comments: address the real ones, as for the self-review.

### Rework after a rejection

The ticket came back through Spec complete, and its thread has a `**{stage}:** PR ready` or `Stopped` comment
([Comments and rejections](#comments-and-rejections)).

- **Their reasons** are their ticket comments after this stage's last one, plus their PR reviews and comments since
  its last push (`pull_request_read`: `get_reviews`, `get_review_comments`, `get_comments`). A revised spec (a new
  Revisions line) counts too.
- **Build on the same branch and PR** (after a stop there's no PR yet: open it as usual), merging `origin/main` in
  first. If they closed the PR or say start over, Pickup named a fresh branch (`-2`): start it from `origin/main` at
  the stage's first step and open a new PR that links the old one.
- Rerun self-review, the gates and the stage's evidence, and update the PR body (`update_pull_request`) rather than
  opening a new PR. Add a Revisions line to the body. In the summary comment, answer their points one by one, then
  finish as in Open the PR.

### Stops

Stop, push the branch as it stands (no PR), comment, and leave the ticket in Implementing (a failed run) when:

- **The change needs a migration the spec's Migration key doesn't call for**, or **a new dependency** its New
  dependencies key doesn't name.
- **The spec doesn't hold:** what it describes is already fixed or not as it says on `main`, or its proposed change
  doesn't work and no change of the same reach does. The stage skill may name more ways.
- **A gate fails** and you can't make it pass without going beyond the spec, or `project.md`'s setup fails, so the
  gates can't run.

```markdown
**{stage}:** Stopped: {what, in a line}. {Why, with the evidence: the command and its output, or the migration or
package and what needs it.} Work so far is on `{branch}` (no PR). To go on, comment what to do and move the ticket
back to Spec complete; to change the spec, move it to Todo.
```

Their answer comes back as a rework: build on the branch.
