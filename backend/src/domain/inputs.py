from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator


Code = Annotated[str, Field(min_length=1, max_length=32, pattern=r"^[A-Z0-9][A-Z0-9_-]*$")]
Condition = Literal["ok", "repair", "discard"]


class StrictRecord(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class Delivery(StrictRecord):
    delivery_id: Code
    hire_tag: Code | None
    units: int = Field(ge=1, le=999)


class Pickup(StrictRecord):
    pickup_id: Code
    hire_tag: Code | None
    units: int = Field(ge=0, le=999)
    condition: Condition


class Payload(StrictRecord):
    deliveries: list[Delivery] = Field(max_length=96)
    pickups: list[Pickup] = Field(max_length=96)
    partition_count: int = Field(ge=2, le=16)
    build_rows: int = Field(ge=1, le=24)

    @model_validator(mode="after")
    def unique_slips(self) -> "Payload":
        if not (self.deliveries or self.pickups):
            raise ValueError("至少提交一张送抵单或返库验收单")
        if len({row.delivery_id for row in self.deliveries}) != len(self.deliveries):
            raise ValueError("送抵单编号必须唯一")
        if len({row.pickup_id for row in self.pickups}) != len(self.pickups):
            raise ValueError("返库验收单编号必须唯一")
        return self
