"""Tests for dispatch.py. Run from the repo root: python3 -m unittest discover dispatcher"""

import dataclasses
import io
import json
import os
import sys
import unittest
import urllib.error
from contextlib import redirect_stderr, redirect_stdout
from datetime import UTC, datetime, timedelta
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))

import dispatch  # noqa: E402
from dispatch import (  # noqa: E402
    CONFIG_PATH,
    LINEAR_GRAPHQL_URL,
    STARTS_PER_HOUR_LIMIT,
    Dispatcher,
    DispatchError,
    LinearClient,
    ReviewQueue,
    RoutineClient,
    Stage,
    load_config,
    start_text,
)

BUILD = "label-build"
SPIKE = "label-spike"
OTHER = "label-other"
REVIEW_SPEC = ReviewQueue(state="Review Spec", in_flight_state="Speccing", cap=15, kind_label_ids=(BUILD, SPIKE))
REVIEW_CODE = ReviewQueue(state="Review Code", in_flight_state="Implementing", cap=15, kind_label_ids=(BUILD,))
PLAN = Stage(name="task-plan", pickup_state="Todo", kind_label_ids=(BUILD, SPIKE), review_queue=REVIEW_SPEC, trigger_id="trig_plan")
IMPLEMENT = Stage(
    name="task-implement", pickup_state="Spec complete", kind_label_ids=(BUILD,), review_queue=REVIEW_CODE, trigger_id="trig_impl"
)
T0 = datetime(2026, 11, 15, 12, 0, tzinfo=UTC)
FIRE_URL = "https://api.anthropic.com/v1/claude_code/routines/trig_01/fire"


@dataclasses.dataclass
class FakeTicket:
    identifier: str
    state: str
    label_id: str | None
    project: str | None


class FakeLinear:
    """The team's tickets; a status in ``failing`` raises like an unreachable Linear."""

    def __init__(self):
        self.tickets: list[FakeTicket] = []
        self.failing: set[str] = set()

    def add(self, state, label_id, *identifiers, project=None):
        self.tickets += [FakeTicket(identifier, state, label_id, project) for identifier in identifiers]

    def remove(self, *identifiers):
        self.tickets = [t for t in self.tickets if t.identifier not in identifiers]

    def identifiers(self, *, state, label_ids, project=None):
        if state in self.failing:
            raise DispatchError("Linear didn't answer: timed out")
        return [
            t.identifier
            for t in self.tickets
            if t.state == state and t.label_id in label_ids and project in (None, t.project)
        ]


class FakeTasks:
    """Records fires; once ``failing_after`` fires succeeded, the rest raise like a rate limit."""

    def __init__(self):
        self.fires: list[tuple[str, str, str]] = []
        self.failing_after: int | None = None

    def fire(self, *, trigger_id, token, text):
        if self.failing_after is not None and len(self.fires) >= self.failing_after:
            raise DispatchError("The routine API is rate limiting fires")
        self.fires.append((trigger_id, token, text))
        return f"https://claude.ai/code/session_{len(self.fires)}"


class FakeResponse:
    def __init__(self, body, status=200, headers=None):
        self.status = status
        self.headers = headers or {}
        self._body = json.dumps(body).encode()

    def read(self):
        return self._body

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


def http_error(url, status, body, headers=None):
    return urllib.error.HTTPError(url, status, "error", headers or {}, io.BytesIO(json.dumps(body).encode()))


def issues_page(identifiers, *, cursor=None, priorities=None):
    nodes = [
        {"identifier": identifier, "priority": priority, "createdAt": f"2026-11-{n + 1:02d}T00:00:00.000Z"}
        for n, (identifier, priority) in enumerate(zip(identifiers, priorities or [0] * len(identifiers), strict=True))
    ]
    return {"data": {"issues": {"nodes": nodes, "pageInfo": {"hasNextPage": cursor is not None, "endCursor": cursor}}}}


def started(decision):
    return [ticket for ticket, _ in decision.started]


class TestDispatcher(unittest.TestCase):
    def setUp(self):
        self.linear = FakeLinear()
        self.tasks = FakeTasks()
        self.tokens = {"task-plan": "plan-token", "task-implement": "impl-token"}

    def _dispatcher(self, *stages, cooldown=timedelta(minutes=30), max_parallel=5):
        return Dispatcher(
            linear=self.linear,
            tasks=self.tasks,
            tokens=self.tokens,
            stages=stages or (PLAN, IMPLEMENT),
            cooldown=cooldown,
            max_parallel=max_parallel,
        )

    def test_starts_a_named_run_per_waiting_ticket_and_restarts_one_still_waiting_after_the_cooldown(self):
        self.linear.add("Spec complete", BUILD, "ENG-1", "ENG-2")
        dispatcher = self._dispatcher()

        first = dispatcher.poll(now=T0)
        self.linear.add("Spec complete", BUILD, "ENG-3")
        during_cooldown = dispatcher.poll(now=T0 + timedelta(minutes=5))
        self.linear.remove("ENG-1")
        after_cooldown = dispatcher.poll(now=T0 + timedelta(minutes=31))

        self.assertEqual(
            [(d.stage.name, d.reason) for d in first],
            [("task-plan", "nothing in Todo"), ("task-implement", "started 2")],
        )
        self.assertEqual(started(first[1]), ["ENG-1", "ENG-2"])
        self.assertEqual(started(during_cooldown[1]), ["ENG-3"])
        self.assertEqual(started(after_cooldown[1]), ["ENG-2"])
        self.assertEqual(
            self.tasks.fires,
            [("trig_impl", "impl-token", start_text(t)) for t in ("ENG-1", "ENG-2", "ENG-3", "ENG-2")],
        )
        self.assertEqual(
            start_text("ENG-2"), "Started by the factory dispatcher for ENG-2. Named run: work on ENG-2 only."
        )

    def test_limits_the_batch_to_the_queues_room_and_max_parallel(self):
        cases = [
            ("full queue", 4, 5, True, True, False, "Review Code full: 15 of 15 in it or in Implementing", []),
            ("room for two", 2, 5, True, True, False, "started 2", ["ENG-1", "ENG-2"]),
            ("max parallel", 0, 1, True, True, False, "started 1", ["ENG-1"]),
            ("no token", 2, 5, True, False, False, "no API trigger token in FACTORY_TOKEN_TASK_IMPLEMENT", []),
            ("no routine", 2, 5, False, True, False, "no routine: set FACTORY_TRIGGER_TASK_IMPLEMENT", []),
            ("dry run", 2, 5, True, True, True, "would start ENG-1, ENG-2", []),
        ]
        for name, implementing, max_parallel, has_trigger, has_token, dry_run, reason, expected in cases:
            with self.subTest(name):
                self.tasks.fires.clear()
                self.linear = FakeLinear()
                self.linear.add("Spec complete", BUILD, "ENG-1", "ENG-2", "ENG-3")
                # 11 builds in review plus those in flight. A held ticket (no kind) and another kind don't count.
                self.linear.add("Review Code", BUILD, *(f"ENG-{n}" for n in range(10, 21)), project="Desktop")
                self.linear.add("Review Code", None, "ENG-30")
                self.linear.add("Implementing", OTHER, "ENG-31")
                self.linear.add("Implementing", BUILD, *(f"ENG-{n}" for n in range(40, 40 + implementing)))
                self.tokens["task-implement"] = "impl-token" if has_token else ""
                stage = IMPLEMENT if has_trigger else dataclasses.replace(IMPLEMENT, trigger_id=None)

                decision = self._dispatcher(stage, max_parallel=max_parallel).poll(now=T0, dry_run=dry_run)[0]

                self.assertEqual(decision.reason, reason)
                self.assertEqual(started(decision), expected)
                self.assertEqual(len(self.tasks.fires), len(expected))

    def test_plan_takes_both_kinds_from_the_whole_team(self):
        self.linear.add("Todo", BUILD, "ENG-50", project="Desktop")
        self.linear.add("Todo", SPIKE, "ENG-51")
        self.linear.add("Todo", OTHER, "ENG-52")

        decision = self._dispatcher(PLAN).poll(now=T0)[0]

        self.assertEqual(decision.waiting, ("ENG-50", "ENG-51"))
        self.assertEqual([(trig, tok) for trig, tok, _ in self.tasks.fires], [("trig_plan", "plan-token")] * 2)

    def test_a_stage_with_a_project_only_sees_that_project(self):
        self.linear.add("Todo", BUILD, "ENG-1", project="Desktop")
        self.linear.add("Todo", BUILD, "ENG-2", project="Web")

        decision = self._dispatcher(dataclasses.replace(PLAN, project="Web")).poll(now=T0, dry_run=True)[0]

        self.assertEqual(decision.waiting, ("ENG-2",))

    def test_holds_a_ticket_whose_runs_claim_nothing_until_it_leaves(self):
        self.linear.add("Todo", BUILD, "ENG-1")
        dispatcher = self._dispatcher(PLAN, cooldown=timedelta(0))

        first_two = [started(dispatcher.poll(now=T0)[0]) for _ in range(2)]
        self.linear.add("Todo", BUILD, "ENG-2")
        others_still_start = [started(dispatcher.poll(now=T0)[0]) for _ in range(2)]
        held = dispatcher.poll(now=T0)[0]
        self.linear.remove("ENG-1")
        dispatcher.poll(now=T0)
        self.linear.add("Todo", BUILD, "ENG-1")  # the owner moved it back to retry
        released = dispatcher.poll(now=T0)[0]

        self.assertEqual(first_two, [["ENG-1"], ["ENG-1"]])
        self.assertEqual(others_still_start, [["ENG-2"], ["ENG-2"]])
        self.assertEqual(
            held.reason,
            "held: the last 2 runs for ENG-1, ENG-2 claimed nothing. Check their sessions; a hold lifts when its "
            "ticket leaves the pickup status, or restart the dispatcher",
        )
        self.assertEqual(started(released), ["ENG-1"])

    def test_stops_starting_at_the_hourly_limit(self):
        stage = dataclasses.replace(PLAN, review_queue=None)
        self.linear.add("Todo", BUILD, *(f"ENG-{n}" for n in range(1, 31)))
        dispatcher = self._dispatcher(stage, max_parallel=30)

        first = dispatcher.poll(now=T0)[0]
        at_limit = dispatcher.poll(now=T0 + timedelta(minutes=59))[0]
        next_hour = dispatcher.poll(now=T0 + timedelta(minutes=60))[0]

        self.assertEqual(len(first.started), STARTS_PER_HOUR_LIMIT)
        self.assertEqual(at_limit.reason, f"{STARTS_PER_HOUR_LIMIT} starts in the last hour, the limit")
        self.assertEqual(
            started(next_hour)[:6],
            ["ENG-26", "ENG-27", "ENG-28", "ENG-29", "ENG-30", "ENG-1"],
            "tickets never started go before retries",
        )

    def test_reports_the_runs_started_before_a_fire_fails(self):
        self.linear.add("Todo", BUILD, "ENG-1", "ENG-2")
        self.tasks.failing_after = 1

        decision = self._dispatcher(PLAN).poll(now=T0)[0]

        self.assertEqual(decision.reason, "error on ENG-2: The routine API is rate limiting fires")
        self.assertEqual(started(decision), ["ENG-1"])

    def test_one_stages_linear_error_does_not_stop_the_others(self):
        self.linear.failing.add("Todo")
        self.linear.add("Spec complete", BUILD, "ENG-1")

        plan, implement = self._dispatcher().poll(now=T0)

        self.assertEqual(plan.reason, "error: Linear didn't answer: timed out")
        self.assertTrue(implement.fired)


class TestLinearClient(unittest.TestCase):
    def test_lists_tickets_by_status_and_kinds_across_pages_within_a_project_when_given(self):
        pages = [issues_page(["ENG-1"], cursor="c1"), issues_page(["ENG-2"]), issues_page(["ENG-3"])]
        with patch("urllib.request.urlopen", side_effect=[FakeResponse(p) for p in pages]) as urlopen:
            client = LinearClient("lin_api_key", "ENG")
            in_project = client.identifiers(state="Todo", label_ids=(BUILD,), project="Web")
            team_wide = client.identifiers(state="Todo", label_ids=(BUILD, SPIKE))

        requests = [call.args[0] for call in urlopen.call_args_list]
        first, second, third = (json.loads(r.data)["variables"] for r in requests)
        self.assertEqual((in_project, team_wide), (["ENG-1", "ENG-2"], ["ENG-3"]))
        self.assertEqual(requests[0].get_header("Authorization"), "lin_api_key")
        self.assertEqual(
            first["filter"],
            {
                "team": {"key": {"eq": "ENG"}},
                "state": {"name": {"eq": "Todo"}},
                "labels": {"some": {"id": {"in": [BUILD]}}},
                "project": {"name": {"eq": "Web"}},
            },
        )
        self.assertEqual((first["after"], second["after"]), (None, "c1"))
        self.assertNotIn("project", third["filter"])

    def test_orders_tickets_by_priority_with_none_last_then_oldest(self):
        page = issues_page(["ENG-1", "ENG-2", "ENG-3", "ENG-4", "ENG-5"], priorities=[0, 4, 1, 4, 2])
        with patch("urllib.request.urlopen", return_value=FakeResponse(page)):
            identifiers = LinearClient("k", "ENG").identifiers(state="Todo", label_ids=(BUILD,))

        self.assertEqual(identifiers, ["ENG-3", "ENG-5", "ENG-2", "ENG-4", "ENG-1"])

    def test_raises_linear_errors(self):
        error = http_error(LINEAR_GRAPHQL_URL, 400, {"errors": [{"message": "Unknown field labels"}]})
        with patch("urllib.request.urlopen", side_effect=error):
            with self.assertRaisesRegex(DispatchError, r"Linear refused the query \(400\): Unknown field labels"):
                LinearClient("k", "ENG").identifiers(state="Todo", label_ids=(BUILD,))


class TestRoutineClient(unittest.TestCase):
    def test_fires_with_the_routines_token_and_returns_the_session_url(self):
        body = {"type": "routine_fire", "claude_code_session_url": "https://claude.ai/code/session_01"}
        with patch("urllib.request.urlopen", return_value=FakeResponse(body)) as urlopen:
            session_url = RoutineClient().fire(trigger_id="trig_01", token="tok", text="hi")

        sent = urlopen.call_args.args[0]
        self.assertEqual(session_url, "https://claude.ai/code/session_01")
        self.assertEqual(sent.full_url, FIRE_URL)
        self.assertEqual(sent.get_header("Authorization"), "Bearer tok")
        self.assertEqual(sent.get_header("Anthropic-version"), "2023-06-01")
        self.assertEqual(json.loads(sent.data), {"text": "hi"})

    def test_reports_rate_limits(self):
        error = http_error(FIRE_URL, 429, {"type": "error"}, {"Retry-After": "120"})
        with patch("urllib.request.urlopen", side_effect=error):
            with self.assertRaisesRegex(DispatchError, "rate limiting fires; retry after 120 s"):
                RoutineClient().fire(trigger_id="trig_01", token="tok", text="hi")


class TestConfigAndCli(unittest.TestCase):
    def _main(self, *args):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err), patch.object(dispatch, "load_env"):
            try:
                code = dispatch.main(list(args))
            except SystemExit as exc:
                code = exc.code
        return code, out.getvalue().strip(), err.getvalue().strip()

    def test_the_shipped_factory_toml_loads(self):
        config = load_config(CONFIG_PATH)

        self.assertEqual([s.name for s in config.stages], ["task-plan", "task-implement"])
        self.assertEqual(config.stages[0].review_queue.state, "Review Spec")
        self.assertEqual(config.stages[1].pickup_state, "Spec complete")

    @patch.dict(os.environ, {"LINEAR_API_KEY": "k", "FACTORY_TRIGGER_TASK_PLAN": "trig_plan", "FACTORY_TOKEN_TASK_PLAN": "t"})
    @patch("dispatch.LinearClient.identifiers")
    def test_run_once_dry_run_prints_each_stages_decision(self, identifiers):
        identifiers.side_effect = lambda *, state, label_ids, project=None: ["ENG-9"] if state == "Todo" else []

        code, out, _ = self._main("run", "--once", "--dry-run")

        self.assertEqual(code, 0)
        self.assertEqual(
            [line.split(" ", 1)[1] for line in out.splitlines()],
            ["task-plan: would start ENG-9 [ENG-9]", "task-implement: nothing in Spec complete"],
        )

    @patch.dict(os.environ, {"FACTORY_TRIGGER_TASK_PLAN": "trig_plan", "FACTORY_TOKEN_TASK_PLAN": "t"})
    def test_fire_dry_run_names_the_ticket_when_given(self):
        code, out, _ = self._main("fire", "--stage", "task-plan", "--ticket", "ENG-7", "--dry-run")

        self.assertEqual((code, out), (0, f"Would fire task-plan (trig_plan): {start_text('ENG-7')}"))

    @patch.dict(
        os.environ,
        {
            "LINEAR_API_KEY": "lin_api_xxxxxxxx",
            "FACTORY_TRIGGER_TASK_PLAN": "trig_plan",
            "FACTORY_TOKEN_TASK_PLAN": "<api-trigger-token>",
            "FACTORY_TRIGGER_TASK_IMPLEMENT": "",
        },
    )
    def test_rejects_unknown_stages_missing_values_and_env_example_placeholders(self):
        cases = [
            (("run", "--stage", "deploy"), "unknown stage 'deploy'"),
            (("run", "--once"), "set LINEAR_API_KEY"),
            (("fire",), "fire takes exactly one --stage."),
            (("fire", "--stage", "task-plan"), "set FACTORY_TOKEN_TASK_PLAN"),
            (("fire", "--stage", "task-implement"), "set FACTORY_TRIGGER_TASK_IMPLEMENT"),
        ]
        for args, message in cases:
            with self.subTest(args):
                code, _, err = self._main(*args)
                self.assertNotEqual(code, 0)
                self.assertIn(message, err)


if __name__ == "__main__":
    unittest.main()
