from contextlib import contextmanager
from itertools import islice
from typing import Iterator, Literal

from sqlalchemy import Connection, text

from .inputs import Payload
from .partitions import stage_rows


Side = Literal["delivery", "pickup"]
TABLES = {"delivery": "hire_delivery", "pickup": "hire_pickup"}
MATCHES = "hire_candidate"
SLIP_COLUMNS = """
    slip_id VARCHAR(32) CHARACTER SET ascii COLLATE ascii_bin PRIMARY KEY,
    hire_tag VARCHAR(32) CHARACTER SET ascii COLLATE ascii_bin,
    partition_id INT,
    KEY by_partition (partition_id, slip_id),
    KEY by_hire_tag (hire_tag)
"""


@contextmanager
def staging(connection: Connection, payload: Payload):
    created = []
    try:
        for side, slips in (("delivery", payload.deliveries), ("pickup", payload.pickups)):
            table = TABLES[side]
            connection.execute(text(f"CREATE TEMPORARY TABLE {table} ({SLIP_COLUMNS}) ENGINE=InnoDB"))
            created.append(table)
            insert = text(
                f"INSERT INTO {table} (slip_id, hire_tag, partition_id) "
                "VALUES (:slip_id, :hire_tag, :partition_id)"
            )
            rows = stage_rows(slips, payload.partition_count)
            while chunk := list(islice(rows, payload.build_rows)):
                connection.execute(insert, chunk)
        connection.execute(text(f"""
            CREATE TEMPORARY TABLE {MATCHES} (
                delivery_id VARCHAR(32) CHARACTER SET ascii COLLATE ascii_bin NOT NULL,
                pickup_id VARCHAR(32) CHARACTER SET ascii COLLATE ascii_bin NOT NULL,
                PRIMARY KEY (delivery_id, pickup_id),
                KEY by_pickup (pickup_id)
            ) ENGINE=InnoDB
        """))
        created.append(MATCHES)
        yield
    finally:
        for table in reversed(created):
            try:
                connection.execute(text(f"DROP TEMPORARY TABLE IF EXISTS {table}"))
            except Exception:
                connection.invalidate()
                raise


def partition_sizes(connection: Connection, side: Side) -> dict[int, int]:
    statement = text(
        f"SELECT partition_id, COUNT(*) FROM {TABLES[side]} "
        "WHERE partition_id IS NOT NULL GROUP BY partition_id"
    )
    return dict(connection.execute(statement).tuples().all())


def pages(connection: Connection, side: Side, partition: int, size: int) -> Iterator[list]:
    statement = text(
        f"SELECT slip_id, hire_tag FROM {TABLES[side]} "
        "WHERE partition_id = :partition AND slip_id > :after "
        "ORDER BY slip_id LIMIT :page_size"
    )
    after = ""
    while True:
        batch = connection.execute(
            statement, {"partition": partition, "after": after, "page_size": size}
        ).all()
        if not batch:
            return
        yield batch
        if len(batch) < size:
            return
        after = batch[-1].slip_id


def add_candidates(connection: Connection, build_side: Side, build_ids: list[str], probe_id: str):
    if build_side == "delivery":
        candidates = [{"delivery": slip_id, "pickup": probe_id} for slip_id in build_ids]
    else:
        candidates = [{"delivery": probe_id, "pickup": slip_id} for slip_id in build_ids]
    if candidates:
        connection.execute(text(
            f"INSERT INTO {MATCHES} (delivery_id, pickup_id) VALUES (:delivery, :pickup)"
        ), candidates)
