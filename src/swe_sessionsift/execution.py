"""Public-only candidate delivery, durable capture and separately claimed grading."""

from __future__ import annotations

import time
from collections.abc import Callable

from .contracts import (
    ContractError,
    InfrastructureError,
    Record,
    clone,
    digest,
    obj,
    require,
    utc_now,
)
from .evaluators import Evaluator, grade, submission
from .policy import Dialogue
from .qualification import checked_case
from .store import Store


class CandidateRun:
    def __init__(self, case: Record, store: Store, *, harness: Record):
        self.case = clone(case)
        qualified = checked_case(self.case)
        self.body = qualified["draft"]["body"]
        self.store = store
        self.harness = clone(harness)
        self._run_id: str | None = None
        self.started_at: float | None = None
        self.dialogue = Dialogue(self.body)
        self.observation_start = 0
        self.files = clone(self.dialogue.visible_files())
        self.turn_inputs = clone(self.files)
        self.observations: list[Record] = []
        self.artifacts: dict[str, str] = {}
        self.closed = False
        self.exposed = False

    @property
    def active(self) -> bool:
        return self._run_id is not None

    @property
    def run_id(self) -> str:
        if self._run_id is None:
            raise ContractError("Candidate has not been activated")
        return self._run_id

    def _record(self, name: str, value: Record) -> None:
        self.store.write(f"runs/{self.run_id}/{name}", value)
        self.artifacts[name] = digest(value)

    def task(self) -> Record:
        require(not self.closed, "Candidate run is already closed")
        if not self.active:
            self._run_id = self.store.claim(self.case, self.harness)
            self.started_at = time.monotonic()
        if not self.exposed:
            self.store.transition(self.run_id, {"reserved"}, "exposed")
            self.exposed = True
        packet = self.dialogue.packet(self.case["id"], self.files)
        packet["run_id"] = self.run_id
        return packet

    def observe(self, value: Record) -> None:
        require(self.exposed and not self.closed, "Observation requires an exposed live run")
        self.observations.append(clone(value))
        self._record(f"observation-{len(self.observations)}.json", value)

    def submit(self, value: Record) -> Record:
        require(self.exposed and not self.closed, "Submission requires an exposed live run")
        dialogue = self.dialogue
        number = dialogue.turn
        value = dict(obj(value))
        final = value.pop("final", False) if dialogue.policy else False
        value = submission(value)
        packet = dialogue.packet(self.case["id"], self.turn_inputs)
        packet["run_id"] = self.run_id
        require(
            not dialogue.locked or value["files"] == self.turn_inputs, "Edits require user approval"
        )
        additions = dialogue.advance(
            value["answer"], self.observations[self.observation_start :], final
        )
        self.observation_start = len(self.observations)
        record = {"released_input": packet, "submission": value}
        if dialogue.policy:
            record["policy"] = {
                "final": final,
                "observed": self.observation_start,
                "released": dialogue.released,
            }
        self._record(f"turn-{number}.json", record)
        self.files = value["files"]
        if not dialogue.closed:
            require(
                not set(additions) & set(self.files),
                "A future input conflicts with candidate output",
            )
            self.files.update(clone(additions))
            self.turn_inputs = clone(self.files)
            return {"run_id": self.run_id, "status": "next_turn", "turn": dialogue.turn}
        self._record("submission.json", value)
        self._record("observations.json", {"observations": self.observations})
        capture = {
            "run_id": self.run_id,
            "case_id": self.case["id"],
            "artifacts": self.artifacts,
            "captured_at": utc_now(),
            "turns": number,
        }
        self.store.write(f"runs/{self.run_id}/capture.json", capture)
        self.store.finish_capture(self.run_id, capture)
        self.closed = True
        return {"run_id": self.run_id, "status": "captured", "new_grade_calls": 0}

    def fail(self, kind: str, reason: str, evidence: Record | None = None) -> None:
        require(
            kind in {"protocol_error", "infrastructure_error", "interrupted"},
            "Invalid failure kind",
        )
        if self.closed:
            return
        if not self.active:
            self.closed = True
            return
        self._record(
            "failure.json",
            {
                "kind": kind,
                "reason": reason,
                "at": utc_now(),
                "case_id": self.case["id"],
                "run_id": self.run_id,
                "evidence": evidence or {},
            },
        )
        self.store.transition(self.run_id, {"reserved", "exposed"}, kind)
        self.closed = True


def collect(
    case: Record, store: Store, respond: Callable[[Record, Record], Record], *, harness: Record
) -> Record:
    run = CandidateRun(case, store, harness=harness)
    try:
        while not run.closed:
            value = respond(run.task(), clone(run.files))
            run.submit(value)
    except ContractError as error:
        run.fail("protocol_error", str(error))
        raise
    except (InfrastructureError, OSError) as error:
        run.fail("infrastructure_error", str(error), getattr(error, "evidence", {}))
        raise
    return store.audit_capture(run.run_id)


def preflight_evaluation(case: Record, evaluator: Evaluator) -> Record:
    qualified = checked_case(case)
    expected = qualified["calibration"]["body"]["evaluator"]
    require(
        evaluator.binding() == expected,
        "Evaluator implementation or Judge profile differs from calibration",
    )
    evaluator.preflight(qualified["draft"])
    require(evaluator.binding() == expected, "Evaluator binding changed during preflight")
    return qualified


def score(store: Store, run_id: str, evaluator: Evaluator) -> Record:
    audit = store.audit_capture(run_id)
    case = store.read(f"runs/{run_id}/case.json")
    qualified = preflight_evaluation(case, evaluator)
    value = store.read(f"runs/{run_id}/submission.json")
    observations = store.read(f"runs/{run_id}/observations.json")["observations"]
    store.claim_grade(run_id)
    evaluator.store = store
    try:
        result = grade(
            qualified["draft"],
            value,
            evaluator,
            "run:" + run_id,
            observations=observations,
            released=audit.get("policy_releases"),
        )
        receipt = {
            "case_id": case["id"],
            "run_id": run_id,
            "capture_id": audit["capture_id"],
            "assurance": qualified["assurance"],
            "grade": result,
            "outcome": result["body"]["outcome"],
        }
        store.write(f"runs/{run_id}/score.json", receipt)
        store.finish_grade(run_id, "completed", receipt=receipt)
    except (ContractError, OSError, InfrastructureError) as error:
        store.write(f"runs/{run_id}/grade-error.json", {"error": str(error), "at": utc_now()})
        store.finish_grade(run_id, "failed")
        raise
    store.audit(run_id)
    return receipt
