"""Public-only candidate delivery, durable capture and separately claimed grading."""

from __future__ import annotations

from collections.abc import Callable

from . import assets
from .contracts import ContractError, InfrastructureError, Record, clone, digest, require, utc_now
from .evaluators import Evaluator, grade, submission
from .qualification import checked_case, project
from .recovery import initial_files, turn_count
from .store import Store


class CandidateRun:
    def __init__(self, case: Record, store: Store, *, harness: Record):
        qualified = checked_case(case)
        self.case = clone(case)
        self.body = qualified["draft"]["body"]
        self.store = store
        self.run_id = store.claim(case, harness)
        self.turn = 1
        self.replies: list[str] = []
        self.files = initial_files(self.body, 1)
        self.turn_inputs = clone(self.files)
        self.observations: list[Record] = []
        self.artifacts: dict[str, str] = {}
        self.closed = False
        self.exposed = False

    def _record(self, name: str, value: Record) -> None:
        self.store.write(f"runs/{self.run_id}/{name}", value)
        self.artifacts[name] = digest(value)

    def task(self) -> Record:
        require(not self.closed, "Candidate run is already closed")
        if not self.exposed:
            self.store.transition(self.run_id, {"reserved"}, "exposed")
            self.exposed = True
        packet = project(self.case, self.turn, self.replies)
        packet["run_id"] = self.run_id
        packet["files"] = assets.inventory(self.files)
        return packet

    def observe(self, value: Record) -> None:
        require(self.exposed and not self.closed, "Observation requires an exposed live run")
        self.observations.append(clone(value))
        self._record(f"observation-{len(self.observations)}.json", value)

    def submit(self, value: Record) -> Record:
        require(self.exposed and not self.closed, "Submission requires an exposed live run")
        value = submission(value)
        packet = project(self.case, self.turn, self.replies)
        packet["run_id"] = self.run_id
        packet["files"] = assets.inventory(self.turn_inputs)
        self._record(f"turn-{self.turn}.json", {"released_input": packet, "submission": value})
        self.replies.append(value["answer"])
        self.files = value["files"]
        if self.turn < turn_count(self.body):
            self.turn += 1
            new_files = self.body["releases"][self.turn - 1]["files"]
            require(
                not set(new_files) & set(self.files),
                "A future input conflicts with candidate output",
            )
            self.files.update(clone(new_files))
            self.turn_inputs = clone(self.files)
            return {"run_id": self.run_id, "status": "next_turn", "turn": self.turn}
        self._record("submission.json", value)
        self._record("observations.json", {"observations": self.observations})
        capture = {
            "run_id": self.run_id,
            "case_id": self.case["id"],
            "artifacts": self.artifacts,
            "captured_at": utc_now(),
            "turns": len(self.replies),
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
    return store.audit(run.run_id)


def score(store: Store, run_id: str, evaluator: Evaluator) -> Record:
    audit = store.audit(run_id)
    case = store.read(f"runs/{run_id}/case.json")
    qualified = checked_case(case)
    require(
        evaluator.binding() == qualified["calibration"]["body"]["evaluator"],
        "Evaluator implementation or Judge profile differs from calibration",
    )
    value = store.read(f"runs/{run_id}/submission.json")
    observations = store.read(f"runs/{run_id}/observations.json")["observations"]
    store.claim_grade(run_id)
    evaluator.store = store
    try:
        result = grade(
            qualified["draft"], value, evaluator, "run:" + run_id, observations=observations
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
        store.finish_grade(run_id, "completed")
    except (ContractError, OSError, InfrastructureError) as error:
        store.write(f"runs/{run_id}/grade-error.json", {"error": str(error), "at": utc_now()})
        store.finish_grade(run_id, "failed")
        raise
    return receipt
