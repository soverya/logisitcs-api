"""Read-only summaries embedded in other resources' responses (design decision 14)."""

import uuid

from pydantic import BaseModel


class CompanySummary(BaseModel):
    id: uuid.UUID
    name: str
    country: str
