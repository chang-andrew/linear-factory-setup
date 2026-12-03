---
name: factory-setup
description: Interactive setup of the Linear + Claude Code factory in a target repository. Asks which repo to set up, connects to Linear to find or create the team's statuses and task labels, copies the factory files in, fills factory.toml, project.md and .env, and creates the stage routines (or says how). Use when the user runs /factory-setup or asks to install or set up the factory.
disable-model-invocation: true
---

# Factory setup

Set up this factory (this repo, `{factory}`) in the user's repository (`{target}`). Work through the steps in order.
Ask with `AskUserQuestion`, a few questions at a time, offering what you found as options. Never guess a value you
can look up. Show what you'll write before writing it, and never commit or push without asking.

`README.md` is the reference for every value: read its Setup and "Where each value comes from" first.

## 1. Target repo

Ask for the repo to set up: a local path (offer the current directory's siblings if they're git repos) and its
GitHub `owner/name` (read `git remote get-url origin` to suggest it) and default branch.

If `{target}` already has `factory.toml`, this is a re-run: read it and the target's `project.md`, and only ask about
what's missing or placeholder.

## 2. Linear

Check the Linear connector works (`whoami`). If its tools are missing, tell the user to connect Linear (`/mcp`, or
the Linear connector at claude.ai settings) and stop until they have.

1. **Team.** `list_teams`, ask which one. Its key is `[linear] team`; `whoami`'s name is `owner`.
2. **Statuses.** `list_issue_statuses` for the team. Map each `[statuses]` key in `factory.toml` to an existing
   status: match by name, and ask about the rest (offer the closest existing ones, or "create it"). The connector
   can't create statuses, so for each one to create, give the user the exact name and type to add in Linear →
   Settings → Teams → {team} → Workflow (Speccing/Implementing: Started; Review Spec/Review Code: Started;
   Spec complete: Unstarted or Started; Merged: Completed), wait for them, then list again to confirm.
3. **Kind labels.** `list_issue_labels` for the team. Find a label group `task` with `build` and `spike`. Offer to
   create what's missing with `save_issue_label` (group: `isGroup: true`, then children with `parent`), scoped to
   the team. Record the two child label IDs for `[kinds]`.
4. **Project filter (optional).** Ask if the factory should only take tickets from one Linear project
   (`list_projects`); if so, set `project` on each `[[stages]]` entry.
5. **Queue caps.** Ask whether 15 per review queue suits them; default yes.

## 3. Files

Copy into `{target}`, without overwriting a file that differs unless the user agrees:

- `.claude/skills/factory/`, `.claude/skills/task/`, `.claude/skills/task-plan/`, `.claude/skills/task-implement/`
  (not `factory-setup`)
- `factory.toml`, `dispatcher/`, `.env.example`

Then:

- **`factory.toml`**: write the values from step 2.
- **`.claude/skills/factory/project.md`**: fill it from the target's code, then confirm with the user. Look at its
  `package.json`, `pyproject.toml`, `Makefile`, CI workflows (`.github/workflows/`) and existing skills to propose
  the setup script, gate commands, convention skills, how to run the app, and the PR title format (from recent
  `git log` subjects). Ask about research sources (spec docs, error tracker, hosting) and delete sections they don't
  have.
- **`.gitignore`**: make sure `.env` is in it.

## 4. Routines and the dispatcher

The dispatcher (`dispatcher/dispatch.py`) is how stages start: it polls Linear every 5 minutes and fires a stage's
routine through its API trigger, once per waiting ticket. It isn't optional, so don't offer a schedule-only setup.

1. **Cloud environment.** The routines run in a cloud environment at claude.ai/code that can run the gates (the
   setup script, network access), with the GitHub app installed on `{target}`. Ask whether it exists; if not, tell
   them what it needs (from `project.md`'s Setup and Gates) and wait.
2. **Routines.** Create one per `[[stages]]` entry with the `schedule` skill: name = stage name, prompt
   `Run the <stage> skill.`, the `{target}` repo, their environment, and the Linear connector attached. Give each a
   slow sweep schedule (every 6 hours): the dispatcher does the real work, and the sweep only lets a stage report
   stalled runs. Never create a paused routine: a paused routine refuses API fires. If the `schedule` skill isn't
   available, give them the README's step 4 to do by hand at claude.ai/code/routines.
3. **API triggers.** These can only be made in the UI. For each routine: open it at claude.ai/code/routines →
   Edit → Add trigger → API → Generate token (shown once).
4. **`.env`.** Copy `.env.example` to `{target}/.env`. Have the user paste each routine's `trig_…` ID and token, and a
   Linear personal API key (Settings → Security & access) as `LINEAR_API_KEY`, into it themselves. Don't ask them to
   paste secrets into the chat.
5. **Check.** Run `python3 dispatcher/dispatch.py run --once --dry-run` in `{target}` and fix everything it reports
   (`no routine: set …`, `no API trigger token in …`, Linear errors) until every stage would fire.
6. **Keep it running.** Ask where the dispatcher should run: this machine (offer a launchd agent on macOS or a
   systemd user service on Linux that runs `python3 dispatcher/dispatch.py run` in `{target}` and restarts it), or a
   server they name (give them the command and the `.env` it needs). Set it up only after they agree.

## 5. Finish

Summarize: the files written, the Linear statuses and labels created or mapped, the routines and their links, and
anything still on the user. End with how to hand over a first ticket: write it, add `task:build` (or `task:spike`),
move it to Todo, and the dispatcher fires `task-plan` for it within 5 minutes.
