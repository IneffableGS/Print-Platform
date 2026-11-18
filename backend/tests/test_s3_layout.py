from app.services.s3_layout import (
    assemble_policy_bundles,
    build_inbound_key,
    build_stage_prefix,
    parse_inbound_key,
    validate_policy_match,
)


def test_parse_inbound_keys():
    old = parse_inbound_key(
        "print-verify/inbound/old-pdf/2026/11/17/PN1.pdf",
        "print-verify/",
    )
    assert old is not None
    assert old.channel == "old-pdf"
    assert old.policy_no == "PN1"
    assert old.date_parts == ("2026", "11", "17")


def test_assemble_requires_both_pdfs_xml_optional():
    arts = [
        parse_inbound_key("print-verify/inbound/old-pdf/2026/11/17/PN1.pdf"),
        parse_inbound_key("print-verify/inbound/new-pdf/2026/11/17/PN1.pdf"),
        parse_inbound_key("print-verify/inbound/old-pdf/2026/11/17/PN2.pdf"),
    ]
    arts = [a for a in arts if a is not None]
    bundles = assemble_policy_bundles(arts)
    assert len(bundles) == 1
    assert bundles[0].policy_no == "PN1"
    assert bundles[0].xml_key is None

    arts.append(
        parse_inbound_key("print-verify/inbound/xml/2026/11/17/PN1.xml")  # type: ignore[arg-type]
    )
    arts = [a for a in arts if a is not None]
    bundles = assemble_policy_bundles(arts)
    assert bundles[0].xml_key.endswith("PN1.xml")


def test_validate_policy_match_strips_spaces():
    assert validate_policy_match("2026155082668088", " 2026155082668088 ")
    assert not validate_policy_match("A", "B")


def test_build_keys():
    assert build_inbound_key("print-verify/", "xml", "2026", "11", "17", "PN1").endswith(
        "inbound/xml/2026/11/17/PN1.xml"
    )
    assert build_stage_prefix("print-verify/", "done", "2026", "11", "17", "PN1").endswith(
        "done/2026/11/17/PN1/"
    )
