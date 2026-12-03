# Linear + Claude Code factory

> [!TIP]
> **TL;DR: you don't need to read this.** Clone this repo, open it in Claude Code, and run:
>
> ```
> /factory-setup
> ```
>
> It asks which repo to set up, connects to Linear, creates the statuses, labels and routines, and gets the
> dispatcher running. Come back here only if you want to know how it works or to do the setup by hand.

You write a Linear ticket and add a label. Claude Code cloud sessions research it, write a spec, build it, open a PR
and answer the review. Your work is approving the spec and merging the PR.

```mermaid
flowchart TD
    todo["Todo · task:build or task:spike"]
    speccing["Speccing"]
    reviewSpec{"Review Spec · you"}
    specComplete["Spec complete"]
    implementing["Implementing"]
    reviewCode{"Review Code · you"}
    merged(["Merged"])

    todo -->|task-plan| speccing
    speccing -->|Write a Linear doc on the ticket| reviewSpec
    reviewSpec -->|Approve build| specComplete
    reviewSpec -.->|Comment + move back to Todo| todo
    specComplete -->|task-implement| implementing
    implementing -->|Open PR| reviewCode
    reviewCode -->|Merge| merged
```

**task-plan** researches and writes the spec. **task-implement** creates a branch, runs tests and gates,
self-reviews, opens a PR, and answers PR comments. Spikes stop at the written answer; builds continue to implementation.

- **Linear statuses are the queue and the lock.** A stage picks up tickets in its status that have its label. It
  claims a ticket by moving it, works on it, and moves it on. One ticket per session.
- **Rejecting is moving the ticket back with a comment.** The next run reads your comment, revises the same spec or
  PR, and answers your points one by one.
- **Review queues are capped**: 15 in Review Spec and 15 in Review Code by default. The factory never buries you.
- **Holding a ticket**: remove its `task:*` label and nothing touches it.
- **Spikes** (`task:spike`) stop at a written answer. To build the option you pick, swap the label to `task:build`.

Every stage is a skill in `.claude/skills/` that runs in a Claude Code cloud session started by a **routine**. The
**dispatcher** (`dispatcher/dispatch.py`) starts them: it polls Linear and fires a routine only when a ticket is
waiting, naming that ticket.

## What's here

| Path                                | What                                                                     | You edit it?      |
| ----------------------------------- | ------------------------------------------------------------------------ | ----------------- |
| `factory.toml`                      | Linear structure: team, statuses, label IDs, queue caps, stages          | Yes: your IDs     |
| `.claude/skills/factory/project.md` | Your repo: setup, gates, convention skills, research sources, PR format  | Yes: your process |
| `.claude/skills/factory/SKILL.md`   | Shared mechanics: claiming, queues, rejections, spec and code stages     | Rarely            |
| `.claude/skills/task*/SKILL.md`     | The `task` workflow and its two stages, `task-plan` and `task-implement` | Rarely            |
| `.claude/skills/factory-setup/`     | `/factory-setup`: interactive setup of the factory in your repo           | No                |
| `dispatcher/`                       | The poller that fires routines (Python 3.11+, stdlib only) and its tests | No                |
| `.env.example`                      | Secrets and routine triggers for the dispatcher                          | Copy to `.env`    |

## Setup

**Quick way:** open this repo in Claude Code and run `/factory-setup`. It asks which repo to set up and connects to
Linear to find or create the statuses and labels. Then it copies the files in, fills `factory.toml` and
`project.md`, creates the routines, and gets the dispatcher running. The steps below are what it does, if you'd
rather do them by hand.

Copy `.claude/skills/` (except `factory-setup/`), `factory.toml`, `dispatcher/` and `.env.example` into your repo, then:

1. **Linear.**
   - Make your team's statuses match `[statuses]` in `factory.toml`: Todo → Speccing → Review Spec → Spec complete →
     Implementing → Review Code → Merged, plus Backlog, Done and Canceled. Or rename them in the TOML.
   - Create a single-select label group `task` with the labels `build` and `spike`, and put their IDs in `[kinds]`.
   - Set `[linear] team` (the ticket prefix, e.g. `ENG`) and `owner`.
   - Create a personal API key and put it in `.env` as `LINEAR_API_KEY`.
2. **Your repo.** Fill in `.claude/skills/factory/project.md`: the GitHub repo, a setup script if the tests need
   one, the gate commands, your convention skills, and your PR title format.
3. **A cloud environment.** At claude.ai/code, create an environment that can run your gates (setup script, network
   access). Connect the **Linear** connector, and the **GitHub** app for the repo.
4. **One routine per stage.** At claude.ai/code/routines, create these:
   - `task-plan`, with the prompt `Run the task-plan skill.`;
   - `task-implement`, with the prompt `Run the task-implement skill.`

   Give each one your repo, the environment and the Linear connector. Then for each: Edit → Add trigger → **API** →
   Generate token, and put the `trig_…` ID and the token in `.env`.

5. **Run the dispatcher**, somewhere it stays up (a launchd or systemd service, or a server):

   ```bash
   python3 dispatcher/dispatch.py run --once --dry-run   # what one poll would do
   python3 dispatcher/dispatch.py run                    # poll every 5 min until stopped
   python3 dispatcher/dispatch.py fire --stage task-plan --ticket ENG-12   # one run now
   ```

   Keep each routine on a slow sweep (every few hours) rather than no schedule: a stage reports stalled runs only
   when it runs. Don't _pause_ a routine, because a paused routine refuses API fires too.

6. **Hand over a ticket.** Write it as you would for a person, add `task:build`, and move it to Todo.

### Where each value comes from

| Value                           | Lives in       | Comes from (setup step)                                    | Read by             |
| ------------------------------- | -------------- | ---------------------------------------------------------- | ------------------- |
| `team`, `owner`, status names   | `factory.toml` | Your Linear team (1)                                       | Agents + dispatcher |
| `[kinds]` label IDs             | `factory.toml` | Linear → Settings → Labels → Copy ID (1)                   | Agents + dispatcher |
| Queue caps, stages              | `factory.toml` | Defaults; tune to your review bandwidth                    | Agents + dispatcher |
| Repo, setup, gates, conventions | `project.md`   | Your repo (2)                                              | Agents              |
| `LINEAR_API_KEY`                | `.env`         | Linear → Settings → Security & access (1)                  | Dispatcher          |
| `FACTORY_TRIGGER_<STAGE>`       | `.env`         | The routine's `trig_…` ID (4)                              | Dispatcher          |
| `FACTORY_TOKEN_<STAGE>`         | `.env`         | The routine's API trigger → Generate token, shown once (4) | Dispatcher          |

`<STAGE>` is the stage name in upper case with underscores, as in `TASK_PLAN`. A stage that's missing its trigger or
token is still polled, but never fired. The dispatcher prints `no routine: set …` or `no API trigger token in …` for
it. The agents never see `.env`. In the cloud they act through the Linear connector, as you.

## How a run behaves

- **Named runs.** The dispatcher starts one run per waiting ticket, with
  `Named run: work on ENG-12 only.`, so parallel runs don't collide. You can do the same by hand:
  "Run the task-implement skill on ENG-12".
- **Failed runs** leave the ticket in its claim status (Speccing or Implementing) with a comment that says why. Move
  it back to retry. A run that goes silent gets a "no report" comment from a later run after 6 hours.
- **The dispatcher holds a ticket after 2 starts** if neither run claimed it. That usually means a broken skill or a
  missing connector. Check the session links it printed.
- **Every comment** an agent writes starts with `**task-plan:**` or `**task-implement:**`. Anything else in the
  thread is read as yours.

## Customizing

- **Caps.** Change `cap` under `[[queues]]`.
- **One project only.** Add `project = "…"` to a `[[stages]]` entry.
- **Your conventions.** List your skills in `project.md` → Conventions. Both stages follow them.
- **A new workflow** (for example, one that triages errors into tickets):
  - write a `<workflow>` skill and its `<workflow>-<stage>` skills on top of the `factory` skill;
  - add its kinds to `[kinds]` and the queues they go through;
  - add one `[[stages]]` entry per stage, plus a routine and its `.env` pair for each.

## Limits

- Sessions a routine starts can't start or check other sessions, so each run does all of its ticket's work itself.
- There's no API for a run's status. The dispatcher judges a run by whether its ticket left the pickup status.
- Fires aren't idempotent: a retried fire may start a second session. A routine allows about 30 fires an hour, and
  the dispatcher uses at most 25.
- The agents comment and move tickets as you, since the Linear connector is your account.

## Tests

```bash
python3 -m unittest discover dispatcher
```
