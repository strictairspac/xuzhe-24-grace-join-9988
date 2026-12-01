from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Response

from src.schemas.intakes import IntakeCreate, Page
from src.security.access import Actor, actor, can_write
from src.services.intakes import (
    IntakeNotFound, IntakeRejected, IntakeSchedulingError, book_intake, list_intake,
    read_intake, receive_page, retry,
)


router = APIRouter(prefix="/api/intakes", tags=["intakes"])


def _missing(error: IntakeNotFound) -> HTTPException:
    return HTTPException(404, str(error))


def _reject(error: IntakeRejected) -> HTTPException:
    return HTTPException(409, error.detail)


@router.get("", dependencies=[Depends(actor)])
def index(limit: int = Query(20, ge=1, le=100), offset: int = Query(0, ge=0)):
    return {"items": list_intake(limit, offset), "limit": limit, "offset": offset}


@router.post("", status_code=201)
def book(body: IntakeCreate, current: Actor = Depends(can_write)):
    try:
        return book_intake(
            body.label, body.batch_key, body.pages_declared.model_dump(),
            body.partition_count, body.build_rows, current.email,
        )
    except IntakeRejected as error:
        raise _reject(error) from error


@router.get("/{booking_id}", dependencies=[Depends(actor)])
def detail(booking_id: UUID):
    try:
        return read_intake(str(booking_id))
    except IntakeNotFound as error:
        raise _missing(error) from error


@router.post("/{booking_id}/pages")
def page(booking_id: UUID, body: Page, response: Response, current: Actor = Depends(can_write)):
    try:
        result = receive_page(
            str(booking_id), body.side, body.page_number, body.page_count,
            [slip.model_dump(mode="json") for slip in body.slips], current.email,
        )
    except IntakeNotFound as error:
        raise _missing(error) from error
    except IntakeRejected as error:
        raise _reject(error) from error
    # A verbatim replay of a stored page is accepted, but nothing new was stored.
    response.status_code = 200 if result["duplicate"] else 201
    return result


@router.post("/{booking_id}/schedule")
def schedule_again(booking_id: UUID, current: Actor = Depends(can_write)):
    try:
        return retry(str(booking_id))
    except IntakeNotFound as error:
        raise _missing(error) from error
    except IntakeRejected as error:
        raise _reject(error) from error
    except IntakeSchedulingError as error:
        raise HTTPException(503, str(error)) from error
