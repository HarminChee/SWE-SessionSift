"""A complete synthetic workflow; replace author/reviewer/harness inputs with authorized roles."""

import argparse
import json
from pathlib import Path

from swe_sessionsift.demo import fixtures, scripted_reply, synthetic_reviews
from swe_sessionsift.execution import collect, score
from swe_sessionsift.qualification import calibrate, qualify
from swe_sessionsift.recovery import prepare
from swe_sessionsift.sources import normalize
from swe_sessionsift.store import Store


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    source, proposal, evidence, controls, evaluator = fixtures("files")
    session = normalize(source)
    draft = prepare(session, proposal, evidence)
    calibration = calibrate(draft, controls, evaluator)
    # Real use requires two authenticated independent reviewers, not this fixture helper.
    reviews = synthetic_reviews(draft, calibration)
    case = qualify(draft, calibration, reviews)
    study = Store(args.output)
    study.write("case.json", case)
    capture = collect(
        case,
        study,
        lambda public, files: scripted_reply(public, files, "files"),
        harness={"id": "example-script", "version": "1", "kind": "synthetic"},
    )
    result = score(study, capture["run_id"], evaluator)
    print(
        json.dumps(
            {
                "outcome": result["outcome"],
                "run_id": capture["run_id"],
                "assurance": "synthetic",
                "model_calls": 0,
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
