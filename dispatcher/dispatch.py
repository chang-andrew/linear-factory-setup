#!/usr/bin/env python3
"""Fires the factory's stage routines when Linear has work for them.

Each stage of the factory runs as a Claude Code routine (a scheduled task) whose session claims tickets from
Linear (``.claude/skills/factory``). On a timer, most runs find nothing and still cost a session. The dispatcher
polls Linear instead, and starts one run of a stage's routine per waiting ticket, naming the ticket, through the
routine's API trigger. For a stage that feeds a review queue, it starts only as many as the queue has room for. A
named run works on its ticket only, so runs started together don't collide; it still claims and reports stalled
runs itself.

There is no API to read a fired session's status, so the dispatcher judges a run by its effect: its ticket leaving
the pickup status. A ticket still waiting after the cooldown is started again, and held after
``STARTS_WITHOUT_PROGRESS_LIMIT`` starts, so a broken run isn't started again and again.

Stdlib only, Python 3.11+. Reads ``factory.toml`` (structure) and ``.env`` (secrets) from the repo root.

    python3 dispatcher/dispatch.py run                          # poll every 5 minutes until stopped
    python3 dispatcher/dispatch.py run --once --dry-run         # what one poll would do
    python3 dispatcher/dispatch.py fire --stage task-implement  # one run now; it picks its ticket
    python3 dispatcher/dispatch.py fire --stage task-implement --ticket ENG-7
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
import tomllib
import urllib.error
import urllib.request
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any, Protocol

ROOT = Path(__file__).resolve().parent.parent
CONFIG_PATH = ROOT / "factory.toml"
ENV_PATH = ROOT / ".env"

LINEAR_GRAPHQL_URL = "https://api.linear.app/graphql"
LINEAR_PAGE_SIZE = 100

ROUTINE_FIRE_URL = "https://api.anthropic.com/v1/claude_code/routines/{trigger_id}/fire"
ANTHROPIC_VERSION = "2023-06-01"
ROUTINE_BETA = "experimental-cc-routine-2026-04-01"

HTTP_TIMEOUT_SECONDS = 30

STARTS_WITHOUT_PROGRESS_LIMIT = 2
"""Runs started for one ticket that left it in the pickup status. The ticket is held then: its runs fail before
they claim (missing tools, a broken skill), and more starts would only spend sessions."""

STARTS_PER_HOUR_LIMIT = 25
"""Starts per stage in any hour. The API allows 30 fires an hour per routine; the rest is left for hand fires."""

LINEAR_PRIORITY_NONE = 0
"""Linear's priority for "No priority". The others run 1 (Urgent) to 4 (Low)."""


class DispatchError(Exception):
    """Linear or the routine API refused a request or didn't answer."""


class ConfigError(Exception):
    """factory.toml or .env is missing or wrong."""


# --- Config -----------------------------------------------------------------------------------------------------


@dataclass(frozen=True)
class ReviewQueue:
    """A review status with one cap. Its count is its tickets plus those in flight toward it, over the kinds that
    go through it, across the team. Mirrors the factory skill's "Review queues"."""

    state: str
    in_flight_state: str
    cap: int
    kind_label_ids: tuple[str, ...]


@dataclass(frozen=True)
class Stage:
    """A stage as the dispatcher sees it: where its tickets wait, and the routine that runs it."""

    name: str
    pickup_state: str
    kind_label_ids: tuple[str, ...]
    """The kinds it picks up: a ticket with any of them."""
    project: str | None = None
    """Only tickets in this Linear project, or ``None`` for the whole team."""
    review_queue: ReviewQueue | None = None
    """The queue it feeds; the stage skips its run while that queue is full."""
    trigger_id: str | None = None
    """The routine that runs the stage, from ``FACTORY_TRIGGER_<STAGE>``. Without one it's polled, never fired."""

    @property
    def token_env(self) -> str:
        return f"FACTORY_TOKEN_{self._env_suffix}"

    @property
    def trigger_env(self) -> str:
        return f"FACTORY_TRIGGER_{self._env_suffix}"

    @property
    def _env_suffix(self) -> str:
        return self.name.upper().replace("-", "_")


@dataclass(frozen=True)
class Config:
    team: str
    stages: tuple[Stage, ...]


def load_config(path: Path = CONFIG_PATH) -> Config:
    """Reads the team, queues and stages from factory.toml."""
    try:
        data = tomllib.loads(path.read_text())
    except FileNotFoundError as exc:
        raise ConfigError(f"{path} not found.") from exc
    except tomllib.TOMLDecodeError as exc:
        raise ConfigError(f"{path}: {exc}") from exc
    try:
        kinds: dict[str, str] = data["kinds"]

        def label_ids(names: list[str]) -> tuple[str, ...]:
            unknown = [name for name in names if name not in kinds]
            if unknown:
                raise ConfigError(f"{path}: kind {unknown[0]!r} isn't in [kinds].")
            return tuple(kinds[name] for name in names)

        queues = {
            q["state"]: ReviewQueue(
                state=q["state"],
                in_flight_state=q["in_flight_state"],
                cap=int(q["cap"]),
                kind_label_ids=label_ids(q["kinds"]),
            )
            for q in data.get("queues", [])
        }
        stages = []
        for s in data["stages"]:
            queue = s.get("queue")
            if queue and queue not in queues:
                raise ConfigError(f"{path}: stage {s['name']!r} feeds queue {queue!r}, which isn't in [[queues]].")
            stages.append(
                Stage(
                    name=s["name"],
                    pickup_state=s["pickup_state"],
                    kind_label_ids=label_ids(s["kinds"]),
                    project=s.get("project"),
                    review_queue=queues[queue] if queue else None,
                )
            )
        return Config(team=data["linear"]["team"], stages=tuple(stages))
    except KeyError as exc:
        raise ConfigError(f"{path}: missing {exc}.") from exc


def load_env(path: Path = ENV_PATH) -> None:
    """Loads ``KEY=value`` lines from .env into the environment, without overriding what's already set."""
    if not path.exists():
        return
    for line in path.read_text().splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip("'\""))


def env_value(name: str) -> str:
    """An environment variable, with .env.example's placeholders read as unset."""
    value = os.environ.get(name, "")
    return "" if value.startswith("<") or "xxxxxxxx" in value else value


def with_triggers(stages: tuple[Stage, ...]) -> tuple[Stage, ...]:
    return tuple(replace(stage, trigger_id=env_value(stage.trigger_env) or None) for stage in stages)


# --- Clients ----------------------------------------------------------------------------------------------------


def _post_json(url: str, payload: dict[str, Any], headers: dict[str, str]) -> tuple[int, dict[str, str], str]:
    """POSTs JSON and returns (status, headers, body); HTTP errors are returned, network errors raised."""
    request = urllib.request.Request(
        url,
        data=json.dumps(payload).encode(),
        headers={"Content-Type": "application/json", **headers},
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=HTTP_TIMEOUT_SECONDS) as response:
            return response.status, dict(response.headers), response.read().decode()
    except urllib.error.HTTPError as exc:
        return exc.code, dict(exc.headers or {}), exc.read().decode(errors="replace")
    except (urllib.error.URLError, TimeoutError) as exc:
        raise DispatchError(f"{url} didn't answer: {exc}") from exc


LINEAR_ISSUES_QUERY = """
query FactoryIssues($filter: IssueFilter, $first: Int, $after: String) {
  issues(filter: $filter, first: $first, after: $after) {
    nodes { identifier priority createdAt }
    pageInfo { hasNextPage endCursor }
  }
}
"""


class LinearClient:
    """Reads the factory's tickets with a personal API key (Linear: Settings, Security & access)."""

    def __init__(self, api_key: str, team: str):
        self.api_key = api_key
        self.team = team

    def identifiers(self, *, state: str, label_ids: tuple[str, ...], project: str | None = None) -> list[str]:
        """The team's tickets in ``state`` with any of ``label_ids`` (within ``project``, when given), as
        ``TEAM-n`` identifiers in pickup order: highest priority first (none last), then oldest."""
        issue_filter: dict[str, Any] = {
            "team": {"key": {"eq": self.team}},
            "state": {"name": {"eq": state}},
            "labels": {"some": {"id": {"in": list(label_ids)}}},
        }
        if project:
            issue_filter["project"] = {"name": {"eq": project}}
        nodes: list[dict[str, Any]] = []
        after = None
        while True:
            variables = {"filter": issue_filter, "first": LINEAR_PAGE_SIZE, "after": after}
            page = self._post(variables)["issues"]
            nodes += page["nodes"]
            if not page["pageInfo"]["hasNextPage"]:
                break
            after = page["pageInfo"]["endCursor"]
        nodes.sort(key=lambda node: (node["priority"] == LINEAR_PRIORITY_NONE, node["priority"], node["createdAt"]))
        return [node["identifier"] for node in nodes]

    def _post(self, variables: dict[str, Any]) -> dict[str, Any]:
        status, _, text = _post_json(
            LINEAR_GRAPHQL_URL,
            {"query": LINEAR_ISSUES_QUERY, "variables": variables},
            {"Authorization": self.api_key},
        )
        try:
            body = json.loads(text)
        except ValueError:
            body = {}
        errors = body.get("errors")
        if not 200 <= status < 300 or errors or "data" not in body:
            detail = "; ".join(error.get("message", "") for error in errors or []) or text[:300]
            raise DispatchError(f"Linear refused the query ({status}): {detail}")
        return body["data"]


class RoutineClient:
    """Starts runs of Claude Code routines through their API triggers. Each routine has its own token, generated
    in its API trigger panel at claude.ai/code/routines and shown once."""

    def fire(self, *, trigger_id: str, token: str, text: str) -> str:
        """Starts a run and returns its session URL. Each call starts a new session: there's no idempotency key,
        so a retry after a timeout may start a second one."""
        status, headers, body = _post_json(
            ROUTINE_FIRE_URL.format(trigger_id=trigger_id),
            {"text": text},
            {
                "Authorization": f"Bearer {token}",
                "anthropic-version": ANTHROPIC_VERSION,
                "anthropic-beta": ROUTINE_BETA,
            },
        )
        if status == 429:
            raise DispatchError(f"The routine API is rate limiting fires; retry after {headers.get('Retry-After', '?')} s.")
        if not 200 <= status < 300:
            raise DispatchError(f"The routine API refused the fire ({status}): {body[:300]}")
        return json.loads(body)["claude_code_session_url"]


class TicketSource(Protocol):
    def identifiers(self, *, state: str, label_ids: tuple[str, ...], project: str | None = None) -> list[str]: ...


class TaskLauncher(Protocol):
    def fire(self, *, trigger_id: str, token: str, text: str) -> str: ...


def start_text(ticket: str) -> str:
    """The text a named run starts with; the factory skill's "A run" says what a named run does."""
    return f"Started by the factory dispatcher for {ticket}. Named run: work on {ticket} only."


# --- Dispatcher -------------------------------------------------------------------------------------------------


@dataclass
class TicketStarts:
    """The runs started for one ticket while it waits."""

    last_started_at: datetime
    count: int


@dataclass
class StageState:
    """What the dispatcher remembers about a stage between polls, in memory only."""

    tickets: dict[str, TicketStarts] = field(default_factory=dict)
    """Waiting tickets it started runs for. A ticket that leaves the pickup status is forgotten."""
    started_at: list[datetime] = field(default_factory=list)
    """Its starts in the last hour, for ``STARTS_PER_HOUR_LIMIT``."""


@dataclass(frozen=True)
class Decision:
    """One stage's outcome of a poll."""

    stage: Stage
    waiting: tuple[str, ...]
    reason: str
    started: tuple[tuple[str, str], ...] = ()
    """``(ticket, session URL)`` for each run it started."""

    @property
    def fired(self) -> bool:
        return bool(self.started)


class Dispatcher:
    """Polls each stage's tickets and starts a named run per waiting ticket. Keep one instance across polls: the
    per-ticket cooldown and hold live in it."""

    def __init__(
        self,
        *,
        linear: TicketSource,
        tasks: TaskLauncher,
        tokens: dict[str, str],
        stages: tuple[Stage, ...],
        cooldown: timedelta = timedelta(minutes=30),
        max_parallel: int = 5,
    ):
        self.linear = linear
        self.tasks = tasks
        self.tokens = tokens
        self.stages = stages
        self.cooldown = cooldown
        """How long a started ticket has to leave the pickup status before it's started again."""
        self.max_parallel = max_parallel
        """Runs started per stage per poll."""
        self.states = {stage.name: StageState() for stage in stages}

    def poll(self, *, now: datetime | None = None, dry_run: bool = False) -> list[Decision]:
        """Checks every stage once and starts runs for those with work. One stage's error doesn't stop the rest."""
        now = now or datetime.now(UTC)
        decisions = []
        for stage in self.stages:
            try:
                decisions.append(self._poll_stage(stage, now=now, dry_run=dry_run))
            except DispatchError as exc:
                decisions.append(Decision(stage=stage, waiting=(), reason=f"error: {exc}"))
        return decisions

    def _poll_stage(self, stage: Stage, *, now: datetime, dry_run: bool) -> Decision:
        state = self.states[stage.name]
        waiting = tuple(
            self.linear.identifiers(state=stage.pickup_state, label_ids=stage.kind_label_ids, project=stage.project)
        )
        # A started ticket that left the pickup status was claimed: its run worked.
        state.tickets = {ticket: starts for ticket, starts in state.tickets.items() if ticket in waiting}
        state.started_at = [at for at in state.started_at if now - at < timedelta(hours=1)]

        def skip(reason: str) -> Decision:
            return Decision(stage=stage, waiting=waiting, reason=reason)

        if not waiting:
            return skip(f"nothing in {stage.pickup_state}")
        held = [t for t in waiting if (s := state.tickets.get(t)) and s.count >= STARTS_WITHOUT_PROGRESS_LIMIT]
        cooling = [
            t
            for t in waiting
            if (s := state.tickets.get(t)) and t not in held and now - s.last_started_at < self.cooldown
        ]
        # Tickets never started go first: a retry is more likely to fail again.
        ready = sorted((t for t in waiting if t not in held and t not in cooling), key=lambda t: t in state.tickets)
        if not ready:
            return skip(self._nothing_ready_reason(held=held, cooling=cooling))
        room = min(self.max_parallel, STARTS_PER_HOUR_LIMIT - len(state.started_at))
        if room <= 0:
            return skip(f"{len(state.started_at)} starts in the last hour, the limit")
        if queue := stage.review_queue:
            count = sum(
                len(self.linear.identifiers(state=status, label_ids=queue.kind_label_ids))
                for status in (queue.state, queue.in_flight_state)
            )
            if count >= queue.cap:
                return skip(f"{queue.state} full: {count} of {queue.cap} in it or in {queue.in_flight_state}")
            room = min(room, queue.cap - count)
        if not stage.trigger_id:
            return skip(f"no routine: set {stage.trigger_env}")
        token = self.tokens.get(stage.name)
        if not token:
            return skip(f"no API trigger token in {stage.token_env}")
        batch = ready[:room]
        if dry_run:
            return skip(f"would start {', '.join(batch)}")

        started: list[tuple[str, str]] = []
        for ticket in batch:
            # Recorded before the call: a timeout may still have started a session, so it counts as a start.
            previous = state.tickets.get(ticket)
            state.tickets[ticket] = TicketStarts(last_started_at=now, count=previous.count + 1 if previous else 1)
            state.started_at.append(now)
            try:
                session_url = self.tasks.fire(trigger_id=stage.trigger_id, token=token, text=start_text(ticket))
            except DispatchError as exc:
                return Decision(stage=stage, waiting=waiting, reason=f"error on {ticket}: {exc}", started=tuple(started))
            started.append((ticket, session_url))
        return Decision(stage=stage, waiting=waiting, reason=f"started {len(started)}", started=tuple(started))

    def _nothing_ready_reason(self, *, held: list[str], cooling: list[str]) -> str:
        parts = []
        if held:
            parts.append(
                f"held: the last {STARTS_WITHOUT_PROGRESS_LIMIT} runs for {', '.join(held)} claimed nothing. Check "
                "their sessions; a hold lifts when its ticket leaves the pickup status, or restart the dispatcher"
            )
        if cooling:
            parts.append(f"started within {int(self.cooldown.total_seconds() // 60)} min: {', '.join(cooling)}")
        return "; ".join(parts)


# --- CLI --------------------------------------------------------------------------------------------------------


def format_decision(decision: Decision) -> str:
    waiting = f" [{', '.join(decision.waiting)}]" if decision.waiting else ""
    line = f"{datetime.now():%H:%M} {decision.stage.name}: {decision.reason}{waiting}"
    for ticket, session_url in decision.started:
        line += f"\n      {ticket} {session_url}"
    return line


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Poll Linear and start a named routine run per waiting ticket.")
    parser.add_argument("command", choices=["run", "fire"], help="run: poll and fire. fire: start one stage's run now.")
    parser.add_argument("--stage", action="append", dest="stages", metavar="NAME", help="Stage to poll (repeatable) or fire")
    parser.add_argument("--interval", type=int, default=300, help="Seconds between polls (default 300)")
    parser.add_argument("--cooldown", type=int, default=30, help="Minutes before a waiting ticket is started again (default 30)")
    parser.add_argument("--max-parallel", type=int, default=5, help="Runs started per stage per poll (default 5)")
    parser.add_argument("--ticket", help="fire: the ticket the run works on (TEAM-n)")
    parser.add_argument("--once", action="store_true", help="Poll once and exit")
    parser.add_argument("--dry-run", action="store_true", help="Poll Linear, but fire nothing")
    parser.add_argument("--config", type=Path, default=CONFIG_PATH, help="Path to factory.toml")
    args = parser.parse_args(argv)

    load_env()
    try:
        config = load_config(args.config)
    except ConfigError as exc:
        parser.exit(2, f"error: {exc}\n")
    by_name = {stage.name: stage for stage in config.stages}
    unknown = [name for name in args.stages or [] if name not in by_name]
    if unknown:
        parser.exit(2, f"error: unknown stage {unknown[0]!r}; one of {', '.join(by_name)}.\n")
    stages = with_triggers(tuple(by_name[name] for name in args.stages) if args.stages else config.stages)
    tokens = {stage.name: env_value(stage.token_env) for stage in stages}

    if args.command == "fire":
        if len(stages) != 1:
            parser.exit(2, "error: fire takes exactly one --stage.\n")
        stage = stages[0]
        if not stage.trigger_id:
            parser.exit(2, f"error: set {stage.trigger_env} to {stage.name}'s routine (trig_...).\n")
        if not tokens[stage.name]:
            parser.exit(2, f"error: set {stage.token_env} to {stage.name}'s API trigger token.\n")
        text = start_text(args.ticket) if args.ticket else "Started by hand with the factory dispatcher."
        if args.dry_run:
            print(f"Would fire {stage.name} ({stage.trigger_id}): {text}")
            return 0
        try:
            print(f"Fired {stage.name}: {RoutineClient().fire(trigger_id=stage.trigger_id, token=tokens[stage.name], text=text)}")
        except DispatchError as exc:
            parser.exit(1, f"error: {exc}\n")
        return 0

    api_key = env_value("LINEAR_API_KEY")
    if not api_key:
        parser.exit(2, "error: set LINEAR_API_KEY (in .env) to a Linear personal API key.\n")
    dispatcher = Dispatcher(
        linear=LinearClient(api_key, config.team),
        tasks=RoutineClient(),
        tokens=tokens,
        stages=stages,
        cooldown=timedelta(minutes=args.cooldown),
        max_parallel=args.max_parallel,
    )
    while True:
        for decision in dispatcher.poll(dry_run=args.dry_run):
            print(format_decision(decision), flush=True)
        if args.once:
            return 0
        time.sleep(args.interval)


if __name__ == "__main__":
    sys.exit(main())
