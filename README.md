<<<<<<< HEAD
# B.Sc./BCA Fresher Job Discovery Pipeline

A bounded, defensive job-discovery prototype that pulls public listings from Greenhouse boards, Lever postings, and the Arbeitnow public API. It normalizes listings, rejects obvious mismatches and training traps, verifies application pages, deduplicates, validates the output contract, and exports JSON.

## Run

```powershell
py -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements-dev.txt
Copy-Item .env.example .env
$env:PYTHONPATH = "src"
python -m job_pipeline
```

Configure Greenhouse board tokens and Lever company slugs in `sources.json`. Public listings from a selected company board are not necessarily in India or fresher-friendly; the pipeline retains only explicit B.Sc./BCA or any-graduate eligibility and India/remote signals. Provider failures are isolated and logged. The default configuration is a starting point, not a guarantee of 20–30 matching live positions; a zero-result output is preferable to fabricated or unverified records.

Output defaults to `data/verified_jobs.json`. Set `OUTPUT_PATH` to write elsewhere. Set `OPENAI_API_KEY` to enable optional strict-JSON-schema extraction of degree, experience, fit score, and reasoning. Without a key, deterministic parsing/scoring is used. The optional model cannot override the deterministic hard-reject checks.

## Data contract and processing

1. Fetch only the configured board endpoints (and at most five Arbeitnow pages) with a descriptive User-Agent, robots.txt checks, bounded timeouts, a shared request delay, and exponential retries for 429/5xx/network errors.
2. Normalize each provider into a raw listing shape; strip HTML before screening.
3. Reject non-technical titles, listings without India/remote signals, explicit degree restrictions to engineering-only credentials, stated experience above one year, and pay-after-placement/unpaid/fee traps. Degree eligibility must be explicit (`B.Sc. / BCA` or `Any Graduate`); unstated requirements are discarded.
4. Verify each direct application URL with a live HTTP response and closed-position text checks, then deduplicate normalized company/title/location keys.
5. Validate every emitted item with Pydantic and atomically export. No network or model failure creates a success-shaped record.

The JSON record fields are `job_title`, `company_name`, `location`, `experience_required`, `degree_eligibility`, `employment_type`, `posted_date`, `apply_url`, `source_platform`, `relevance_score`, and `reasoning`.

## Architecture and scaling note

The control loop is an explicit sequence of source adapters → normalization → deterministic gates → optional structured model extraction → link verification → dedupe → schema validation → export. This keeps high-cost model use behind inexpensive exclusion rules and allows a provider to fail without taking down the run. The parser is conservative by design; ambiguous degree eligibility is excluded rather than guessed. Structured model output is still validated locally, and model output that conflicts with the degree gate is dropped.

The selected endpoints are narrowly scoped public ATS board APIs and one public job-board API, avoiding login-gated sources, broad crawling, and browser automation. Configure known company board slugs rather than discovering the web. robots.txt is checked per origin; throttling and bounded retry behavior apply across requests.

At 1,000 daily listings, use a persistent queue and cache keyed by provider/source ID and description hash; only parse changed, pre-screened records. With a 1,500-token description limit and roughly 250 tokens of structured output, 1,000 model calls/day would be about 1.75M tokens/day; deterministic early rejection, batching where provider/model support permits, and parsing only changed listings lower this substantially. At 1 request/second, link verification alone is up to ~17 minutes serially; production deployment should use a small bounded concurrency pool with per-host limits and retry queues. Persist run/source metrics, decisions, and verification timestamps for auditability. No live sample dataset is committed because source availability and eligibility change; run the pipeline to obtain a timestamp-current verified feed.



## Test

```powershell
$env:PYTHONPATH = "src"
python -m pytest
```

=======
# fresher-jobs-agent
>>>>>>> 7d89f569f6183b5352301380ce148f1dc7284920
# Fresher Jobs Agent

One-line description: an agent pipeline that finds, filters, deduplicates and
verifies entry-level IT jobs in India for B.Sc./BCA freshers.

## Pipeline flow
discover -> clean -> prefilter -> parse (LLM) -> validate -> score -> dedupe -> verify -> export

## Setup
1. Clone the repo
2. Create and activate a virtual environment
3. `pip install -r requirements.txt`
4. Copy `.env.example` to `.env` and add your API key

## Run
$env:PYTHONPATH = "src"
python -m job_pipeline

Output is written to `data/verified_jobs.json`.

## Sources
Which sources you used and why (public APIs, polite crawling, no login bypass).

## Architecture and design decisions
Why the LLM only extracts facts and code makes the decisions.

## Resilience and hallucination mitigation
Timeouts, retries with backoff, robots.txt, null over guessing, validation.

## Results
Funnel numbers from your real run (discovered -> filtered -> verified).

## Scalability and cost
Token estimate, latency, and what changes at 1,000+ listings per day.

## Limitations and next steps
Honest list of what you'd improve.
