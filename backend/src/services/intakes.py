import logging

from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError

from src.database import engine
from src.domain.intake import Side, evaluate, page_checksum
from src.encoding import new_id, now_ms
from src.models import intakes
from src.repositories.intakes import (
    booking_by_key, claim_slot, find_booking, find_page, insert_booking, insert_page,
    list_pages, mark_schedule_error, page_rows, record_schedule, run_is_scheduled,
    scheduled_run,
)


logger = logging.getLogger(__name__)
SIDE_KEY = {"delivery": "delivery_page_count", "pickup": "pickup_page_count"}


class IntakeRejected(Exception):
    def __init__(self, detail: str):
        super().__init__(detail)
        self.detail = detail


class IntakeNotFound(Exception):
    pass


class IntakeSchedulingError(Exception):
    pass


def _view(connection, booking, run) -> dict:
    pages = page_rows(connection, booking["id"])
    outcome = evaluate(
        booking["delivery_page_count"], pages["delivery"],
        booking["pickup_page_count"], pages["pickup"],
    )
    if booking["schedule_error"]:
        state = "scheduling_failed"
    elif run is not None:
        state = "scheduled"
    else:
        state = "waiting"
    return {
        "id": booking["id"],
        "batch_key": booking["batch_key"],
        "label": booking["label"],
        "owner": booking["owner"],
        "pages_declared": {
            "delivery": booking["delivery_page_count"],
            "pickup": booking["pickup_page_count"],
        },
        "partition_count": booking["partition_count"],
        "build_rows": booking["build_rows"],
        "state": state,
        "ready": outcome["ready"],
        "sides": outcome["sides"],
        "reasons": outcome["reasons"],
        "schedule_error": booking["schedule_error"],
        "run": run,
        "pages": [
            {"side": page["side"], "page_number": page["page_number"], "checksum": page["checksum"]}
            for page in list_pages(connection, booking["id"])
        ],
        "created_at_ms": booking["created_at_ms"],
    }


def _existing_view(booking_id: str) -> dict:
    with engine.connect() as connection:
        booking = find_booking(connection, booking_id)
        if booking is None:
            raise IntakeNotFound("Booking not found")
        return _view(connection, booking, scheduled_run(connection, booking["id"]))


def book_intake(
    label: str, batch_key: str, pages_declared: dict, partition_count: int, build_rows: int, owner: str,
):
    with engine.begin() as connection:
        booking = booking_by_key(connection, batch_key)
        created = booking is None
        if created:
            booking = {
                "id": new_id(), "batch_key": batch_key, "label": label, "owner": owner,
                "delivery_page_count": pages_declared["delivery"],
                "pickup_page_count": pages_declared["pickup"],
                "partition_count": partition_count, "build_rows": build_rows,
                "schedule_error": None, "created_at_ms": now_ms(),
            }
            insert_booking(connection, booking)
        else:
            declared = {
                "delivery": booking["delivery_page_count"], "pickup": booking["pickup_page_count"],
            }
            if (declared != pages_declared or booking["partition_count"] != partition_count
                    or booking["build_rows"] != build_rows):
                raise IntakeRejected("Batch key is already booked with different declarations")
        booking_id = booking["id"]
    # A repeat booking never queues a second run; it only retries scheduling if the
    # earlier attempt could not queue one.
    schedule(booking_id)
    return {"created": created, "booking": _existing_view(booking_id)}


def receive_page(
    booking_id: str, side: Side, page_number: int, page_count: int, slips: list[dict], actor: str,
):
    checksum = page_checksum(page_count, slips)
    with engine.begin() as connection:
        booking = claim_slot(connection, booking_id)
        if booking is None:
            raise IntakeNotFound("Booking not found")
        declared = booking[SIDE_KEY[side]]
        if page_count != declared:
            raise IntakeRejected(
                f"Page count {page_count} does not match the {declared} pages declared for {side}"
            )
        if not 1 <= page_number <= declared:
            raise IntakeRejected(f"Page number {page_number} is outside 1..{declared}")
        previous = find_page(connection, booking_id, side, page_number)
        if previous is None:
            insert_page(connection, {
                "booking_id": booking_id, "side": side, "page_number": page_number,
                "checksum": checksum, "slips": slips, "created_at_ms": now_ms(), "actor": actor,
            })
            duplicate = False
        elif previous["checksum"] == checksum:
            duplicate = True
        else:
            raise IntakeRejected("Page content changed since it was received; return it to the sender")
    scheduled = schedule(booking_id)
    return {
        "duplicate": duplicate, "scheduled": scheduled,
        "booking": _existing_view(booking_id),
    }


def schedule(booking_id: str, force: bool = False) -> bool:
    """Queue exactly one run once every declared page is present.

    The booking row lock serializes page receipt and scheduling, so concurrent
    arrivals that complete the batch, a later retry, and a repeated check all
    observe a single scheduled run. A scheduling failure leaves the received
    pages in place and is recorded so the caller can retry with the same booking;
    ``force`` makes that failure surface as an exception instead of a quiet wait.
    """
    try:
        with engine.begin() as connection:
            booking = claim_slot(connection, booking_id)
            if booking is None:
                raise IntakeRejected("Booking not found")
            if run_is_scheduled(connection, booking_id):
                if booking["schedule_error"]:
                    mark_schedule_error(connection, booking_id, None)
                return False
            pages = page_rows(connection, booking_id)
            outcome = evaluate(
                booking["delivery_page_count"], pages["delivery"],
                booking["pickup_page_count"], pages["pickup"],
            )
            if not outcome["ready"]:
                # Incomplete, duplicated, or tagless sides keep the booking waiting.
                return False
            record_schedule(
                connection, booking_id, booking["label"],
                {**outcome["payload"], "partition_count": booking["partition_count"],
                 "build_rows": booking["build_rows"]},
                booking["owner"],
            )
        return True
    except IntakeRejected:
        raise
    except IntakeNotFound:
        raise
    except SQLAlchemyError as error:
        logger.exception("Could not queue intake %s", booking_id)
        try:
            with engine.begin() as connection:
                mark_schedule_error(connection, booking_id, "Queueing failed; received pages were kept")
        except SQLAlchemyError:
            logger.exception("Could not record queueing failure for %s", booking_id)
        if force:
            raise IntakeSchedulingError("Queueing failed; received pages were kept") from error
        return False


def retry(booking_id: str) -> dict:
    scheduled = schedule(booking_id, force=True)
    return {"scheduled": scheduled, "booking": _existing_view(booking_id)}


def read_intake(booking_id: str) -> dict:
    return _existing_view(booking_id)


def list_intake(limit: int, offset: int):
    with engine.connect() as connection:
        bookings = connection.execute(
            select(intakes).order_by(intakes.c.created_at_ms.desc(), intakes.c.id.desc())
            .limit(limit).offset(offset)
        ).mappings().all()
        return [_view(connection, booking, scheduled_run(connection, booking["id"])) for booking in bookings]
