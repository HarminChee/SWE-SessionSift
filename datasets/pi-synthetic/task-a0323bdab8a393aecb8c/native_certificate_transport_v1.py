"""Losslessly compact repeated native control evidence without changing decisions or reasons."""

import base64
import binascii
import gzip
import zlib

from swe_sessionsift.contracts import ContractError, byte_digest, canonical, digest, fields, loads, require


MAX_BYTES = 64 * 1024 * 1024


def summaries(controls):
    return [
        {
            "id": row["id"], "outcome": row["outcome"],
            "criterion_decisions": {key: value["decision"] for key, value in row["criteria"].items()},
            "complete_criteria_sha256": digest(row["criteria"]),
            "isolation": row["isolation"],
        }
        for row in controls
    ]


def compact_controls(certificate):
    controls = certificate["controls"]
    raw = canonical(controls)
    require(len(raw) <= MAX_BYTES, "Control evidence exceeds the declared transport bound")
    result = {
        **certificate,
        "schema": "sessionsift.dataset-package-validation/v2",
        "controls": summaries(controls),
        "complete_controls": {
            "encoding": "gzip+base64/canonical-json",
            "bytes": len(raw),
            "sha256": byte_digest(raw),
            "data": base64.b64encode(gzip.compress(raw, compresslevel=9, mtime=0)).decode("ascii"),
        },
        "control_evidence_transport_only": True,
    }
    require(expand_controls(result) == controls, "Lossless control transport roundtrip failed")
    return result


def expand_controls(certificate):
    if "complete_controls" not in certificate:
        require(certificate["schema"] != "sessionsift.dataset-package-validation/v2", "The v2 certificate requires its complete evidence")
        return certificate.get("controls")
    require(certificate["schema"] == "sessionsift.dataset-package-validation/v2" and certificate["control_evidence_transport_only"] is True, "Unsupported control-evidence transport")
    record = fields(certificate["complete_controls"], ("encoding", "bytes", "sha256", "data"))
    require(record["encoding"] == "gzip+base64/canonical-json", "Unknown evidence encoding")
    size = record["bytes"]
    require(type(size) is int and 0 < size <= MAX_BYTES, "Invalid uncompressed evidence size")
    require(isinstance(record["data"], str) and len(record["data"]) <= MAX_BYTES * 2, "Invalid compressed evidence size")
    try:
        compressed = base64.b64decode(record["data"], validate=True)
        decoder = zlib.decompressobj(16 + zlib.MAX_WBITS)
        raw = decoder.decompress(compressed, size + 1)
    except (binascii.Error, ValueError, zlib.error) as error:
        raise ContractError("Invalid compressed control evidence") from error
    require(
        decoder.eof and not decoder.unconsumed_tail and not decoder.unused_data
        and len(raw) == size and byte_digest(raw) == record["sha256"],
        "Control evidence bytes, size or stream closure differ",
    )
    controls = loads(raw)
    require(isinstance(controls, list) and canonical(controls) == raw, "Control evidence is not exact canonical JSON")
    require(certificate["controls"] == summaries(controls), "Public control summary differs from complete evidence")
    return controls
