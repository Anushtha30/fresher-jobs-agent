from __future__ import annotations

import json
import logging
import os
import threading
import time
import urllib.robotparser
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

import httpx

from .models import RawJob

LOGGER = logging.getLogger(__name__)
USER_AGENT = "FresherJobsResearchBot/1.0 (+https://example.org/job-research; polite public-listing client)"


class PoliteHttpClient:
    def __init__(self) -> None:
        self.timeout = float(os.getenv("REQUEST_TIMEOUT_SECONDS", "15"))
        self.delay = float(os.getenv("REQUEST_DELAY_SECONDS", "1.0"))
        self.retries = int(os.getenv("MAX_RETRIES", "3"))
        self._last_request = 0.0
        self._lock = threading.Lock()
        self._robots: dict[str, urllib.robotparser.RobotFileParser] = {}
        self._client = httpx.Client(
            timeout=self.timeout,
            follow_redirects=True,
            headers={"User-Agent": USER_AGENT, "Accept": "application/json,text/html,*/*"},
        )

    def close(self) -> None:
        self._client.close()

    def _pace(self) -> None:
        with self._lock:
            wait = self.delay - (time.monotonic() - self._last_request)
            if wait > 0:
                time.sleep(wait)
            self._last_request = time.monotonic()

    def _robots_allowed(self, url: str) -> bool:
        parsed = urlparse(url)
        origin = f"{parsed.scheme}://{parsed.netloc}"
        if origin not in self._robots:
            parser = urllib.robotparser.RobotFileParser(f"{origin}/robots.txt")
            try:
                self._pace()
                response = self._client.get(f"{origin}/robots.txt")
                if response.status_code == 200:
                    parser.parse(response.text.splitlines())
                elif 400 <= response.status_code < 500 and response.status_code != 429:
                    parser.parse([])
                else:
                    parser.disallow_all = True
            except httpx.HTTPError as exc:
                LOGGER.warning("Could not read robots.txt for %s: %s", origin, exc)
                parser.disallow_all = True
            self._robots[origin] = parser
        return self._robots[origin].can_fetch(USER_AGENT, url)

    def get(self, url: str) -> httpx.Response:
        if not self._robots_allowed(url):
            raise PermissionError(f"robots.txt disallows requested URL: {url}")
        for attempt in range(self.retries + 1):
            self._pace()
            try:
                response = self._client.get(url)
            except httpx.HTTPError:
                if attempt >= self.retries:
                    raise
                time.sleep(min(2**attempt, 8))
                continue
            if response.status_code == 429 or response.status_code >= 500:
                if attempt >= self.retries:
                    response.raise_for_status()
                retry_after = response.headers.get("Retry-After")
                try:
                    delay = min(float(retry_after), 30) if retry_after else min(2**attempt, 8)
                except ValueError:
                    delay = min(2**attempt, 8)
                time.sleep(delay)
                continue
            response.raise_for_status()
            return response
        raise RuntimeError(f"Request retry loop ended unexpectedly: {url}")


class JobSource:
    name = "unknown"

    def fetch(self, client: PoliteHttpClient) -> list[RawJob]:
        raise NotImplementedError


class GreenhouseSource(JobSource):
    name = "Greenhouse"

    def __init__(self, boards: list[str]) -> None:
        self.boards = boards

    def fetch(self, client: PoliteHttpClient) -> list[RawJob]:
        jobs: list[RawJob] = []
        successful_boards = 0
        for board in self.boards:
            try:
                url = f"https://boards-api.greenhouse.io/v1/boards/{board}/jobs?content=true"
                payload = client.get(url).json()
                successful_boards += 1
                for item in payload.get("jobs", []):
                    jobs.append(
                        RawJob(
                            source_platform=self.name,
                            job_title=item.get("title") or "",
                            company_name=board.replace("-", " ").title(),
                            location=(item.get("location") or {}).get("name") or "",
                            description=item.get("content") or "",
                            apply_url=item.get("absolute_url") or "",
                            posted_date=item.get("updated_at"),
                            source_id=str(item.get("id") or ""),
                        )
                    )
            except Exception:
                LOGGER.exception("%s board %s failed; continuing", self.name, board)
        if self.boards and successful_boards == 0:
            raise RuntimeError("All configured Greenhouse boards failed")
        return jobs


class LeverSource(JobSource):
    name = "Lever"

    def __init__(self, companies: list[str]) -> None:
        self.companies = companies

    def fetch(self, client: PoliteHttpClient) -> list[RawJob]:
        jobs: list[RawJob] = []
        successful_companies = 0
        for company in self.companies:
            try:
                payload = client.get(f"https://api.lever.co/v0/postings/{company}?mode=json").json()
                successful_companies += 1
                for item in payload:
                    categories = item.get("categories") or {}
                    jobs.append(
                        RawJob(
                            source_platform=self.name,
                            job_title=item.get("text") or "",
                            company_name=company.replace("-", " ").title(),
                            location=categories.get("location") or "",
                            description=item.get("descriptionPlain") or item.get("description") or "",
                            apply_url=item.get("hostedUrl") or "",
                            posted_date=None,
                            employment_type=categories.get("commitment"),
                            source_id=str(item.get("id") or ""),
                        )
                    )
            except Exception:
                LOGGER.exception("%s company %s failed; continuing", self.name, company)
        if self.companies and successful_companies == 0:
            raise RuntimeError("All configured Lever companies failed")
        return jobs


class ArbeitnowSource(JobSource):
    name = "Arbeitnow"
    endpoint = "https://www.arbeitnow.com/api/job-board-api"

    def fetch(self, client: PoliteHttpClient) -> list[RawJob]:
        jobs: list[RawJob] = []
        url: str | None = self.endpoint
        pages = 0
        successful_pages = 0
        while url and pages < 5:
            try:
                payload = client.get(url).json()
            except Exception:
                LOGGER.exception("%s page %s failed", self.name, pages + 1)
                if successful_pages == 0:
                    raise
                break
            successful_pages += 1
            for item in payload.get("data", []):
                try:
                    jobs.append(
                        RawJob(
                            source_platform=self.name,
                            job_title=item.get("title") or "",
                            company_name=item.get("company_name") or "",
                            location=item.get("location") or "",
                            description=item.get("description") or "",
                            apply_url=item.get("url") or "",
                            posted_date=item.get("created_at"),
                            employment_type=(item.get("job_types") or [None])[0],
                            source_id=str(item.get("slug") or ""),
                        )
                    )
                except Exception:
                    LOGGER.exception("%s listing %r was malformed; skipping", self.name, item.get("slug"))
            url = payload.get("links", {}).get("next")
            pages += 1
        return jobs


def load_sources(path: Path) -> list[JobSource]:
    config: dict[str, Any] = json.loads(path.read_text(encoding="utf-8"))
    sources: list[JobSource] = []
    if config.get("greenhouse"):
        sources.append(GreenhouseSource(config["greenhouse"]))
    if config.get("lever"):
        sources.append(LeverSource(config["lever"]))
    if config.get("arbeitnow"):
        sources.append(ArbeitnowSource())
    return sources
