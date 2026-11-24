from pathlib import Path

from app.services.batch_verify import build_verification_payload_from_files


def test_build_payload_without_xml_runs_final_verify(tmp_path: Path):
    old_pdf = tmp_path / "old-platform.pdf"
    new_pdf = tmp_path / "new-platform.pdf"
    old_pdf.write_bytes(b"%PDF")
    new_pdf.write_bytes(b"%PDF")

    payload = build_verification_payload_from_files(
        policy_no="PN9",
        xml_path=None,
        old_pdf_path=old_pdf,
        new_pdf_path=new_pdf,
        batch_item_id="item-x",
        render_pdf_pages=lambda _path: [b"png-bytes"],
        focus_fields=["ContNo"],
    )
    assert payload["policyNo"] == "PN9"
    assert payload["mode"] == "THREE_WAY_REAL"
    assert payload["source"] == "BATCH_S3"
    assert payload["xmlFileName"] == ""
    assert payload["verdict"] in {"PASS", "FAIL", "PENDING_RETEST"}
    assert "终验" in payload["notes"]
