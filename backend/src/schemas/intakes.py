from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field

from src.domain.inputs import Code, Delivery, Pickup


class PageCounts(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    delivery: int = Field(ge=1, le=96)
    pickup: int = Field(ge=1, le=96)


class IntakeCreate(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, str_strip_whitespace=True)
    label: str = Field(min_length=1, max_length=100)
    batch_key: Code
    pages_declared: PageCounts
    partition_count: int = Field(ge=2, le=16)
    build_rows: int = Field(ge=1, le=24)


class DeliveryPage(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    side: Literal["delivery"]
    page_number: int = Field(ge=1, le=96)
    page_count: int = Field(ge=1, le=96)
    slips: list[Delivery] = Field(max_length=96)


class PickupPage(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    side: Literal["pickup"]
    page_number: int = Field(ge=1, le=96)
    page_count: int = Field(ge=1, le=96)
    slips: list[Pickup] = Field(max_length=96)


Page = Annotated[DeliveryPage | PickupPage, Field(discriminator="side")]
