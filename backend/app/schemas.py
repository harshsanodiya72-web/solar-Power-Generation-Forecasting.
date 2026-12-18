"""Pydantic models = response/request ka format + validation."""
from datetime import date
from pydantic import BaseModel, model_validator


class DateRange(BaseModel):
    start: date
    end: date

    @model_validator(mode="after")
    def check(self):
        if self.end < self.start:
            raise ValueError("end date must be >= start date")
        if (self.end - self.start).days > 3660:
            raise ValueError("range too large (max 10 years)")
        return self
