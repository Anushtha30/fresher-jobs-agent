from job_pipeline.models import JobRecord, RawJob
from job_pipeline.pipeline import _candidate, _date, _dedupe_key


def test_accepts_explicit_bsc_bca_fresher_role():
    raw = RawJob(
        source_platform="test",
        job_title="Software Support Engineer",
        company_name="Example",
        location="Bengaluru, India",
        description="BCA or B.Sc. eligible. Freshers welcome. Full-time role.",
        apply_url="https://example.com/jobs/1",
    )
    result = _candidate(raw)
    assert result is not None
    assert result["degree_eligibility"] == "B.Sc. / BCA"


def test_rejects_btech_only_and_pay_after_placement():
    base = dict(
        source_platform="test",
        job_title="Software Developer",
        company_name="Example",
        location="Pune, India",
        apply_url="https://example.com/jobs/1",
    )
    btech_only = RawJob(**base, description="B.Tech only; freshers welcome")
    mixed_btech_only = RawJob(
        **base,
        description="BCA or B.Sc. eligible, but B.Tech only candidates are considered. Freshers welcome.",
    )
    training_trap = RawJob(**base, description="BCA eligible; pay after placement program")
    assert _candidate(btech_only) is None
    assert _candidate(mixed_btech_only) is None
    assert _candidate(training_trap) is None


def test_rejects_missing_entry_level_and_over_one_year_experience():
    base = dict(
        source_platform="test",
        job_title="Software Developer",
        company_name="Example",
        location="Pune, India",
        apply_url="https://example.com/jobs/1",
    )
    unstated = RawJob(**base, description="BCA or B.Sc. accepted. Full-time role.")
    experienced = RawJob(**base, description="BCA eligible, minimum 2 years experience.")
    assert _candidate(unstated) is None
    assert _candidate(experienced) is None


def test_remote_role_requires_india_specificity():
    base = dict(
        source_platform="test",
        job_title="Junior Software Engineer",
        company_name="Example",
        apply_url="https://example.com/jobs/1",
    )
    global_remote = RawJob(
        **base,
        location="Remote",
        description="BCA eligible; freshers welcome. Work remotely from anywhere.",
    )
    india_remote = RawJob(
        **base,
        location="Remote",
        description="BCA eligible; freshers welcome. Remote within India.",
    )
    assert _candidate(global_remote) is None
    assert _candidate(india_remote) is not None


def test_dedupe_key_normalizes_case_and_punctuation():
    record = JobRecord(
        job_title="Associate QA Engineer",
        company_name="Example, Inc.",
        location="Pune, India",
        experience_required="Fresher",
        degree_eligibility="Any Graduate",
        employment_type="Full-time",
        posted_date=None,
        apply_url="https://example.com/jobs/1",
        source_platform="Lever",
        relevance_score=70,
        reasoning="The listing explicitly accepts any graduate for an entry-level role.",
    )
    assert _dedupe_key(record) == ("exampleinc", "associateqaengineer", "puneindia")


def test_unix_posted_timestamp_normalizes_to_iso_calendar_date():
    assert _date(0).isoformat() == "1970-01-01"
