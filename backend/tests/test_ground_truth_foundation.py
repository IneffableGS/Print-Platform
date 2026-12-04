"""Verification suite for Phase 0-B Ground Truth Foundation (gt-v1.0.0)."""

from __future__ import annotations

import ast
import hashlib
import json
import re
from pathlib import Path
from typing import Any

import numpy as np
import pymupdf
import pytest
from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import padding
from cryptography.hazmat.primitives.serialization import pkcs7

from tests.ground_truth.schema import (
    DATASET_VERSION,
    SCHEMA_VERSION,
    SPLITS,
    validate_manifest_and_corpus,
)

REPO_ROOT = Path(__file__).resolve().parents[2]
GT_ROOT = REPO_ROOT / "backend" / "tests" / "ground_truth"


def _iter_der_children(buf: bytes) -> list[tuple[int, int, int, bytes]]:
    """Parse DER SEQUENCE/SET/EXPLICIT tag contents into (tag, start, end, full_tlv_bytes)."""
    idx = 0
    out: list[tuple[int, int, int, bytes]] = []
    while idx < len(buf):
        start = idx
        tag = buf[idx]
        idx += 1
        first_len = buf[idx]
        idx += 1
        if first_len < 0x80:
            length = first_len
        else:
            num_octets = first_len & 0x7F
            length = int.from_bytes(buf[idx : idx + num_octets], "big")
            idx += num_octets
        end = idx + length
        out.append((tag, start, end, buf[start:end]))
        idx = end
    return out


def _der_inner(tlv: bytes) -> bytes:
    """Return value octets of a single DER TLV."""
    first_len = tlv[1]
    if first_len < 0x80:
        hdr_len = 2
    else:
        hdr_len = 2 + (first_len & 0x7F)
    return tlv[hdr_len:]


def _verify_detached_pdf_pkcs7(pdf_bytes: bytes) -> bool:
    """Verify RSA PKCS#7 detached signature digest + RSA signature against PDF ByteRange."""
    m_br = re.search(rb"/ByteRange\s*\[\s*(\d+)\s+(\d+)\s+(\d+)\s+(\d+)\s*\]", pdf_bytes)
    if not m_br:
        return False
    b0, l0, b1, l1 = (int(x) for x in m_br.groups())
    if b0 != 0 or b1 <= b0 + l0 or pdf_bytes[b0 + l0 : b0 + l0 + 1] != b"<":
        return False
    ct_hex = pdf_bytes[b0 + l0 + 1 : b1 - 1].rstrip(b"0")
    if len(ct_hex) % 2 == 1:
        ct_hex += b"0"
    der = bytes.fromhex(ct_hex.decode("ascii"))
    signed_payload = pdf_bytes[b0 : b0 + l0] + pdf_bytes[b1 : b1 + l1]
    expected_digest = hashlib.sha256(signed_payload).digest()

    certs = pkcs7.load_der_pkcs7_certificates(der)
    if len(certs) != 1:
        return False
    cert = certs[0]

    # Walk ContentInfo -> [0] SignedData -> SignerInfos -> SignerInfo
    ci_children = _iter_der_children(_der_inner(der))
    sd_tlv = _der_inner(ci_children[1][3])
    sd_children = _iter_der_children(_der_inner(sd_tlv))
    signer_infos_tlv = sd_children[-1][3]
    signer_info_tlv = _iter_der_children(_der_inner(signer_infos_tlv))[0][3]
    si_children = _iter_der_children(_der_inner(signer_info_tlv))

    signed_attrs_tlv = next((c[3] for c in si_children if c[0] == 0xA0), None)
    sig_octet_tlv = next((c[3] for c in reversed(si_children) if c[0] == 0x04), None)
    if signed_attrs_tlv is None or sig_octet_tlv is None:
        return False

    if expected_digest not in signed_attrs_tlv:
        return False

    attrs_for_verify = b"\x31" + signed_attrs_tlv[1:]
    signature_bytes = _der_inner(sig_octet_tlv)
    try:
        cert.public_key().verify(signature_bytes, attrs_for_verify, padding.PKCS1v15(), hashes.SHA256())
    except InvalidSignature:
        return False
    return True


def _render_pages_pixels(pdf_path: Path, dpi: int = 120) -> list[np.ndarray]:
    images: list[np.ndarray] = []
    with pymupdf.open(pdf_path) as doc:
        for page in doc:
            pix = page.get_pixmap(dpi=dpi, alpha=False)
            arr = np.frombuffer(pix.samples, dtype=np.uint8).reshape(pix.height, pix.width, pix.n)
            images.append(arr.copy())
    return images


def test_manifest_schema_splits_and_sha256_integrity() -> None:
    manifest = validate_manifest_and_corpus(REPO_ROOT)
    assert manifest["manifest_version"] == SCHEMA_VERSION
    assert manifest["dataset_version"] == DATASET_VERSION
    assert manifest["total_pairs"] == 43

    summary = manifest["splits_summary"]
    assert summary["dev"]["count"] == 16
    assert summary["val"]["count"] == 13
    assert summary["blind_test"]["count"] == 14

    tier_counts: dict[str, int] = {}
    split_templates: dict[str, set[str]] = {s: set() for s in SPLITS}
    split_lineages: dict[str, set[str]] = {s: set() for s in SPLITS}

    for entry in manifest["pairs"]:
        tier = entry["dataset_tier"]
        split = entry["split"]
        tier_counts[tier] = tier_counts.get(tier, 0) + 1
        split_templates[split].add(entry["template_family_id"])
        split_lineages[split].add(entry["source_lineage_id"])

        ann = json.loads((REPO_ROOT / entry["annotation_path"]).read_text(encoding="utf-8"))
        for side in ("old_pdf", "new_pdf"):
            meta = ann[side]
            pdf_path = REPO_ROOT / meta["path"]
            if not meta["external_gitignored"] or pdf_path.is_file():
                assert pdf_path.is_file(), f"Missing PDF for {entry['document_pair_id']} ({side}): {pdf_path}"
                with pymupdf.open(pdf_path) as doc:
                    assert doc.page_count == meta["page_count"], (
                        f"Page count mismatch for {entry['document_pair_id']} ({side})"
                    )

    assert tier_counts == {"controlled": 24, "adversarial": 13, "real_world": 6}
    assert len(split_templates["dev"]) == 6
    assert len(split_templates["val"]) == 4
    assert len(split_templates["blind_test"]) == 4
    assert split_templates["dev"].isdisjoint(split_templates["val"])
    assert split_templates["dev"].isdisjoint(split_templates["blind_test"])
    assert split_templates["val"].isdisjoint(split_templates["blind_test"])
    assert split_lineages["dev"].isdisjoint(split_lineages["val"])
    assert split_lineages["dev"].isdisjoint(split_lineages["blind_test"])
    assert split_lineages["val"].isdisjoint(split_lineages["blind_test"])


def test_required_scenario_coverage_and_no_real_contract_copies() -> None:
    manifest = validate_manifest_and_corpus(REPO_ROOT)

    controlled_tags: set[str] = set()
    adversarial_tags: set[str] = set()
    for p in manifest["pairs"]:
        if p["dataset_tier"] == "controlled":
            controlled_tags.update(p["scenario_tags"])
        elif p["dataset_tier"] == "adversarial":
            adversarial_tags.update(p["scenario_tags"])

    expected_controlled_tags = {
        "zero_diff_recompression",
        "zero_diff_self",
        "modify_amount",
        "modify_date",
        "replace_text",
        "delete_char",
        "modify_table_cell",
        "change_row_col_order",
        "move_text_block",
        "replace_image",
        "modify_seal",
        "insert_delete_page",
        "split_merge_page",
        "change_page_size_rotation",
        "modify_form_field",
        "modify_link_attachment",
        "modify_layer_signature",
    }
    expected_adversarial_tags = {
        "adv_same_text_table_rel_changed",
        "adv_hidden_text_layer",
        "adv_page_insert_cascade_mismatch",
        "adv_bbox_mask_adjacent_diff",
        "adv_global_page_shift",
        "adv_tounicode_corruption",
        "adv_registration_erases_diff",
        "adv_visual_same_form_changed",
        "adv_tiny_digit_in_image",
        "adv_similar_template_pages",
        "adv_fusion_suppresses_diff",
        "adv_object_renumber_no_diff",
        "adv_visual_same_sig_invalidated",
    }

    assert expected_controlled_tags <= controlled_tags
    assert expected_adversarial_tags <= adversarial_tags

    # Ensure real contracts were never copied into tests/ground_truth/
    gt_real_pdfs = list((GT_ROOT / "pdfs").rglob("*real*")) + list((GT_ROOT / "pdfs").glob("real_world/**/*"))
    assert gt_real_pdfs == []
    assert not (GT_ROOT / "pdfs" / "real_world").exists()


def test_real_world_local_contracts_and_explicit_uncertainty() -> None:
    manifest = validate_manifest_and_corpus(REPO_ROOT)
    real_pairs = [p for p in manifest["pairs"] if p["dataset_tier"] == "real_world"]
    assert len(real_pairs) == 6

    for p in real_pairs:
        assert p["external_gitignored"] is True

    val_pair = json.loads(
        (GT_ROOT / "annotations" / "real_world" / "REAL-VAL-PAIR-2026509234238988.json").read_text(encoding="utf-8")
    )
    blind_pair = json.loads(
        (GT_ROOT / "annotations" / "real_world" / "REAL-BLIND-PAIR-8808128326495588.json").read_text(encoding="utf-8")
    )
    for rec in (val_pair, blind_pair):
        qc = rec["quality_control"]
        assert qc["annotation_mode"] == "structural_verified_plus_pending_dual_human_review"
        assert qc["dual_human_review_status"] == "pending_dual_human_review"
        assert len(qc["known_uncertainties"]) >= 1
    assert blind_pair["expected_verdict"] == "UNCERTAIN"

    missing_local = [
        rel
        for p in real_pairs
        for rel in (p["old_pdf_path"], p["new_pdf_path"])
        if not (REPO_ROOT / rel).is_file()
    ]
    if missing_local:
        pytest.skip(f"Local gitignored real contract(s) not present on disk: {', '.join(missing_local[:3])}")


def test_adv_val_004_pixel_identical_but_acroform_value_differs() -> None:
    old_pdf = GT_ROOT / "pdfs" / "adversarial" / "ADV-VAL-004" / "old.pdf"
    new_pdf = GT_ROOT / "pdfs" / "adversarial" / "ADV-VAL-004" / "new.pdf"
    old_imgs = _render_pages_pixels(old_pdf)
    new_imgs = _render_pages_pixels(new_pdf)
    assert len(old_imgs) == len(new_imgs) >= 1
    for o_arr, n_arr in zip(old_imgs, new_imgs):
        assert np.array_equal(o_arr, n_arr), "ADV-VAL-004 must stay visually pixel-identical"

    def _collect_field_values(path: Path) -> dict[str, Any]:
        vals: dict[str, Any] = {}
        with pymupdf.open(path) as doc:
            for xref in range(1, doc.xref_length()):
                obj = doc.xref_object(xref)
                if "/FT" in obj and "/T" in obj:
                    t_key = doc.xref_get_key(xref, "T")
                    v_key = doc.xref_get_key(xref, "V")
                    vals[t_key[1]] = v_key[1]
        return vals

    old_vals = _collect_field_values(old_pdf)
    new_vals = _collect_field_values(new_pdf)
    assert old_vals != new_vals
    assert any(old_vals.get(k) != new_vals.get(k) for k in old_vals)


def test_adv_blind_005_pixel_identical_and_rsa_signature_tamper() -> None:
    old_pdf = GT_ROOT / "pdfs" / "adversarial" / "ADV-BLIND-005" / "old.pdf"
    new_pdf = GT_ROOT / "pdfs" / "adversarial" / "ADV-BLIND-005" / "new.pdf"
    old_imgs = _render_pages_pixels(old_pdf)
    new_imgs = _render_pages_pixels(new_pdf)
    assert len(old_imgs) == len(new_imgs) >= 1
    for o_arr, n_arr in zip(old_imgs, new_imgs):
        assert np.array_equal(o_arr, n_arr), "ADV-BLIND-005 must stay visually pixel-identical"

    assert _verify_detached_pdf_pkcs7(old_pdf.read_bytes()) is True
    assert _verify_detached_pdf_pkcs7(new_pdf.read_bytes()) is False


def test_no_engine_imports_in_ground_truth_tooling() -> None:
    for py_file in (GT_ROOT / "schema.py", GT_ROOT / "build_datasets.py"):
        tree = ast.parse(py_file.read_text(encoding="utf-8"), filename=str(py_file))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    assert "pdf_compare" not in alias.name
            elif isinstance(node, ast.ImportFrom):
                mod = node.module or ""
                assert "pdf_compare" not in mod
