from collections import Counter

from sqlalchemy import Connection

from .inputs import Delivery, Payload, Pickup
from .oracle import match_counts, uniquely_paired_pickups


def classify(delivery: Delivery, pickup: Pickup | None, candidate_count: int, pickup_count: int) -> list[str]:
    if delivery.hire_tag is None:
        return ["missing_delivery_tag"]
    if candidate_count == 0:
        return ["unreturned"]
    if candidate_count != 1 or pickup_count != 1:
        return ["ambiguous_tag"]
    assert pickup is not None
    issues = []
    if pickup.units != delivery.units:
        issues.append("short_return" if pickup.units < delivery.units else "over_return")
    if pickup.condition != "ok":
        issues.append(pickup.condition)
    return issues


def handoff(connection: Connection, payload: Payload) -> dict:
    delivery_counts = match_counts(connection, "delivery_id")
    pickup_counts = match_counts(connection, "pickup_id")
    pickups_by_id = {row.pickup_id: row for row in payload.pickups}
    sole_candidates = uniquely_paired_pickups(connection)
    pickup_exceptions = [
        {"pickup_id": row.pickup_id, "issue": "missing_pickup_tag" if row.hire_tag is None else "orphan_pickup"}
        for row in sorted(payload.pickups, key=lambda record: record.pickup_id)
        if row.pickup_id not in pickup_counts
    ]
    releases = []
    delivery_reviews = []
    for row in sorted(payload.deliveries, key=lambda record: record.delivery_id):
        pickup = pickups_by_id.get(sole_candidates.get(row.delivery_id))
        pickup_count = pickup_counts[pickup.pickup_id] if pickup else 0
        candidate_count = delivery_counts.get(row.delivery_id, 0)
        issues = classify(row, pickup, candidate_count, pickup_count)
        pickup_id = pickup.pickup_id if pickup else None
        entry = {"delivery_id": row.delivery_id, "pickup_id": pickup_id, "candidate_count": candidate_count}
        if issues:
            delivery_reviews.append({**entry, "issues": issues})
        else:
            releases.append({**entry, "units": row.units})
    counts = Counter(issue for row in delivery_reviews for issue in row["issues"])
    counts.update(row["issue"] for row in pickup_exceptions)
    return {
        "refund_candidates": releases,
        "delivery_reviews": delivery_reviews,
        "pickup_exceptions": pickup_exceptions,
        "issue_counts": dict(counts),
        "can_close_without_review": not (delivery_reviews or pickup_exceptions),
    }
