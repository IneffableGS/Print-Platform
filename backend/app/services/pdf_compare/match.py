from __future__ import annotations

from typing import Any

from rapidfuzz import fuzz


CONFIDENT_SCORE = 0.82
# 明确的唯一候选可以低于“几乎原文”阈值。金额、条款被改过的同一页，整页相似度经常掉到 0.6。
CLEAR_MATCH_SCORE = 0.58
CANDIDATE_SCORE = 0.55
RIVAL_GAP = 0.08


def _page_score(left: str, right: str) -> float | None:
    if not left and not right:
        return None
    if not left or not right:
        return 0.0
    max_len = max(len(left), len(right))
    if max_len > 600 and (min(len(left), len(right)) / max_len) < 0.22:
        return 0.0
    ratio = fuzz.ratio(left, right) / 100.0
    token = fuzz.token_sort_ratio(left, right) / 100.0
    return round(0.7 * ratio + 0.3 * token, 4)


def _visual_score(old_page: dict[str, Any], new_page: dict[str, Any]) -> float | None:
    h1 = str(old_page.get("pageVisualHash") or "")
    h2 = str(new_page.get("pageVisualHash") or "")
    if len(h1) != 16 or len(h2) != 16:
        return None
    try:
        dist = (int(h1, 16) ^ int(h2, 16)).bit_count()
    except ValueError:
        return None
    return round(1.0 - (dist / 64.0), 4)


def _rank(score: float, old_index: int, new_index: int) -> float:
    return score - abs(old_index - new_index) * 0.02


def _pair(
    relation: str,
    old_pages: list[int],
    new_pages: list[int],
    score: float | None,
    confident: bool,
    needs_review: bool,
    reason: str,
) -> dict[str, Any]:
    return {
        "relation": relation,
        "oldPages": old_pages,
        "newPages": new_pages,
        "oldPage": old_pages[0] if old_pages else None,
        "newPage": new_pages[0] if new_pages else None,
        "score": score,
        "confident": confident,
        "needsReview": needs_review,
        "reason": reason,
    }


def match_pages(old_pages: list[dict[str, Any]], new_pages: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """页面序列匹配。低分或对手页过于接近时只记候选，不拿去逐块比文字。"""
    old_norms = [page.get("normText") or "" for page in old_pages]
    new_norms = [page.get("normText") or "" for page in new_pages]
    old_numbers = [int(page["pageNumber"]) for page in old_pages]
    new_numbers = [int(page["pageNumber"]) for page in new_pages]
    scores: list[list[float | None]] = [
        [_page_score(old_norms[i], new_norms[j]) for j in range(len(new_pages))]
        for i in range(len(old_pages))
    ]

    def best_new(i: int, blocked_new: set[int]) -> tuple[float, int] | None:
        found: tuple[float, int] | None = None
        for j in range(len(new_pages)):
            if j in blocked_new or scores[i][j] is None:
                continue
            score = scores[i][j] or 0.0
            if score < CANDIDATE_SCORE:
                continue
            rank = _rank(score, i, j)
            if found is None or rank > found[0]:
                found = (rank, j)
        return found

    def best_old(j: int, blocked_old: set[int]) -> tuple[float, int] | None:
        found: tuple[float, int] | None = None
        for i in range(len(old_pages)):
            if i in blocked_old or scores[i][j] is None:
                continue
            score = scores[i][j] or 0.0
            if score < CANDIDATE_SCORE:
                continue
            rank = _rank(score, i, j)
            if found is None or rank > found[0]:
                found = (rank, i)
        return found

    used_old: set[int] = set()
    used_new: set[int] = set()
    pairs: list[dict[str, Any]] = []

    # 双方都没有文字、也没有图片和矢量时，按页序视为空白页一对一。
    for i, old_page in enumerate(old_pages):
        if i >= len(new_pages):
            break
        new_page = new_pages[i]
        if old_norms[i] or new_norms[i]:
            continue
        if any(
            int(page.get("imageCount") or 0) or int(page.get("drawingCount") or 0)
            for page in (old_page, new_page)
        ):
            continue
        used_old.add(i)
        used_new.add(i)
        pairs.append(
            _pair(
                "one_to_one",
                [old_numbers[i]],
                [new_numbers[i]],
                1.0,
                True,
                False,
                "两页都没有原生文字、图片和矢量，按页序配对",
            )
        )

    candidates: list[tuple[float, float, int, int]] = []
    for i in range(len(old_pages)):
        for j in range(len(new_pages)):
            score = scores[i][j]
            if score is None or score < CANDIDATE_SCORE:
                continue
            candidates.append((_rank(score, i, j), score, i, j))
    candidates.sort(reverse=True)

    def take_mutual(confident_only: bool) -> None:
        for _rank_value, score, i, j in candidates:
            if i in used_old or j in used_new:
                continue
            left = best_new(i, used_new)
            right = best_old(j, used_old)
            if left is None or right is None or left[1] != j or right[1] != i:
                continue
            rivals = [
                scores[i][k] or 0.0
                for k in range(len(new_pages))
                if k != j and scores[i][k] is not None
            ]
            best_rival = max(rivals) if rivals else 0.0
            separated = not rivals or score - best_rival >= RIVAL_GAP
            # 同一页序几乎逐字相同：邻页再像，也先承认这个页序对应，再逐块看文字。
            positional_exact = i == j and score >= 0.995
            confident = (score >= CLEAR_MATCH_SCORE and separated) or positional_exact
            if confident_only and not confident:
                continue
            if not confident_only and confident:
                continue
            used_old.add(i)
            used_new.add(j)
            if confident:
                weak = score < CONFIDENT_SCORE
                pairs.append(
                    _pair(
                        "one_to_one",
                        [old_numbers[i]],
                        [new_numbers[j]],
                        score,
                        True,
                        weak,
                        "文字特征是明确的最佳对应。相似度偏低时仍逐块比较，并标记页面配对需要复核"
                        if weak
                        else "文字特征互相最佳且高于确信阈值",
                    )
                )
            else:
                pairs.append(
                    _pair(
                        "uncertain",
                        [old_numbers[i]],
                        [new_numbers[j]],
                        score,
                        False,
                        True,
                        "页面有相似文字，但存在接近的竞争页，不据此逐块判定",
                    )
                )

    take_mutual(confident_only=True)

    def remaining(used: set[int], total: int) -> list[int]:
        return [index for index in range(total) if index not in used]

    # 一页拆成连续两页，或两页合成一页。只记候选，不改写成确信的一对一。
    for i in remaining(used_old, len(old_pages)):
        for j in remaining(used_new, len(new_pages)):
            if j + 1 not in remaining(used_new, len(new_pages)):
                continue
            combined = _page_score(old_norms[i], new_norms[j] + new_norms[j + 1])
            if combined is None or combined < CONFIDENT_SCORE:
                continue
            half_a = scores[i][j] or 0.0
            half_b = scores[i][j + 1] or 0.0
            if half_a >= CONFIDENT_SCORE or half_b >= CONFIDENT_SCORE:
                continue
            used_old.add(i)
            used_new.add(j)
            used_new.add(j + 1)
            pairs.append(
                _pair(
                    "split_candidate",
                    [old_numbers[i]],
                    [new_numbers[j], new_numbers[j + 1]],
                    combined,
                    False,
                    True,
                    "旧页文字与连续两张新页拼接后相似，作为拆页候选，需人工复核",
                )
            )
            break

    for j in remaining(used_new, len(new_pages)):
        for i in remaining(used_old, len(old_pages)):
            if i + 1 not in remaining(used_old, len(old_pages)):
                continue
            combined = _page_score(old_norms[i] + old_norms[i + 1], new_norms[j])
            if combined is None or combined < CONFIDENT_SCORE:
                continue
            used_new.add(j)
            used_old.add(i)
            used_old.add(i + 1)
            pairs.append(
                _pair(
                    "merge_candidate",
                    [old_numbers[i], old_numbers[i + 1]],
                    [new_numbers[j]],
                    combined,
                    False,
                    True,
                    "连续两张旧页拼接后与新页相似，作为合页候选，需人工复核",
                )
            )
            break

    take_mutual(confident_only=False)

    # Multimodal visual-hash matching for asset/scanned pages lacking extracted text
    rem_no_text_old = [i for i in remaining(used_old, len(old_pages)) if not old_norms[i]]
    rem_no_text_new = [j for j in remaining(used_new, len(new_pages)) if not new_norms[j]]
    if rem_no_text_old and rem_no_text_new:
        v_matrix: dict[tuple[int, int], float] = {}
        for i in rem_no_text_old:
            for j in rem_no_text_new:
                v_score = _visual_score(old_pages[i], new_pages[j])
                if v_score is not None:
                    v_matrix[(i, j)] = v_score
        v_cands = sorted(
            [
                (_rank(score, i, j), score, i, j)
                for (i, j), score in v_matrix.items()
                if score >= 0.85
            ],
            reverse=True,
        )
        for _rv, score, i, j in v_cands:
            if i in used_old or j in used_new:
                continue
            avail_new = [jj for jj in rem_no_text_new if jj not in used_new and (i, jj) in v_matrix]
            avail_old = [ii for ii in rem_no_text_old if ii not in used_old and (ii, j) in v_matrix]
            if not avail_new or not avail_old:
                continue
            best_j = max(avail_new, key=lambda jj: _rank(v_matrix[(i, jj)], i, jj))
            best_i = max(avail_old, key=lambda ii: _rank(v_matrix[(ii, j)], ii, j))
            if best_j != j or best_i != i:
                continue
            rivals = [v_matrix[(i, jj)] for jj in avail_new if jj != j]
            best_rival = max(rivals) if rivals else 0.0
            if (rivals and score - best_rival < 0.06) and not (i == j and score >= 0.96):
                continue
            used_old.add(i)
            used_new.add(j)
            pairs.append(
                _pair(
                    "one_to_one",
                    [old_numbers[i]],
                    [new_numbers[j]],
                    score,
                    True,
                    False,
                    "无文字页面视觉特征互相最佳对应",
                )
            )

    # 同一页序上都没有原生文字时，按页序记为不可读配对，不说成一边缺失、一边新增。
    for i in remaining(used_old, len(old_pages)):
        if i >= len(new_pages) or i in used_new:
            continue
        if old_norms[i] or new_norms[i]:
            continue
        used_old.add(i)
        used_new.add(i)
        old_page = old_pages[i]
        new_page = new_pages[i]
        has_assets = bool(
            old_page.get("imageCount")
            or old_page.get("drawingCount")
            or new_page.get("imageCount")
            or new_page.get("drawingCount")
        )
        pairs.append(
            _pair(
                "one_to_one" if has_assets else "unreadable",
                [old_numbers[i]],
                [new_numbers[i]],
                None,
                bool(has_assets),
                not has_assets,
                "两侧均无原生文字，按页序比较图片、矢量和视觉"
                if has_assets
                else "两页都没有可提取的原生文字，只按页序搁置，不判断内容一致",
            )
        )

    for i in remaining(used_old, len(old_pages)):
        page = old_pages[i]
        reason = "打印服务商这一页没有找到确信对应页"
        if not page.get("textExtractable") and (page.get("imageCount") or page.get("drawingCount")):
            reason = "打印服务商这一页没有可提取文字，且含图片或矢量，不能按页码强行配对"
        pairs.append(_pair("missing", [old_numbers[i]], [], None, False, True, reason))

    for j in remaining(used_new, len(new_pages)):
        page = new_pages[j]
        reason = "打印平台这一页没有找到确信对应页"
        if not page.get("textExtractable") and (page.get("imageCount") or page.get("drawingCount")):
            reason = "打印平台这一页没有可提取文字，且含图片或矢量，不能按页码强行配对"
        pairs.append(_pair("added", [], [new_numbers[j]], None, False, True, reason))

    pairs.sort(key=lambda item: (item["oldPage"] or 10**6, item["newPage"] or 10**6, item["relation"]))
    return pairs
