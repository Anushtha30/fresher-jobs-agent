from __future__ import annotations

import json
import logging
import os
import re
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

from openai import OpenAI
from pydantic import BaseModel, Field, ValidationError

from .models import JobRecord, RawJob
from .sources import JobSource, PoliteHttpClient

LOGGER = logging.getLogger(__name__)
TECH_TERMS = re.compile(
    r"\b(software|developer|engineer|qa|test|automation|data|database|cloud|support|"
    r"devops|systems|IT|programmer|analyst|technical)\b",
    re.I,
)
INDIA_TERMS = re.compile(
    r"\b(india|bengaluru|bangalore|hyderabad|pune|mumbai|chennai|delhi|gurugram|noida|kolkata)\b",
    re.I,
)
REMOTE_TERM = re.compile(r"\bremote\b", re.I)
DEGREE_BSC_BCA = re.compile(r"\b(b\.?\s?sc|bachelor(?:'s)? of science|bca|bachelor of computer applications)\b", re.I)
DEGREE_ANY = re.compile(r"\b(any graduate|any degree|all graduates|graduates? in any discipline)\b", re.I)
DEGREE_RESTRICT = re.compile(
    r"\b(?:b\.?e\.?|b\.?tech|m\.?tech|engineering degree)\b.{0,35}\b(?:only|required|mandatory)\b|"
    r"\b(?:only|must have|required|mandatory)\b.{0,50}\b(?:b\.?e\.?|b\.?tech|m\.?tech|engineering degree)\b",
    re.I,
)
ENTRY_LEVEL = re.compile(r"\b(freshers?|entry.level|graduate trainee|junior|0\s*[-–]\s*1\s*years?)\b", re.I)
EXPERIENCE_OVER_ONE = re.compile(
    r"\b(?:[2-9]|\d{2,})\s*\+?\s*(?:years?|yrs?)\b|"
    r"\b(?:minimum|min\.?)\s*(?:of\s*)?(?:[2-9]|\d{2,})\s*(?:years?|yrs?)\b|"
    r"\b1\s*\+\s*(?:years?|yrs?)\b",
    re.I,
)
TRAP_TERMS = re.compile(
    r"\b(pay after placement|pay-after-placement|security deposit|placement fee|"
    r"training fee|course fee|unpaid internship|fee required)\b",
    re.I,
)
CLOSED_TERMS = re.compile(
    r"(job has expired|position has been filled|no longer accepting|"
    r"this job is closed|job is no longer available|application deadline has passed)",
    re.I,
)


class LLMJobFit(BaseModel):
    degree_eligibility: str
    experience_required: str
    relevance_score: int = Field(ge=0, le=100)
    reasoning: str = Field(min_length=1)


def _plain_text(value: str) -> str:
    value = re.sub(r"<(script|style)\b[^>]*>.*?</\1>", " ", value, flags=re.I | re.S)
    value = re.sub(r"<[^>]+>", " ", value)
    return re.sub(r"\s+", " ", value).strip()


def _date(value: str | int | None) -> date | None:
    if value is None or value == "":
        return None
    if isinstance(value, int):
        return datetime.fromtimestamp(value, tz=timezone.utc).date()
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00")).date()
    except ValueError:
        try:
            return date.fromisoformat(value[:10])
        except ValueError:
            return None


def _employment_type(raw: RawJob) -> str:
    content = f"{raw.employment_type or ''} {raw.description[:3000]}".lower()
    if "intern" in content:
        return "Internship"
    if "contract" in content or "temporary" in content:
        return "Contract"
    return "Full-time"


def _eligibility(text: str) -> str:
    if DEGREE_RESTRICT.search(text):
        return "Unclear"
    if DEGREE_BSC_BCA.search(text):
        return "B.Sc. / BCA"
    if DEGREE_ANY.search(text):
        return "Any Graduate"
    return "Unclear"


def _candidate(raw: RawJob) -> dict[str, Any] | None:
    description = _plain_text(raw.description)
    text = f"{raw.job_title} {description}"
    if not raw.job_title.strip() or not raw.company_name.strip() or not raw.apply_url.strip():
        return None
    if not TECH_TERMS.search(raw.job_title):
        return None
    india_present = INDIA_TERMS.search(f"{raw.location} {description[:5000]}")
    remote_in_india = REMOTE_TERM.search(raw.location) and INDIA_TERMS.search(description[:5000])
    if not india_present and not remote_in_india:
        return None
    if EXPERIENCE_OVER_ONE.search(text) or TRAP_TERMS.search(text):
        return None
    if not ENTRY_LEVEL.search(text):
        return None
    degree = _eligibility(text)
    if degree == "Unclear":
        return None
    return {
        "job_title": raw.job_title.strip(),
        "company_name": raw.company_name.strip(),
        "location": raw.location.strip() or "India (location unspecified)",
        "experience_required": (
            "Fresher" if re.search(r"\b(fresher|entry.level|graduate trainee)\b", text, re.I) else "0–1 years"
        ),
        "degree_eligibility": degree,
        "employment_type": _employment_type(raw),
        "posted_date": _date(raw.posted_date),
        "apply_url": raw.apply_url,
        "source_platform": raw.source_platform,
        "description": description,
    }


def _score(candidate: dict[str, Any]) -> tuple[int, str]:
    score = 50
    if candidate["degree_eligibility"] == "B.Sc. / BCA":
        score += 25
    else:
        score += 15
    text = candidate["description"].lower()
    if ENTRY_LEVEL.search(text):
        score += 15
    if candidate["employment_type"] == "Full-time":
        score += 5
    score = min(score, 100)
    reason = (
        f"The listing explicitly accepts {candidate['degree_eligibility']} candidates for a "
        f"{candidate['experience_required']} technical role in {candidate['location']}, earning "
        f"{score}/100 for degree and experience alignment."
    )
    return score, reason


def _llm_enrich(candidate: dict[str, Any]) -> dict[str, Any]:
    key = os.getenv("OPENAI_API_KEY")
    if not key:
        return candidate
    client = OpenAI(api_key=key)
    schema = {
        "name": "job_fit",
        "strict": True,
        "schema": {
            "type": "object",
            "properties": {
                "degree_eligibility": {"type": "string", "enum": ["B.Sc. / BCA", "Any Graduate", "Unclear"]},
                "experience_required": {"type": "string"},
                "relevance_score": {"type": "integer"},
                "reasoning": {"type": "string"},
            },
            "required": ["degree_eligibility", "experience_required", "relevance_score", "reasoning"],
            "additionalProperties": False,
        },
    }
    response = client.chat.completions.create(
        model=os.getenv("OPENAI_MODEL", "gpt-4o-mini"),
        temperature=0,
        response_format={"type": "json_schema", "json_schema": schema},
        messages=[
            {
                "role": "system",
                "content": "Extract only facts explicitly stated. Do not infer degree eligibility or experience. "
                           "Use Unclear when the description is not explicit. Score fit from 0 to 100.",
            },
            {
                "role": "user",
                "content": json.dumps({k: candidate[k] for k in ("job_title", "location", "description")}),
            },
        ],
    )
    result = LLMJobFit.model_validate_json(response.choices[0].message.content or "{}").model_dump()
    if (
        result["degree_eligibility"] != candidate["degree_eligibility"]
        or result["experience_required"] != candidate["experience_required"]
    ):
        raise ValueError("LLM extraction contradicted deterministic eligibility gates")
    candidate.update(result)
    return candidate


def verify_url(url: str, client: PoliteHttpClient) -> bool:
    try:
        response = client.get(url)
    except (Exception,) as exc:
        LOGGER.info("Apply URL verification failed for %s: %s", url, exc)
        return False
    if response.status_code != 200:
        return False
    if CLOSED_TERMS.search(_plain_text(response.text[:100_000])):
        return False
    return True


def _dedupe_key(record: JobRecord) -> tuple[str, str, str]:
    clean = lambda item: re.sub(r"[^a-z0-9]+", "", item.lower())
    return clean(record.company_name), clean(record.job_title), clean(record.location)


def run_pipeline(sources: list[JobSource], client: PoliteHttpClient) -> list[JobRecord]:
    raw_jobs: list[RawJob] = []
    successful_sources = 0
    for source in sources:
        try:
            fetched = source.fetch(client)
            successful_sources += 1
            LOGGER.info("%s: fetched %d listings", source.name, len(fetched))
            raw_jobs.extend(fetched)
        except Exception:
            LOGGER.exception("%s source failed; continuing with other sources", source.name)
    if sources and successful_sources == 0:
        raise RuntimeError("All configured job sources failed; no output was generated")

    accepted: dict[tuple[str, str, str], JobRecord] = {}
    for raw in raw_jobs:
        try:
            candidate = _candidate(raw)
            if candidate is None or not verify_url(candidate["apply_url"], client):
                continue
            score, reasoning = _score(candidate)
            candidate["relevance_score"] = score
            candidate["reasoning"] = reasoning
            candidate = _llm_enrich(candidate)
            record = JobRecord.model_validate(
                {key: value for key, value in candidate.items() if key != "description"}
            )
            key = _dedupe_key(record)
            existing = accepted.get(key)
            if existing is None:
                accepted[key] = record
            else:
                platforms = sorted(set(existing.source_platform.split(", ")) | set(record.source_platform.split(", ")))
                accepted[key] = existing.model_copy(update={"source_platform": ", ".join(platforms)})
        except (ValidationError, ValueError, TypeError) as exc:
            LOGGER.warning("Skipping malformed or inconsistent listing (%s): %s", raw.source_id, exc)
        except Exception:
            LOGGER.exception("Listing processing failed (%s)", raw.source_id)
    return list(accepted.values())


def export_records(records: list[JobRecord], destination: Path) -> None:
    destination.parent.mkdir(parents=True, exist_ok=True)
    payload = [record.model_dump(mode="json") for record in records]
    temporary = destination.with_suffix(destination.suffix + ".tmp")
    temporary.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    temporary.replace(destination)
