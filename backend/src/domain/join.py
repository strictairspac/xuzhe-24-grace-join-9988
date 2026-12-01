from collections import defaultdict

from sqlalchemy import Connection

from .workspace import Side, add_candidates, pages, partition_sizes


def execute_partition(
    connection: Connection, partition: int, deliveries: int, pickups: int, budget: int
) -> dict:
    build: Side = "delivery" if deliveries <= pickups else "pickup"
    probe: Side = "pickup" if build == "delivery" else "delivery"
    stats = {
        "partition": partition,
        "delivery_rows": deliveries,
        "pickup_rows": pickups,
        "build_side": None,
        "strategy": "skip_unpaired",
        "build_passes": 0,
        "peak_build_rows": 0,
        "probe_row_reads": 0,
        "candidate_pairs": 0,
    }
    if not min(deliveries, pickups):
        return stats

    stats["build_side"] = build
    stats["strategy"] = "partition_hash" if min(deliveries, pickups) <= budget else "blocked_hash"
    for build_page in pages(connection, build, partition, budget):
        hashed = defaultdict(list)
        for row in build_page:
            hashed[row.hire_tag].append(row.slip_id)
        stats["build_passes"] += 1
        stats["peak_build_rows"] = max(stats["peak_build_rows"], len(build_page))
        for probe_page in pages(connection, probe, partition, budget):
            stats["probe_row_reads"] += len(probe_page)
            for row in probe_page:
                matches = hashed.get(row.hire_tag, [])
                add_candidates(connection, build, matches, row.slip_id)
                stats["candidate_pairs"] += len(matches)
    return stats


def grace_join(connection: Connection, count: int, budget: int) -> list[dict]:
    delivery_sizes = partition_sizes(connection, "delivery")
    pickup_sizes = partition_sizes(connection, "pickup")
    return [
        execute_partition(
            connection, partition, delivery_sizes.get(partition, 0), pickup_sizes.get(partition, 0), budget,
        )
        for partition in range(count)
    ]
