from app.services.s3_layout import (
    LocalOldPdf,
    assemble_policy_bundles,
    build_stage_prefix,
    extract_policy_no_from_filename,
    pair_new_pdfs_with_local_old,
    parse_flexible_pdf_key,
    parse_hourly_artifact,
    scan_local_old_pdfs,
    validate_policy_match,
)


def test_parse_hourly_new_pdf():
    art = parse_hourly_artifact(
        "ppf/new/2026/11/18/09/2026155082668088.pdf",
        channel="new-pdf",
        root="ppf/new/",
    )
    assert art is not None
    assert art.channel == "new-pdf"
    assert art.policy_no == "2026155082668088"
    assert art.hh == "09"
    assert art.date_parts == ("2026", "11", "18")


def test_parse_flexible_flat_new_pdf_under_pdf_root():
    art = parse_flexible_pdf_key(
        "pdf/2026155082668088.pdf",
        root="pdf/",
        channel="new-pdf",
    )
    assert art is not None
    assert art.channel == "new-pdf"
    assert art.policy_no == "2026155082668088"
    assert art.key == "pdf/2026155082668088.pdf"
    assert art.hh == "00"


def test_assemble_across_hours_requires_both_pdfs():
    arts = [
        parse_hourly_artifact(
            "ppf/old/2026/11/18/08/PN1.pdf", channel="old-pdf", root="ppf/old/"
        ),
        parse_hourly_artifact(
            "ppf/new/2026/11/18/09/PN1.pdf", channel="new-pdf", root="ppf/new/"
        ),
        parse_hourly_artifact(
            "ppf/new/2026/11/18/10/PN2.pdf", channel="new-pdf", root="ppf/new/"
        ),
    ]
    arts = [a for a in arts if a is not None]
    bundles = assemble_policy_bundles(arts)
    assert len(bundles) == 1
    assert bundles[0].policy_no == "PN1"
    assert bundles[0].hour == "09"


def test_pair_new_pdf_requires_local_old(tmp_path):
    drop = tmp_path / "old-contracts"
    drop.mkdir()
    policy = "2026155082668088"
    older = drop / f"{policy}.pdf"
    newer = drop / f"backup-{policy}.pdf"
    older.write_bytes(b"old")
    newer.write_bytes(b"new")
    # 同号两份时保留较新的文件
    import os

    os.utime(older, (1_700_000_000, 1_700_000_000))
    os.utime(newer, (1_700_000_100, 1_700_000_100))
    local = scan_local_old_pdfs(drop)
    assert len(local) == 1
    assert local[0].filename == f"backup-{policy}.pdf"

    new_art = parse_hourly_artifact(
        f"ppf/new/2026/11/18/09/{policy}.pdf", channel="new-pdf", root="ppf/new/"
    )
    orphan = parse_hourly_artifact(
        "ppf/new/2026/11/18/10/PN2.pdf", channel="new-pdf", root="ppf/new/"
    )
    assert new_art is not None and orphan is not None
    bundles = pair_new_pdfs_with_local_old([new_art, orphan], local)
    assert len(bundles) == 1
    assert bundles[0].policy_no == policy
    assert bundles[0].xml_key is None
    assert bundles[0].old_pdf_key == local[0].path
    assert bundles[0].new_pdf_key.endswith(f"{policy}.pdf")
    assert pair_new_pdfs_with_local_old([orphan], []) == []
    assert isinstance(local[0], LocalOldPdf)


def test_extract_policy_and_validate():
    assert extract_policy_no_from_filename("policy-2026155082668088-v2.pdf") == (
        "2026155082668088"
    )
    assert validate_policy_match("A", " A ")
    assert build_stage_prefix("print-verify/", "done", "2026", "11", "18", "PN1").endswith(
        "done/2026/11/18/PN1/"
    )
