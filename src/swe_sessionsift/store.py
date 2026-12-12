"""Private immutable artifacts and a transactional, per-study once-only ledger."""

from __future__ import annotations

import os
import re
import sqlite3
import uuid
from collections.abc import Callable
from contextlib import contextmanager
from pathlib import Path

from .contracts import (
    AlreadyClaimedError,
    ContractError,
    InfrastructureError,
    Record,
    canonical,
    digest,
    loads,
    require,
    utc_now,
)


class Store:
    def __init__(self, root: Path):
        require(not root.is_symlink(), "Study root must not be a link")
        self.root = root.resolve()
        self.root.mkdir(parents=True, exist_ok=True, mode=0o700)
        marker = self.root / "study.json"
        if not marker.exists():
            require(not any(self.root.iterdir()), "Choose an empty directory for a new study")
            self.write(
                "study.json",
                {"schema": "sessionsift/study/v1", "id": uuid.uuid4().hex, "created_at": utc_now()},
            )
        self.study = self.read("study.json")
        require(self.study["schema"] == "sessionsift/study/v1", "Not a SessionSift study")
        with self.database() as db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS runs(
                    case_id TEXT PRIMARY KEY, run_id TEXT NOT NULL UNIQUE,
                    status TEXT NOT NULL, harness TEXT NOT NULL, created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL, capture_id TEXT
                );
                CREATE TABLE IF NOT EXISTS grades(
                    run_id TEXT PRIMARY KEY, status TEXT NOT NULL, updated_at TEXT NOT NULL,
                    FOREIGN KEY(run_id) REFERENCES runs(run_id)
                );
                CREATE TABLE IF NOT EXISTS roles(
                    evaluation_id TEXT NOT NULL, role TEXT NOT NULL,
                    input_id TEXT NOT NULL, binding TEXT NOT NULL, state TEXT NOT NULL,
                    response_id TEXT, created_at TEXT NOT NULL,
                    PRIMARY KEY(evaluation_id, role)
                );
            """)

    @contextmanager
    def database(self):
        db = sqlite3.connect(self.root / "state.sqlite3", timeout=15)
        db.row_factory = sqlite3.Row
        try:
            db.execute("PRAGMA foreign_keys=ON")
            db.execute("PRAGMA journal_mode=WAL")
            with db:
                yield db
        finally:
            db.close()

    def path(self, relative: str) -> Path:
        require(
            bool(re.fullmatch(r"[A-Za-z0-9_./-]+", relative))
            and not relative.startswith("/")
            and ".." not in relative.split("/"),
            "Invalid artifact key",
        )
        path = self.root.joinpath(*relative.split("/"))
        for item in (path, *path.parents):
            if item == self.root:
                break
            require(
                not item.is_symlink() and not getattr(item, "is_junction", lambda: False)(),
                "Artifact path traverses a link",
            )
        require(path.resolve().is_relative_to(self.root), "Artifact path escapes study")
        return path

    def write(self, relative: str, value: Record) -> None:
        path = self.path(relative)
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("xb") as stream:
            stream.write(canonical(value) + b"\n")
            stream.flush()
            os.fsync(stream.fileno())

    def read(self, relative: str) -> Record:
        return loads(self.path(relative).read_bytes())

    def claim(self, case: Record, harness: Record) -> str:
        run_id = uuid.uuid4().hex
        now = utc_now()
        with self.database() as db:
            db.execute("BEGIN IMMEDIATE")
            if db.execute("SELECT 1 FROM runs WHERE case_id=?", (case["id"],)).fetchone():
                raise AlreadyClaimedError(
                    "This case already has a reservation in this study; no retry"
                )
            db.execute(
                "INSERT INTO runs VALUES (?,?,?,?,?,?,?)",
                (case["id"], run_id, "reserved", canonical(harness).decode(), now, now, None),
            )
        self.write(f"runs/{run_id}/case.json", case)
        self.write(
            f"runs/{run_id}/reservation.json",
            {
                "case_id": case["id"],
                "run_id": run_id,
                "harness": harness,
                "study_id": self.study["id"],
                "created_at": now,
            },
        )
        return run_id

    def state(self, run_id: str) -> Record:
        with self.database() as db:
            row = db.execute("SELECT * FROM runs WHERE run_id=?", (run_id,)).fetchone()
        require(row is not None, "Unknown run")
        return dict(row)

    def transition(self, run_id: str, expected: set[str], target: str) -> None:
        with self.database() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT status FROM runs WHERE run_id=?", (run_id,)).fetchone()
            require(
                row is not None and row[0] in expected, "Invalid or already-consumed run transition"
            )
            db.execute(
                "UPDATE runs SET status=?,updated_at=? WHERE run_id=?", (target, utc_now(), run_id)
            )

    def finish_capture(self, run_id: str, capture: Record) -> None:
        with self.database() as db:
            updated = db.execute(
                "UPDATE runs SET status='captured',capture_id=?,updated_at=? "
                "WHERE run_id=? AND status='exposed'",
                (digest(capture), utc_now(), run_id),
            )
            require(updated.rowcount == 1, "Capture transition has already been consumed")

    def call_role(
        self,
        evaluation_id: str,
        role: str,
        context: Record,
        binding: Record,
        invoke: Callable[[Record], Record],
    ) -> Record:
        key = digest([evaluation_id, role])
        encoded_binding = canonical(binding).decode("ascii")
        cached = None
        with self.database() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute(
                "SELECT * FROM roles WHERE evaluation_id=? AND role=?", (evaluation_id, role)
            ).fetchone()
            if row is not None:
                require(
                    row["input_id"] == context["input_id"] and row["binding"] == encoded_binding,
                    "An existing role slot cannot be rebound to another input or implementation",
                )
                if row["state"] != "captured":
                    raise AlreadyClaimedError(
                        "A nonterminal or failed Judge slot must not be retried"
                    )
                cached = row["response_id"]
            else:
                db.execute(
                    "INSERT INTO roles VALUES (?,?,?,?,?,?,?)",
                    (
                        evaluation_id,
                        role,
                        context["input_id"],
                        encoded_binding,
                        "claimed",
                        None,
                        utc_now(),
                    ),
                )
        if cached is not None:
            recorded = self.read(f"roles/{key}/response.json")
            require(digest(recorded) == cached, "Captured Judge response changed")
            original = self.read(f"roles/{key}/request.json")
            require(
                original["context"] == context and original["binding"] == binding,
                "Captured Judge input changed",
            )
            return recorded["response"]
        self.write(
            f"roles/{key}/request.json",
            {"evaluation_id": evaluation_id, "role": role, "context": context, "binding": binding},
        )
        try:
            value = invoke(context)
            recorded = {"response": value, "captured_at": utc_now()}
            self.write(f"roles/{key}/response.json", recorded)
        except (ContractError, InfrastructureError, OSError) as error:
            self.write(
                f"roles/{key}/failure.json",
                {
                    "error": str(error),
                    "at": utc_now(),
                    "evidence": getattr(error, "evidence", {}),
                },
            )
            with self.database() as db:
                db.execute(
                    "UPDATE roles SET state='failed' WHERE evaluation_id=? AND role=?",
                    (evaluation_id, role),
                )
            raise
        with self.database() as db:
            db.execute(
                "UPDATE roles SET state='captured',response_id=? WHERE evaluation_id=? AND role=?",
                (digest(recorded), evaluation_id, role),
            )
        return value

    def claim_grade(self, run_id: str) -> None:
        with self.database() as db:
            db.execute("BEGIN IMMEDIATE")
            run = db.execute("SELECT status FROM runs WHERE run_id=?", (run_id,)).fetchone()
            require(
                run is not None and run[0] == "captured", "Grade requires a completely captured run"
            )
            if db.execute("SELECT 1 FROM grades WHERE run_id=?", (run_id,)).fetchone():
                raise AlreadyClaimedError(
                    "This evaluation slot is already claimed; no Judge resampling"
                )
            db.execute("INSERT INTO grades VALUES (?,?,?)", (run_id, "claimed", utc_now()))

    def finish_grade(self, run_id: str, status: str) -> None:
        with self.database() as db:
            updated = db.execute(
                "UPDATE grades SET status=?,updated_at=? WHERE run_id=? AND status='claimed'",
                (status, utc_now(), run_id),
            )
            require(updated.rowcount == 1, "Grade slot is not in its claimed state")

    def status(self) -> Record:
        with self.database() as db:
            runs = [dict(row) for row in db.execute("SELECT * FROM runs ORDER BY created_at")]
            grades = [dict(row) for row in db.execute("SELECT * FROM grades ORDER BY updated_at")]
            roles = [
                dict(row)
                for row in db.execute(
                    "SELECT evaluation_id,role,state,input_id,created_at FROM roles ORDER BY created_at"
                )
            ]
        return {
            "study_id": self.study["id"],
            "runs": runs,
            "grades": grades,
            "roles": roles,
            "reservations_are_not_proof_of_model_calls": True,
        }

    def audit(self, run_id: str) -> Record:
        from . import assets
        from .evaluators import submission
        from .qualification import checked_case, project
        from .recovery import initial_files, turn_count

        row = self.state(run_id)
        case = self.read(f"runs/{run_id}/case.json")
        qualified = checked_case(case)
        body = qualified["draft"]["body"]
        require(case["id"] == row["case_id"], "Ledger/case mismatch")
        require(row["status"] == "captured", "Run is not completely captured")
        capture = self.read(f"runs/{run_id}/capture.json")
        require(
            digest(capture) == row["capture_id"],
            "Capture manifest differs from its committed ledger",
        )
        require(
            capture["run_id"] == run_id and capture["case_id"] == case["id"],
            "Capture belongs to a different run or case",
        )
        for artifact, expected in capture["artifacts"].items():
            require(
                digest(self.read(f"runs/{run_id}/{artifact}")) == expected,
                "Captured artifact changed: " + artifact,
            )
        count = turn_count(body)
        require(capture["turns"] == count, "Incomplete or invented turn count")
        observed = self.read(f"runs/{run_id}/observations.json")["observations"]
        expected_keys = (
            {"submission.json", "observations.json"}
            | {f"turn-{index}.json" for index in range(1, count + 1)}
            | {f"observation-{index}.json" for index in range(1, len(observed) + 1)}
        )
        require(
            set(capture["artifacts"]) == expected_keys, "Incomplete or unexpected capture inventory"
        )
        replies = []
        current_files = initial_files(body, 1)
        final = None
        for index in range(1, count + 1):
            turn = self.read(f"runs/{run_id}/turn-{index}.json")
            expected_input = project(case, index, replies)
            expected_input["run_id"] = run_id
            expected_input["files"] = assets.inventory(current_files)
            require(turn["released_input"] == expected_input, "Turn input or release order changed")
            final = submission(turn["submission"])
            replies.append(final["answer"])
            current_files = final["files"]
            if index < count:
                new_files = body["releases"][index]["files"]
                require(
                    not set(new_files) & set(current_files),
                    "Future input collision in captured run",
                )
                current_files.update(new_files)
        require(
            final == self.read(f"runs/{run_id}/submission.json"),
            "Final answer differs from final turn",
        )
        for index, value in enumerate(observed, 1):
            require(
                value == self.read(f"runs/{run_id}/observation-{index}.json"),
                "Observation list differs from the captured tool record",
            )
        reservation = self.read(f"runs/{run_id}/reservation.json")
        require(
            reservation["case_id"] == case["id"]
            and reservation["run_id"] == run_id
            and canonical(reservation["harness"]).decode("ascii") == row["harness"],
            "Reservation identity changed",
        )
        return {
            "run_id": run_id,
            "case_id": case["id"],
            "status": "capture_verified",
            "capture_id": digest(capture),
            "actual_model_execution_attested": False,
        }
