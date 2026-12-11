from datetime import datetime
from zoneinfo import ZoneInfo

import pytest

from app.services.s3_client import FakeS3Storage, collect_qingcloud_date_pdfs


def test_partial_hour_without_object_timestamp_cannot_be_scanned_exactly():
    storage = FakeS3Storage()
    storage.put("ppf/new/12/10/09/P001.pdf", b"pdf")
    zone = ZoneInfo("Asia/Shanghai")
    with pytest.raises(ValueError, match="LastModified"):
        collect_qingcloud_date_pdfs(
            storage, "ppf/new/", target_yyyy="2026", target_mm="12", target_dd="10",
            window_start=datetime(2026, 12, 10, 9, 30, tzinfo=zone),
            window_end=datetime(2026, 12, 10, 10, 0, tzinfo=zone),
        )


@pytest.mark.parametrize("layout", ["day", "year_month_hour"])
def test_scan_includes_start_and_excludes_end(layout):
    storage = FakeS3Storage()
    zone = ZoneInfo("Asia/Shanghai")
    for policy, minute in (("P001", 29), ("P002", 30), ("P003", 59)):
        directory = "2026/12/09" if layout == "year_month_hour" else "12/10/09"
        storage.put(f"ppf/new/{directory}/{policy}.pdf", b"pdf", last_modified=datetime(2026, 12, 10, 9, minute, tzinfo=zone))
    directory = "2026/12/10" if layout == "year_month_hour" else "12/10/10"
    storage.put(f"ppf/new/{directory}/P004.pdf", b"pdf", last_modified=datetime(2026, 12, 10, 10, 0, tzinfo=zone))
    artifacts, _, _, _ = collect_qingcloud_date_pdfs(
        storage, "ppf/new/", target_yyyy="2026", target_mm="12", target_dd="10",
        window_start=datetime(2026, 12, 10, 9, 30, tzinfo=zone),
        window_end=datetime(2026, 12, 10, 10, 0, tzinfo=zone), date_layout=layout,
    )
    assert {item.policy_no for item in artifacts} == {"P002", "P003"}
