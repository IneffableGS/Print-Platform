from app.core.config import Settings
from app.services.s3_client import FakeS3Storage, collect_day_artifacts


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
