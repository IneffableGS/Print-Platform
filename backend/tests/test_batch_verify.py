from pathlib import Path

from app.services.batch_verify import build_verification_payload_from_files


def test_build_payload_without_xml(tmp_path: Path):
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
    )
    assert payload["policyNo"] == "PN9"
    assert payload["mode"] == "THREE_WAY_REAL"
    assert payload["source"] == "BATCH_S3"
    assert payload["xmlFileName"] == ""
    assert payload["verdict"] == "PASS"


def test_build_payload_with_xml(tmp_path: Path):
    xml_path = tmp_path / "underwriting.xml"
    xml_path.write_bytes(b"<DATASET><LCCont><ContNo>PN9</ContNo></LCCont></DATASET>")
    old_pdf = tmp_path / "old-platform.pdf"
    new_pdf = tmp_path / "new-platform.pdf"
    old_pdf.write_bytes(b"%PDF")
    new_pdf.write_bytes(b"%PDF")

    payload = build_verification_payload_from_files(
        policy_no="PN9",
        xml_path=xml_path,
        old_pdf_path=old_pdf,
        new_pdf_path=new_pdf,
        batch_item_id="item-x",
        render_pdf_pages=lambda _path: [b"png-bytes"],
    )
    assert payload["xmlFileName"] == "underwriting.xml"
    assert payload["checksSnapshot"][0]["xmlValue"] == "PN9"
