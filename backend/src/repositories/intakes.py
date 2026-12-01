from sqlalchemy import and_, select

from src.constants import Action
from src.database import engine
from src.encoding import now_ms
from src.models import inputs, intake_pages, intake_runs, intakes, results, runs
from src.repositories.audit import record
from src.repositories.batches import insert_batch
from src.repositories.runs import insert_run, public


def find_booking(connection, booking_id: str):
    return connection.execute(
        select(intakes).where(intakes.c.id == booking_id)
    ).mappings().first()


def booking_by_key(connection, batch_key: str):
    return connection.execute(
        select(intakes).where(intakes.c.batch_key == batch_key)
    ).mappings().first()


def insert_booking(connection, values: dict):
    connection.execute(intakes.insert().values(**values))
    record(connection, values["owner"], Action.BOOK_INTAKE, values["id"])


def page_rows(connection, booking_id: str) -> dict[str, dict[int, list[dict]]]:
    rows = connection.execute(
        select(intake_pages).where(intake_pages.c.booking_id == booking_id)
        .order_by(intake_pages.c.side, intake_pages.c.page_number)
    ).mappings()
    pages: dict[str, dict[int, list[dict]]] = {"delivery": {}, "pickup": {}}
    for row in rows:
        pages[row["side"]][row["page_number"]] = row["slips"]
    return pages


def find_page(connection, booking_id: str, side: str, page_number: int):
    return connection.execute(
        select(intake_pages).where(and_(
            intake_pages.c.booking_id == booking_id,
            intake_pages.c.side == side,
            intake_pages.c.page_number == page_number,
        ))
    ).mappings().first()


def insert_page(connection, values: dict):
    actor = values.pop("actor")
    connection.execute(intake_pages.insert().values(**values))
    record(connection, actor, Action.RECEIVE_PAGE, values["booking_id"])


def scheduled_run(connection, booking_id: str):
    query = select(*public, results.c.evidence, results.c.checksum, intake_runs.c.input_id).select_from(
        intake_runs.join(runs, intake_runs.c.run_id == runs.c.id).outerjoin(
            results, results.c.run_id == runs.c.id
        )
    ).where(intake_runs.c.booking_id == booking_id)
    row = connection.execute(query).mappings().first()
    if row is None:
        return None
    value = dict(row)
    value["run_id"] = value.pop("id")
    return value


def claim_slot(connection, booking_id: str):
    return connection.execute(
        select(intakes).where(intakes.c.id == booking_id).with_for_update()
    ).mappings().first()


def mark_schedule_error(connection, booking_id: str, error: str | None):
    connection.execute(
        intakes.update().where(intakes.c.id == booking_id).values(schedule_error=error)
    )


def record_schedule(connection, booking_id: str, label: str, payload: dict, owner: str):
    batch = insert_batch(connection, label, payload, owner)
    run = insert_run(connection, batch["id"], owner)
    connection.execute(intake_runs.insert().values(
        booking_id=booking_id, input_id=batch["id"], run_id=run["id"], created_at_ms=now_ms(),
    ))
    connection.execute(
        intakes.update().where(intakes.c.id == booking_id).values(schedule_error=None)
    )
    return run


def run_is_scheduled(connection, booking_id: str) -> bool:
    return connection.scalar(
        select(intake_runs.c.booking_id).where(intake_runs.c.booking_id == booking_id)
    ) is not None


def list_bookings(limit: int, offset: int):
    query = select(intakes).order_by(intakes.c.created_at_ms.desc(), intakes.c.id.desc())
    with engine.connect() as connection:
        return [dict(row) for row in connection.execute(query.limit(limit).offset(offset)).mappings()]


def list_pages(connection, booking_id: str):
    return [
        dict(row) for row in connection.execute(
            select(intake_pages).where(intake_pages.c.booking_id == booking_id)
            .order_by(intake_pages.c.side, intake_pages.c.page_number)
        ).mappings()
    ]


def batch_payload(connection, input_id: str):
    return connection.execute(select(inputs.c.payload).where(inputs.c.id == input_id)).scalar_one_or_none()
