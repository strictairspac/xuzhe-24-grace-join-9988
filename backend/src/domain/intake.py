from collections import Counter
from typing import Literal

from src.encoding import checksum

Side = Literal["delivery", "pickup"]
SIDES: tuple[Side, ...] = ("delivery", "pickup")
SLIPS_PER_SIDE = 96
SLIP_ID = {"delivery": "delivery_id", "pickup": "pickup_id"}


def page_checksum(page_count: int, slips: list[dict]) -> str:
    return checksum({"page_count": page_count, "slips": slips})


def slip_id(side: Side, slip: dict) -> str:
    return slip[SLIP_ID[side]]


def describe_side(declared: int | None, pages: dict[int, list[dict]], side: Side) -> dict:
    received = sorted(pages)
    missing = [] if declared is None else [number for number in range(1, declared + 1) if number not in pages]
    counts = Counter(
        slip_id(side, slip) for page in received for slip in pages[page]
    )
    duplicates = sorted(identifier for identifier, count in counts.items() if count > 1)
    slips = sum(counts.values())
    issues = []
    if declared is None:
        issues.append("missing_page_count")
    elif missing:
        issues.append("missing_pages")
    if duplicates:
        issues.append("duplicate_slip_ids")
    if slips > SLIPS_PER_SIDE:
        issues.append("too_many_slips")
    return {
        "side": side,
        "page_count": declared,
        "pages_received": received,
        "missing_pages": missing,
        "slip_count": slips,
        "duplicate_slip_ids": duplicates,
        "issues": issues,
    }


def assemble(pages: dict[int, list[dict]]) -> list[dict]:
    return [slip for number in sorted(pages) for slip in pages[number]]


def evaluate(
    delivery_declared: int | None,
    delivery_pages: dict[int, list[dict]],
    pickup_declared: int | None,
    pickup_pages: dict[int, list[dict]],
) -> dict:
    sides = {
        "delivery": describe_side(delivery_declared, delivery_pages, "delivery"),
        "pickup": describe_side(pickup_declared, pickup_pages, "pickup"),
    }
    payload = {
        "deliveries": assemble(delivery_pages),
        "pickups": assemble(pickup_pages),
    }
    reasons = [f"{side}:{issue}" for side in SIDES for issue in sides[side]["issues"]]
    if not (payload["deliveries"] or payload["pickups"]):
        reasons.append("no_slips")
    ready = not reasons
    return {"sides": sides, "payload": payload, "reasons": reasons, "ready": ready}
