import re
from typing import Self

from pydantic import (
    BaseModel,
    ConfigDict,
    EmailStr,
    Field,
    field_validator,
    model_validator,
)


class DealCreateRequest(BaseModel):

    model_config = ConfigDict(
        str_strip_whitespace=True,
        extra="forbid",
    )

    deal_name: str = Field(min_length=2, max_length=255)

    firstname: str = Field(min_length=1, max_length=100)
    lastname: str = Field(min_length=1, max_length=100)

    email: EmailStr | None = None
    phone: str | None = Field(default=None, max_length=40)

    source: str | None = Field(default=None, max_length=100)
    event: str | None = Field(default=None, max_length=255)
    note: str | None = Field(default=None, max_length=10000)

    @field_validator(
        "email",
        "phone",
        "source",
        "event",
        "note",
        mode="before",
    )
    @classmethod
    def empty_string_to_none(cls, value):
        if isinstance(value, str) and not value.strip():
            return None
        return value

    @field_validator("phone")
    @classmethod
    def normalize_phone(cls, value):
        if value is None:
            return None

        normalized = re.sub(r"[\s().-]", "", value)

        if not re.fullmatch(r"\+?[0-9]{7,15}", normalized):
            raise ValueError(
                "Phone must contain 7-15 digits, "
                "with an optional leading +."
            )

        return normalized

    @model_validator(mode="after")
    def require_contact_channel(self) -> Self:
        if not self.email and not self.phone:
            raise ValueError(
                "At least one of email or phone is required."
            )

        return self