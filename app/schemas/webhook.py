from typing import Literal

from pydantic import BaseModel, ConfigDict


class HubSpotWebhookResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: Literal["accepted"]
    received_events: int
    inserted_events: int
    duplicate_events: int