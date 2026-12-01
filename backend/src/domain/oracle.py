from sqlalchemy import Connection, text

from .workspace import MATCHES, TABLES


def verify_join(connection: Connection, emitted: int) -> dict:
    deliveries, pickups = TABLES["delivery"], TABLES["pickup"]
    native = connection.scalar(text(
        f"SELECT COUNT(*) FROM {deliveries} d JOIN {pickups} p ON d.hire_tag=p.hire_tag"
    ))
    missing = connection.scalar(text(
        f"SELECT COUNT(*) FROM {deliveries} d JOIN {pickups} p ON d.hire_tag=p.hire_tag "
        f"LEFT JOIN {MATCHES} c ON c.delivery_id=d.slip_id AND c.pickup_id=p.slip_id "
        "WHERE c.delivery_id IS NULL"
    ))
    actual = connection.scalar(text(f"SELECT COUNT(*) FROM {MATCHES}"))
    # The candidate table's composite primary key rules out duplicate identities.
    # If none of the reference pairs is missing, equal cardinalities exclude all extras.
    if missing or actual != native or actual != emitted:
        raise RuntimeError("候选对与原生等值连接存在差异")
    return {"native_pairs": native, "emitted_pairs": actual, "missing_pairs": missing, "exact": True}


def candidate_preview(connection: Connection, limit: int) -> list[dict]:
    rows = connection.execute(text(
        f"SELECT delivery_id, pickup_id FROM {MATCHES} ORDER BY delivery_id, pickup_id LIMIT :limit"
    ), {"limit": limit})
    return [dict(row) for row in rows.mappings()]


def match_counts(connection: Connection, column: str) -> dict[str, int]:
    if column not in ("delivery_id", "pickup_id"):
        raise ValueError("unexpected candidate column")
    return dict(connection.execute(text(
        f"SELECT {column}, COUNT(*) FROM {MATCHES} GROUP BY {column}"
    )).tuples().all())


def uniquely_paired_pickups(connection: Connection) -> dict[str, str]:
    return dict(connection.execute(text(
        f"SELECT delivery_id, MIN(pickup_id) FROM {MATCHES} "
        "GROUP BY delivery_id HAVING COUNT(*) = 1"
    )).tuples().all())
