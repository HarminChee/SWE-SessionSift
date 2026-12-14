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
    fields,
    integer,
    loads,
    require,
    utc_now,
)


class Store:
    def __init__(self, root: Path, *, create: bool = True):
        require(not root.is_symlink(), "Study root must not be a link")
        self.root = root.resolve()
        if create:
            self.root.mkdir(parents=True, exist_ok=True, mode=0o700)
        else:
            require(self.root.is_dir(), "Study does not exist")
        marker = self.root / "study.json"
        if not marker.exists():
            require(create, "Study marker is missing")
            require(not any(self.root.iterdir()), "Choose an empty directory for a new study")
            self.write(
                "study.json",
                {"schema": "sessionsift/study/v1", "id": uuid.uuid4().hex, "created_at": utc_now()},
            )
        self.study = self.read("study.json")
        require(self.study["schema"] == "sessionsift/study/v1", "Not a SessionSift study")
        if not create:
            require((self.root / "state.sqlite3").is_file(), "Study ledger is missing")
            return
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
                CREATE TABLE IF NOT EXISTS score_bindings(
                    run_id TEXT PRIMARY KEY, score_id TEXT NOT NULL,
                    case_id TEXT NOT NULL, capture_id TEXT NOT NULL,
                    FOREIGN KEY(run_id) REFERENCES grades(run_id)
                );
            """)

    @contextmanager
    def database(self, *, readonly: bool = False):
        path = self.root / "state.sqlite3"
        db = (
            sqlite3.connect(path.as_uri() + "?mode=ro", uri=True, timeout=15)
            if readonly
            else sqlite3.connect(path, timeout=15)
        )
        db.row_factory = sqlite3.Row
        try:
            db.execute("PRAGMA foreign_keys=ON")
            if not readonly:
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
            require(
                db.execute(
                    "SELECT 1 FROM sqlite_master WHERE type='table' AND name='score_bindings'"
                ).fetchone()
                is not None,
                "Initialize the current study schema before execution; old allowances are not reset",
            )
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
        with self.database(readonly=True) as db:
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
            require(
                db.execute(
                    "SELECT 1 FROM sqlite_master WHERE type='table' AND name='score_bindings'"
                ).fetchone()
                is not None,
                "Final score binding storage is unavailable; no Judge was dispatched",
            )
            run = db.execute("SELECT status FROM runs WHERE run_id=?", (run_id,)).fetchone()
            require(
                run is not None and run[0] == "captured", "Grade requires a completely captured run"
            )
            if db.execute("SELECT 1 FROM grades WHERE run_id=?", (run_id,)).fetchone():
                raise AlreadyClaimedError(
                    "This evaluation slot is already claimed; no Judge resampling"
                )
            db.execute("INSERT INTO grades VALUES (?,?,?)", (run_id, "claimed", utc_now()))

    def finish_grade(self, run_id: str, status: str, *, receipt: Record | None = None) -> None:
        require(status in {"completed", "failed"}, "Invalid terminal grading state")
        with self.database() as db:
            db.execute("BEGIN IMMEDIATE")
            if status == "completed":
                require(receipt is not None, "A completed grade requires its exact score receipt")
                fields(
                    receipt, ("case_id", "run_id", "capture_id", "assurance", "grade", "outcome")
                )
                run = db.execute("SELECT * FROM runs WHERE run_id=?", (run_id,)).fetchone()
                require(
                    run is not None
                    and receipt["case_id"] == run["case_id"]
                    and receipt["run_id"] == run_id
                    and receipt["capture_id"] == run["capture_id"]
                    and receipt["outcome"] == receipt["grade"]["body"]["outcome"],
                    "Score receipt does not bind the captured run",
                )
                require(
                    self.read(f"runs/{run_id}/score.json") == receipt,
                    "Persisted score differs from its ledger binding",
                )
                db.execute(
                    "INSERT INTO score_bindings VALUES (?,?,?,?)",
                    (run_id, digest(receipt), receipt["case_id"], receipt["capture_id"]),
                )
            updated = db.execute(
                "UPDATE grades SET status=?,updated_at=? WHERE run_id=? AND status='claimed'",
                (status, utc_now(), run_id),
            )
            require(updated.rowcount == 1, "Grade slot is not in its claimed state")

    def status(self) -> Record:
        with self.database(readonly=True) as db:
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

    def audit_capture(self, run_id: str) -> Record:
        from .evaluators import submission
        from .policy import Dialogue
        from .qualification import checked_case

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
        dialogue = Dialogue(body)
        count = integer(capture["turns"], "turn count", 1)
        limit = dialogue.policy["max_turns"] if dialogue.policy else 1 + len(dialogue.pending)
        require(count <= limit, "Incomplete or invented turn count")
        observed = self.read(f"runs/{run_id}/observations.json")["observations"]
        expected_keys = (
            {"submission.json", "observations.json"}
            | {f"turn-{index}.json" for index in range(1, count + 1)}
            | {f"observation-{index}.json" for index in range(1, len(observed) + 1)}
        )
        require(
            set(capture["artifacts"]) == expected_keys, "Incomplete or unexpected capture inventory"
        )
        cursor = 0
        current_files = dialogue.visible_files()
        final = None
        for index in range(1, count + 1):
            turn = self.read(f"runs/{run_id}/turn-{index}.json")
            expected_input = dialogue.packet(case["id"], current_files)
            expected_input["run_id"] = run_id
            require(turn["released_input"] == expected_input, "Turn input or release order changed")
            final = submission(turn["submission"])
            require(not dialogue.locked or final["files"] == current_files, "Premature edit")
            stop = False
            end = cursor
            if dialogue.policy:
                meta = fields(turn["policy"], ("final", "observed", "released"))
                stop = meta["final"]
                end = integer(meta["observed"], "observation count", cursor)
                require(end <= len(observed), "Missing policy observations")
            additions = dialogue.advance(final["answer"], observed[cursor:end], stop)
            cursor = end
            if dialogue.policy:
                require(meta["released"] == dialogue.released, "Policy replay differs from capture")
            require(dialogue.closed == (index == count), "Incomplete or invented turn count")
            current_files = final["files"]
            require(
                not set(additions) & set(current_files), "Future input collision in captured run"
            )
            current_files.update(additions)
        require(not dialogue.policy or cursor == len(observed), "Unbound policy observations")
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
            **({"policy_releases": dialogue.released} if dialogue.policy else {}),
        }

    def audit(self, run_id: str) -> Record:
        from .evaluators import TwoJudges, verify_grade
        from .qualification import checked_case

        capture = self.audit_capture(run_id)
        with self.database(readonly=True) as db:
            db.execute("BEGIN")
            graded = db.execute("SELECT status FROM grades WHERE run_id=?", (run_id,)).fetchone()
            require(
                graded is not None and graded["status"] == "completed",
                "No completed score; use capture-only audit for execution evidence",
            )
            has_bindings = db.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='score_bindings'"
            ).fetchone()
            require(
                has_bindings is not None,
                "Legacy score has no original score binding; it cannot be retroactively certified",
            )
            anchor = db.execute("SELECT * FROM score_bindings WHERE run_id=?", (run_id,)).fetchone()
            require(
                anchor is not None,
                "Legacy or incomplete score has no original binding; no digest was backfilled",
            )
            score = self.read(f"runs/{run_id}/score.json")
            require(
                digest(score) == anchor["score_id"], "Final score differs from its committed digest"
            )
            fields(score, ("case_id", "run_id", "capture_id", "assurance", "grade", "outcome"))
            case = self.read(f"runs/{run_id}/case.json")
            qualified = checked_case(case)
            require(
                score["case_id"] == case["id"] == anchor["case_id"]
                and score["run_id"] == run_id
                and score["capture_id"] == capture["capture_id"] == anchor["capture_id"]
                and score["assurance"] == qualified["assurance"],
                "Final score case, capture or assurance binding mismatch",
            )
            submitted = self.read(f"runs/{run_id}/submission.json")
            observed = self.read(f"runs/{run_id}/observations.json")["observations"]
            binding = qualified["calibration"]["body"]["evaluator"]
            grade = verify_grade(
                score["grade"],
                qualified["draft"],
                submitted,
                binding,
                "run:" + run_id,
                True,
                released=capture.get("policy_releases"),
            )
            require(
                grade["observations"] == observed and score["outcome"] == grade["outcome"],
                "Score outcome or observation view differs from the captured evaluation",
            )
            if (
                binding["id"] == TwoJudges.evaluator_id
                and binding["execution_kind"] == "model"
                and grade["outcome"] != "INFRA_ERROR"
            ):
                self._audit_judge_origins(db, qualified["draft"]["body"], submitted, grade)
        return {
            **capture,
            "status": "score_verified",
            "score_id": anchor["score_id"],
            "outcome": score["outcome"],
            "new_model_calls": 0,
        }

    def _audit_judge_origins(
        self, db: sqlite3.Connection, body: Record, submitted: Record, grade: Record
    ) -> None:
        from .evaluators import judge_context, judge_packets

        context = judge_context(body, submitted, grade["input_id"], grade["evaluation_id"])
        for expected_context in judge_packets(context):
            for role in grade["evaluator"]["judges"]:
                row = db.execute(
                    "SELECT * FROM roles WHERE evaluation_id=? AND role=?",
                    (expected_context["evaluation_id"], role),
                ).fetchone()
                require(
                    row is not None
                    and row["state"] == "captured"
                    and row["input_id"] == expected_context["input_id"]
                    and loads(row["binding"]) == grade["evaluator"],
                    "Original Judge call binding is absent or changed",
                )
                key = digest([expected_context["evaluation_id"], role])
                request = self.read(f"roles/{key}/request.json")
                response = self.read(f"roles/{key}/response.json")
                require(
                    request
                    == {
                        "evaluation_id": expected_context["evaluation_id"],
                        "role": role,
                        "context": expected_context,
                        "binding": grade["evaluator"],
                    },
                    "Original Judge request differs from the actual evaluation",
                )
                require(
                    digest(response) == row["response_id"]
                    and response["response"]
                    == grade["details"]["judgments"][expected_context["evaluation_id"]][role],
                    "Final grade is not the retained original Judge response",
                )
