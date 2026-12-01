from hashlib import blake2s

from .inputs import Delivery, Pickup


def partition_id(tag: str, count: int) -> int:
    digest = blake2s(tag.encode("ascii"), digest_size=8).digest()
    return int.from_bytes(digest, byteorder="big") % count


def stage_rows(slips: list[Delivery] | list[Pickup], count: int):
    for slip in slips:
        slip_id = slip.delivery_id if isinstance(slip, Delivery) else slip.pickup_id
        yield {
            "slip_id": slip_id,
            "hire_tag": slip.hire_tag,
            "partition_id": None if slip.hire_tag is None else partition_id(slip.hire_tag, count),
        }
