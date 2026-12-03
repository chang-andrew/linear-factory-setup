# Project

What the factory's stages need to know about this repository. Fill in each section; the `factory`, `task-plan` and
`task-implement` skills read it. The examples in comments are a Python + TypeScript app's; replace them with yours.

## Repository

`your-org/your-repo` <!-- {repo} in the skills: GitHub owner/name, for permalinks, PRs and the evidence branch -->

Default branch: `main`

## Setup

Run once per session, before the first gate. Must be safe to run twice, and exit non-zero with why on failure.
Delete this section if the gates need no setup.

```bash
# scripts/dev-setup.sh          # e.g. start Postgres, install deps, write env vars
```

## Gates

Every command must pass before a PR opens. Add the ones for what the change touched.

```bash
# uv run pytest                                  # tests
# uv run ruff check . && uv run ruff format --check .
# npm test && npm run typecheck && npm run lint  # if frontend/ changed
# uv run python manage.py makemigrations --check --dry-run   # "No changes", unless the spec's Migration calls for one
git diff origin/main --stat -- pyproject.toml uv.lock package.json package-lock.json
                                                 # empty, unless the spec's New dependencies names the package
```

## Conventions

The skills to follow when you touch an area. Both stages read them: `task-plan` so the spec fits them,
`task-implement` while building.

| Area              | Skill                                   |
| ----------------- | --------------------------------------- |
| <!-- backend -->  | <!-- `.claude/skills/be-convention` --> |
| <!-- tests -->    | <!-- `.claude/skills/be-testing` -->    |
| <!-- frontend --> | <!-- `.claude/skills/fe-convention` --> |

Running the app (for reproductions and screenshots): <!-- the `run` skill, or `npm run dev` on :5173 -->

## Research sources

Where `task-plan` looks besides the code and the web. Delete what you don't have.

- Spec docs: <!-- a Notion database URL, or docs/specs/ -->
- Production signals: <!-- Sentry / Better Stack / Datadog, via their MCP connectors. Never write to prod. -->
- Hosting and services: <!-- Render, Cloudflare, Resend, … (their docs bind what a spec can propose) -->

## Pull requests

- Title: `{type}({area}): {what the change does} ({TEAM}-{n})`, the type one of `feat`, `fix`, `refactor`, `perf`,
  `chore` or `docs`.
- Template: <!-- `.github/pull_request_template.md`, or delete this line to use task-implement's -->
