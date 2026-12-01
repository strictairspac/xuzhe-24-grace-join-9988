from sqlalchemy import Engine

from .handoff import handoff
from .inputs import Payload
from .join import grace_join
from .oracle import candidate_preview, verify_join
from .workspace import staging


CANDIDATE_PREVIEW_LIMIT = 100


def compute(payload: Payload, db: Engine) -> dict:
    with db.begin() as connection, staging(connection, payload):
        partitions = grace_join(connection, payload.partition_count, payload.build_rows)
        emitted = sum(partition["candidate_pairs"] for partition in partitions)
        reference = verify_join(connection, emitted)
        candidates = candidate_preview(connection, CANDIDATE_PREVIEW_LIMIT)
        return {
            "build_row_budget": payload.build_rows,
            "partitions": partitions,
            "candidate_preview": candidates,
            "candidate_preview_truncated": emitted > len(candidates),
            "reference": reference,
            "handoff": handoff(connection, payload),
        }
