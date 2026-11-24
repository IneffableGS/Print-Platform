from app.services.s3_client import FakeS3Storage
from app.services.s3_layout import assemble_policy_bundles


def test_fake_s3_inbound_list_and_move_object():
    fake = FakeS3Storage(prefix="print-verify/")
    fake.put("print-verify/inbound/old-pdf/2026/11/17/PN1.pdf", b"%PDF")
    fake.put("print-verify/inbound/new-pdf/2026/11/17/PN1.pdf", b"%PDF")
    fake.put("print-verify/inbound/xml/2026/11/17/PN1.xml", b"<xml/>")
    arts = fake.list_inbound_artifacts("2026/11/17")
    assert len(arts) == 3
    bundles = assemble_policy_bundles(arts)
    assert len(bundles) == 1
    fake.move_object(
        "print-verify/inbound/old-pdf/2026/11/17/PN1.pdf",
        "print-verify/work/job1/PN1/old-platform.pdf",
    )
    assert fake.exists("print-verify/work/job1/PN1/old-platform.pdf")
    assert not fake.exists("print-verify/inbound/old-pdf/2026/11/17/PN1.pdf")
