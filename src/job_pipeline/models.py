from __future__ import annotations

from datetime import date
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, HttpUrl


class JobRecord(BaseModel):
    model_config = ConfigDict(extra="forbid")

    job_title: str = Field(min_length=1)
    company_name: str = Field(min_length=1)
    location: str = Field(min_length=1)
    experience_required: str = Field(min_length=1)
    degree_eligibility: Literal["B.Sc. / BCA", "Any Graduate", "Unclear"]
    employment_type: Literal["Full-time", "Internship", "Contract"]
    posted_date: date | None
    apply_url: HttpUrl
    source_platform: str = Field(min_length=1)
    relevance_score: int = Field(ge=0, le=100)
    reasoning: str = Field(min_length=1)


class RawJob(BaseModel):
    source_platform: str
    job_title: str
    company_name: str
    location: str
    description: str
    apply_url: str
    posted_date: str | int | None = None
    employment_type: str | None = None
    source_id: str | None = None

