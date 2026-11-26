from app.core.config import Settings
from app.services.s3_client import (
    BotoS3Storage,
    FakeS3Storage,
    collect_day_artifacts,
    normalize_s3_endpoint_url,
    s3_config_gaps,
)


def test_fake_s3_hourly_scan_lists_new_pdf_only():
    fake = FakeS3Storage(prefix="print-verify/")
    fake.put("ppf/old/2026/11/18/08/PN1.pdf", b"%PDF")
    fake.put("ppf/xml/2026/11/18/09/PN1.xml", b"<xml/>")
    fake.put("ppf/new/2026/11/18/09/PN1.pdf", b"%PDF")
    fake.put("ppf/new/2026/11/18/10/PN2.pdf", b"%PDF")
    settings = Settings(
        s3_new_pdf_root="ppf/new/",
        s3_old_pdf_root="ppf/old/",
    )
    arts = collect_day_artifacts(fake, settings, "2026/11/18")
    assert [art.policy_no for art in arts] == ["PN1", "PN2"]
    assert {art.channel for art in arts} == {"new-pdf"}
    fake.move_object(
        "ppf/new/2026/11/18/09/PN1.pdf",
        "print-verify/work/job1/PN1/new-platform.pdf",
    )
    assert fake.exists("print-verify/work/job1/PN1/new-platform.pdf")


def test_collect_day_artifacts_supports_flat_pdf_root():
    fake = FakeS3Storage(prefix="print-verify/")
    fake.put("pdf/2026155082668088.pdf", b"%PDF")
    fake.put("pdf/other/2026155082668099.pdf", b"%PDF")
    fake.put("pdf/done/ignore.pdf", b"%PDF")
    settings = Settings(s3_new_pdf_root="pdf/")
    arts = collect_day_artifacts(fake, settings, "2026/11/18")
    assert sorted(art.policy_no for art in arts) == ["2026155082668088", "2026155082668099"]
    assert all(art.channel == "new-pdf" for art in arts)


def test_normalize_s3_endpoint_adds_https_for_bare_host():
    assert normalize_s3_endpoint_url("s3.example.com") == "https://s3.example.com"
    assert normalize_s3_endpoint_url("https://s3.example.com/") == "https://s3.example.com"
    assert normalize_s3_endpoint_url("http://127.0.0.1:9000") == "http://127.0.0.1:9000"
    assert normalize_s3_endpoint_url("") == ""


def test_s3_config_gaps_and_configured_require_endpoint_and_bucket():
    incomplete = Settings(
        s3_endpoint_url="s3.example.com",
        s3_access_key_id="ak",
        s3_secret_access_key="sk",
        s3_bucket="",
    )
    assert "S3_BUCKET" in s3_config_gaps(incomplete)
    assert BotoS3Storage(incomplete).configured() is False

    complete = Settings(
        s3_endpoint_url="s3.example.com",
        s3_access_key_id="ak",
        s3_secret_access_key="sk",
        s3_bucket="demo-bucket",
    )
    assert s3_config_gaps(complete) == []
    assert BotoS3Storage(complete).configured() is True
