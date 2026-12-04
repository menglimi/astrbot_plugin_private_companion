"""Tests for Multi-Index Hashing (MIH) exact-recall dedup pre-filter and soft-pair merge/ignore flows."""

from __future__ import annotations

import ast
import io
from pathlib import Path
import random
from tempfile import TemporaryDirectory
import time
from types import SimpleNamespace as NS
import unittest

from PIL import Image, ImageDraw

from astrbot_host.media import inspect_image
from companion_v2.expression.reaction_dedup import (
    HARD_PHASH_MAX,
    SIMILAR_KIND_LABELS,
    SOFT_DHASH_MAX,
    SOFT_RECALL_MAX,
    HammingMIHIndex,
    ReactionFingerprint,
    _item_summary,
    _keep_rank_key,
    compare_fingerprints,
    compute_fingerprint_from_bytes,
    evaluate_dedup,
    hamming_distance,
    scan_catalog_duplicates,
)
from companion_v2.storage.semantic import SemanticStore
from tests import test_astrbot_staging_host as support
from tests.test_reaction_perceptual_dedup import _encode_image, _make_sticker_image
from tests.test_semantic_host_api import SemanticRequests
from tests.test_semantic_integration import SemanticPort


def _brute_force_scan_catalog_duplicates(
    entries: list[dict],
    *,
    usage_counts: dict[str, int] | None = None,
    affinity_scores: dict[str, int] | None = None,
    include_similar: bool = True,
    max_similar_pairs: int = 30,
    ignored_pairs=None,
) -> dict:
    """Reference O(N^2) oracle matching the exact semantics of scan_catalog_duplicates."""
    usage = usage_counts or {}
    affinity = affinity_scores or {}
    ignored = (
        frozenset((min(str(a), str(b)), max(str(a), str(b))) for a, b in ignored_pairs)
        if ignored_pairs
        else frozenset()
    )

    normalized: list[dict] = []
    for idx, entry in enumerate(entries):
        payload = entry.get("payload") if isinstance(entry.get("payload"), dict) else {}
        awaiting = (
            payload.get("collection_state") == "awaiting_confirmation"
            and not bool(entry.get("enabled"))
        )
        normalized.append({
            "id": str(entry["id"]),
            "revision": int(entry["revision"]),
            "enabled": bool(entry["enabled"]),
            "awaiting_confirmation": awaiting,
            "payload": payload,
            "fingerprint": entry["fingerprint"],
            "order": idx,
        })

    enabled_items = [e for e in normalized if e["enabled"]]
    disabled_items = [e for e in normalized if not e["enabled"] and not e["awaiting_confirmation"]]
    awaiting_items = [e for e in normalized if e["awaiting_confirmation"]]
    library_items = enabled_items + disabled_items

    awaiting_duplicates: list[dict] = []
    similar_pairs: list[dict] = []
    seen_similar_pairs: set[tuple[str, str]] = set()
    matched_awaiting_ids: set[str] = set()

    def _record_similar(a: dict, b: dict, match):
        if not include_similar or len(similar_pairs) >= max_similar_pairs:
            return
        pair_key = (min(a["id"], b["id"]), max(a["id"], b["id"]))
        if pair_key in ignored or pair_key in seen_similar_pairs:
            return
        seen_similar_pairs.add(pair_key)
        similar_pairs.append({
            "left": _item_summary(a, usage_count=usage.get(a["id"], 0), affinity_score=affinity.get(a["id"], 0)),
            "right": _item_summary(b, usage_count=usage.get(b["id"], 0), affinity_score=affinity.get(b["id"], 0)),
            "kind": match.kind,
            "label": SIMILAR_KIND_LABELS.get(match.kind, "疑似相似"),
            "similarity": round(match.similarity, 4),
            "phash_distance": match.phash_distance,
            "dhash_distance": match.dhash_distance,
            "max_block_mae": round(match.max_block_mae, 4),
        })

    for awaiting in awaiting_items:
        best_target = None
        best_match = None
        for lib in library_items:
            match = compare_fingerprints(
                awaiting["fingerprint"],
                lib["fingerprint"],
                target_item_id=lib["id"],
                target_title=str(lib["payload"].get("name") or ""),
                allow_soft=include_similar,
            )
            if match is None:
                continue
            if match.is_hard:
                if best_match is None or (
                    0 if lib["enabled"] else 1,
                    match.mae,
                    -match.similarity,
                ) < (
                    0 if best_target["enabled"] else 1,
                    best_match.mae,
                    -best_match.similarity,
                ):
                    best_target = lib
                    best_match = match
            else:
                _record_similar(awaiting, lib, match)
        if best_target is not None and best_match is not None:
            matched_awaiting_ids.add(awaiting["id"])
            awaiting_duplicates.append({
                "awaiting": _item_summary(awaiting),
                "matched": _item_summary(
                    best_target,
                    usage_count=usage.get(best_target["id"], 0),
                    affinity_score=affinity.get(best_target["id"], 0),
                ),
                "match_tier": best_match.match_tier,
                "similarity": round(best_match.similarity, 4),
                "phash_distance": best_match.phash_distance,
                "dhash_distance": best_match.dhash_distance,
                "mae": round(best_match.mae, 5),
                "max_block_mae": round(best_match.max_block_mae, 5),
                "ncc": round(best_match.ncc, 5),
            })

    remaining_awaiting = [e for e in awaiting_items if e["id"] not in matched_awaiting_ids]
    kept_awaiting: list[dict] = []
    for awaiting in remaining_awaiting:
        best_target = None
        best_match = None
        for prior in kept_awaiting:
            match = compare_fingerprints(
                awaiting["fingerprint"],
                prior["fingerprint"],
                target_item_id=prior["id"],
                target_title=str(prior["payload"].get("name") or ""),
                allow_soft=include_similar,
            )
            if match is None:
                continue
            if match.is_hard:
                if best_match is None or match.mae < best_match.mae:
                    best_target = prior
                    best_match = match
            else:
                _record_similar(awaiting, prior, match)
        if best_target is not None and best_match is not None:
            matched_awaiting_ids.add(awaiting["id"])
            awaiting_duplicates.append({
                "awaiting": _item_summary(awaiting),
                "matched": _item_summary(best_target),
                "match_tier": best_match.match_tier,
                "similarity": round(best_match.similarity, 4),
                "phash_distance": best_match.phash_distance,
                "dhash_distance": best_match.dhash_distance,
                "mae": round(best_match.mae, 5),
                "max_block_mae": round(best_match.max_block_mae, 5),
                "ncc": round(best_match.ncc, 5),
            })
        else:
            kept_awaiting.append(awaiting)

    parent = {e["id"]: e["id"] for e in enabled_items}
    pair_matches = {}

    def _find(x: str) -> str:
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    def _union(x: str, y: str):
        rx, ry = _find(x), _find(y)
        if rx != ry:
            parent[ry] = rx

    count_enabled = len(enabled_items)
    for i in range(count_enabled):
        left = enabled_items[i]
        for j in range(i + 1, count_enabled):
            right = enabled_items[j]
            match = compare_fingerprints(
                left["fingerprint"],
                right["fingerprint"],
                target_item_id=right["id"],
                target_title=str(right["payload"].get("name") or ""),
                allow_soft=include_similar,
            )
            if match is None:
                continue
            if match.is_hard:
                _union(left["id"], right["id"])
                pair_matches[(left["id"], right["id"])] = match
                pair_matches[(right["id"], left["id"])] = match
            else:
                _record_similar(left, right, match)

    clusters: dict[str, list[dict]] = {}
    for entry in enabled_items:
        clusters.setdefault(_find(entry["id"]), []).append(entry)

    library_duplicate_groups: list[dict] = []
    for members in clusters.values():
        if len(members) < 2:
            continue
        ranked = sorted(
            members,
            key=lambda e: _keep_rank_key(
                e,
                usage_count=usage.get(e["id"], 0),
                affinity_score=affinity.get(e["id"], 0),
                order_index=e["order"],
            ),
            reverse=True,
        )
        keep_entry = ranked[0]
        keep_summary = _item_summary(
            keep_entry,
            usage_count=usage.get(keep_entry["id"], 0),
            affinity_score=affinity.get(keep_entry["id"], 0),
        )
        removals: list[dict] = []
        for dup in ranked[1:]:
            match = pair_matches.get((keep_entry["id"], dup["id"]))
            if match is None:
                match = compare_fingerprints(
                    dup["fingerprint"],
                    keep_entry["fingerprint"],
                    target_item_id=keep_entry["id"],
                    allow_soft=False,
                )
            dup_summary = _item_summary(
                dup,
                usage_count=usage.get(dup["id"], 0),
                affinity_score=affinity.get(dup["id"], 0),
            )
            dup_summary.update({
                "match_tier": match.match_tier if match else "perceptual_hard",
                "similarity": round(match.similarity, 4) if match else 1.0,
                "phash_distance": match.phash_distance if match else 0,
                "dhash_distance": match.dhash_distance if match else 0,
                "mae": round(match.mae, 5) if match else 0.0,
                "max_block_mae": round(match.max_block_mae, 5) if match else 0.0,
                "ncc": round(match.ncc, 5) if match else 1.0,
            })
            removals.append(dup_summary)
        library_duplicate_groups.append({
            "group_id": keep_entry["id"],
            "keep": keep_summary,
            "remove": removals,
        })

    library_duplicate_groups.sort(key=lambda g: (-len(g["remove"]), g["group_id"]))
    similar_pairs.sort(key=lambda p: (-p["similarity"], p["left"]["id"], p["right"]["id"]))

    return {
        "total_scanned": len(normalized),
        "awaiting_duplicates": awaiting_duplicates,
        "library_duplicate_groups": library_duplicate_groups,
        "similar_pairs": similar_pairs,
    }


def _rich_thumb_bytes() -> bytes:
    """Return a compressed 64x64 thumbnail with rich contrast so NCC >= 0.99 against itself."""
    img = _make_sticker_image((128, 128))
    fp = compute_fingerprint_from_bytes(_encode_image(img, "PNG"))
    return fp.thumb64_rgb


def _make_entry(
    item_id: str,
    phash: int,
    dhash: int,
    thumb: bytes,
    *,
    sha256: str = "",
    enabled: bool = True,
    awaiting: bool = False,
    is_animated: bool = False,
    keyframe_hashes: tuple[tuple[int, int], ...] = (),
    width: int = 256,
    height: int = 256,
    title: str = "",
) -> dict:
    payload = {"name": title or item_id, "descriptor": {"width": width, "height": height, "byte_count": 4096}}
    if awaiting:
        payload["collection_state"] = "awaiting_confirmation"
    fp = ReactionFingerprint(
        sha256=sha256 or f"sha-{item_id}",
        phash=phash,
        dhash=dhash,
        thumb64_rgb=thumb,
        aspect_ratio=(width / height) if width > 0 and height > 0 else 1.0,
        is_animated=is_animated,
        keyframe_hashes=keyframe_hashes,
        width=width,
        height=height,
    )
    return {
        "id": item_id,
        "revision": 1,
        "enabled": enabled,
        "payload": payload,
        "fingerprint": fp,
    }


def _mask_for_band_flips(widths: tuple[int, ...], flips: tuple[int, ...]) -> int:
    """Build a 64-bit XOR mask placing exactly *flips[b]* bit flips inside band *b*."""
    mask = 0
    shift = 0
    for width, count in zip(widths, flips):
        assert 0 <= count <= width
        mask |= ((1 << count) - 1) << shift
        shift += width
    return mask


class MIHExactRecallAndPerformanceTests(unittest.TestCase):
    def test_mih_exact_recall_parity_small_and_adversarial_edge_cases(self):
        rng = random.Random(20261204)
        thumb = _rich_thumb_bytes()
        entries: list[dict] = []

        # Random baseline items across enabled, disabled, and awaiting buckets.
        for i in range(60):
            entries.append(_make_entry(f"rnd-en-{i:03d}", rng.getrandbits(64), rng.getrandbits(64), thumb, enabled=True))
        for i in range(8):
            entries.append(_make_entry(f"rnd-dis-{i:02d}", rng.getrandbits(64), rng.getrandbits(64), thumb, enabled=False))
        for i in range(12):
            entries.append(_make_entry(f"rnd-aw-{i:02d}", rng.getrandbits(64), rng.getrandbits(64), thumb, enabled=False, awaiting=True))

        # 1. Adversarial d=6 hard duplicates covering 4x16 band flip splits (2,2,2,0), (2,2,1,1), (1,1,2,2)
        base_ph = rng.getrandbits(64)
        base_dh = rng.getrandbits(64)
        entries.append(_make_entry("adv-hard-base", base_ph, base_dh, thumb, enabled=True))
        for idx, flips in enumerate(((2, 2, 2, 0), (2, 2, 1, 1), (1, 1, 2, 2), (0, 2, 2, 2))):
            m = _mask_for_band_flips((16, 16, 16, 16), flips)
            self.assertEqual(m.bit_count(), HARD_PHASH_MAX)
            entries.append(_make_entry(f"adv-hard-{idx}", base_ph ^ m, base_dh ^ m, thumb, enabled=True))

        # 2. Adversarial d=12 with (3,3,3,3) across 4x16 bands (pHash only AND dHash only)
        p12_base_ph, p12_base_dh = rng.getrandbits(64), rng.getrandbits(64)
        m12_4x16 = _mask_for_band_flips((16, 16, 16, 16), (3, 3, 3, 3))
        self.assertEqual(m12_4x16.bit_count(), 12)
        entries.append(_make_entry("adv-d12-ph-base", p12_base_ph, p12_base_dh, thumb, enabled=True))
        entries.append(_make_entry("adv-d12-ph-hit", p12_base_ph ^ m12_4x16, p12_base_dh ^ ((1 << 64) - 1), thumb, enabled=True))

        d12_base_ph, d12_base_dh = rng.getrandbits(64), rng.getrandbits(64)
        m12_6b = _mask_for_band_flips((14, 10, 10, 10, 10, 10), (2, 2, 2, 2, 2, 2))
        self.assertEqual(m12_6b.bit_count(), SOFT_DHASH_MAX)
        entries.append(_make_entry("adv-d12-dh-base", d12_base_ph, d12_base_dh, thumb, enabled=True))
        entries.append(_make_entry("adv-d12-dh-hit-4x16", d12_base_ph ^ ((1 << 64) - 1), d12_base_dh ^ m12_4x16, thumb, enabled=True))
        entries.append(_make_entry("adv-d12-dh-hit-6b", d12_base_ph ^ ((1 << 64) - 1), d12_base_dh ^ m12_6b, thumb, enabled=True))

        # 3. Adversarial d=14 (Branch 2: both pHash and dHash == 14) across 5-band and 6-band splits
        d14_base_ph, d14_base_dh = rng.getrandbits(64), rng.getrandbits(64)
        entries.append(_make_entry("adv-d14-base", d14_base_ph, d14_base_dh, thumb, enabled=True))
        for idx, (widths, flips) in enumerate((
            ((13, 13, 13, 13, 12), (3, 3, 3, 3, 2)),
            ((12, 12, 12, 10, 9, 9), (3, 3, 2, 2, 2, 2)),
            ((16, 16, 16, 16), (4, 4, 3, 3)),
        )):
            m14 = _mask_for_band_flips(widths, flips)
            self.assertEqual(m14.bit_count(), SOFT_RECALL_MAX)
            entries.append(_make_entry(f"adv-d14-hit-{idx}", d14_base_ph ^ m14, d14_base_dh ^ m14, thumb, enabled=True))

        # 4. Tier 0 exact SHA-256 even when hashes are maximally distant (d=64) or micro-image (<8x8)
        sha_ph, sha_dh = rng.getrandbits(64), rng.getrandbits(64)
        entries.append(_make_entry("adv-sha-lib", sha_ph, sha_dh, thumb, sha256="deadbeef" * 8, enabled=True))
        entries.append(_make_entry("adv-sha-en", sha_ph ^ ((1 << 64) - 1), sha_dh ^ ((1 << 64) - 1), thumb, sha256="deadbeef" * 8, enabled=True))
        entries.append(_make_entry("adv-sha-micro-aw", 0, 0, thumb, sha256="deadbeef" * 8, enabled=False, awaiting=True, width=4, height=4))

        # 5. Animated 3-keyframe median (frame 0 maximally different, frames 1 & 2 close!)
        kf0_a, kf0_b = rng.getrandbits(64), rng.getrandbits(64)
        kf1_ph, kf1_dh = rng.getrandbits(64), rng.getrandbits(64)
        kf2_ph, kf2_dh = rng.getrandbits(64), rng.getrandbits(64)
        m5 = _mask_for_band_flips((16, 16, 16, 16), (2, 1, 1, 1))
        entries.append(_make_entry(
            "adv-anim-base", kf0_a, kf0_a, thumb, enabled=True, is_animated=True,
            keyframe_hashes=((kf0_a, kf0_a), (kf1_ph, kf1_dh), (kf2_ph, kf2_dh)),
        ))
        entries.append(_make_entry(
            "adv-anim-hard", kf0_a ^ ((1 << 64) - 1), kf0_a ^ ((1 << 64) - 1), thumb, enabled=True, is_animated=True,
            keyframe_hashes=((kf0_a ^ ((1 << 64) - 1), kf0_a ^ ((1 << 64) - 1)), (kf1_ph ^ m5, kf1_dh ^ m5), (kf2_ph ^ m5, kf2_dh ^ m5)),
        ))
        entries.append(_make_entry(
            "adv-anim-soft14", kf0_b, kf0_b, thumb, enabled=True, is_animated=True,
            keyframe_hashes=((kf0_b, kf0_b), (kf1_ph ^ m14, kf1_dh ^ m14), (kf2_ph ^ m14, kf2_dh ^ m14)),
        ))
        # Animated vs static soft match at d=10
        m10 = _mask_for_band_flips((16, 16, 16, 16), (3, 3, 2, 2))
        entries.append(_make_entry("adv-static-vs-anim", kf0_a ^ m10, kf0_a ^ ((1 << 64) - 1), thumb, enabled=False, awaiting=True, is_animated=False))

        # 6. Awaiting-vs-awaiting hard & soft duplicates
        aw_ph, aw_dh = rng.getrandbits(64), rng.getrandbits(64)
        entries.append(_make_entry("adv-aw-first", aw_ph, aw_dh, thumb, enabled=False, awaiting=True))
        entries.append(_make_entry("adv-aw-hard", aw_ph ^ m5, aw_dh ^ m5, thumb, enabled=False, awaiting=True))
        entries.append(_make_entry("adv-aw-soft", aw_ph ^ m12_4x16, aw_dh ^ ((1 << 64) - 1), thumb, enabled=False, awaiting=True))

        # Verify 100% exact parity against O(N^2) oracle for BOTH include_similar=False and True!
        for include_similar in (False, True):
            expected = _brute_force_scan_catalog_duplicates(
                entries, include_similar=include_similar, max_similar_pairs=200,
            )
            actual = scan_catalog_duplicates(
                entries, include_similar=include_similar, max_similar_pairs=200,
            )
            self.assertEqual(actual, expected, f"Parity mismatch for include_similar={include_similar}")

        # Sanity-check that our adversarial pairs actually matched (not vacuously empty)!
        res_soft = scan_catalog_duplicates(entries, include_similar=True, max_similar_pairs=200)
        sim_sets = {frozenset((p["left"]["id"], p["right"]["id"])) for p in res_soft["similar_pairs"]}
        self.assertIn(frozenset(("adv-d12-ph-base", "adv-d12-ph-hit")), sim_sets)
        self.assertIn(frozenset(("adv-d12-dh-base", "adv-d12-dh-hit-4x16")), sim_sets)
        self.assertIn(frozenset(("adv-d12-dh-base", "adv-d12-dh-hit-6b")), sim_sets)
        self.assertIn(frozenset(("adv-d14-base", "adv-d14-hit-0")), sim_sets)
        self.assertIn(frozenset(("adv-d14-base", "adv-d14-hit-1")), sim_sets)
        self.assertIn(frozenset(("adv-d14-base", "adv-d14-hit-2")), sim_sets)
        self.assertIn(frozenset(("adv-anim-base", "adv-anim-soft14")), sim_sets)
        self.assertIn(frozenset(("adv-anim-base", "adv-static-vs-anim")), sim_sets)
        self.assertIn(frozenset(("adv-aw-first", "adv-aw-soft")), sim_sets)

    def test_mih_exact_recall_parity_array_table_regime_n600(self):
        """Exercise the array-backed MIH path (n_slots >= 512) and verify 100% parity with O(N^2)."""
        rng = random.Random(998244353)
        thumb = _rich_thumb_bytes()
        entries = [
            _make_entry(f"item-{i:04d}", rng.getrandbits(64), rng.getrandbits(64), thumb, enabled=True)
            for i in range(600)
        ]
        # Inject adversarial d=6, d=12 (3,3,3,3), d=14 (3,3,2,2,2,2), and SHA-256 pairs inside N=600.
        m6 = _mask_for_band_flips((16, 16, 16, 16), (2, 2, 2, 0))
        m12 = _mask_for_band_flips((16, 16, 16, 16), (3, 3, 3, 3))
        m14 = _mask_for_band_flips((12, 12, 12, 10, 9, 9), (3, 3, 2, 2, 2, 2))
        b0 = entries[10]["fingerprint"]
        b1 = entries[20]["fingerprint"]
        b2 = entries[30]["fingerprint"]
        entries.append(_make_entry("inj-hard-6", b0.phash ^ m6, b0.dhash ^ m6, thumb, enabled=True))
        entries.append(_make_entry("inj-soft-12", b1.phash ^ m12, b1.dhash ^ ((1 << 64) - 1), thumb, enabled=True))
        entries.append(_make_entry("inj-soft-14", b2.phash ^ m14, b2.dhash ^ m14, thumb, enabled=True))
        entries.append(_make_entry("inj-sha", 0, 0, thumb, sha256=b0.sha256, enabled=True))

        for include_similar in (False, True):
            expected = _brute_force_scan_catalog_duplicates(
                entries, include_similar=include_similar, max_similar_pairs=100,
            )
            actual = scan_catalog_duplicates(
                entries, include_similar=include_similar, max_similar_pairs=100,
            )
            self.assertEqual(actual, expected, f"Array-path parity mismatch for include_similar={include_similar}")

    def test_evaluate_dedup_with_mih_index_matches_linear_exactly(self):
        rng = random.Random(77)
        thumb = _rich_thumb_bytes()
        catalog = []
        for i in range(120):
            fp = ReactionFingerprint(
                sha256=f"cat-sha-{i:03d}",
                phash=rng.getrandbits(64),
                dhash=rng.getrandbits(64),
                thumb64_rgb=thumb,
                aspect_ratio=1.0,
                width=256,
                height=256,
            )
            catalog.append((f"cat-{i:03d}", f"表情{i}", fp))
        tombstones = [
            (
                f"tomb-{i:02d}",
                "manual_reject",
                ReactionFingerprint(
                    sha256=f"tomb-sha-{i:02d}",
                    phash=rng.getrandbits(64),
                    dhash=rng.getrandbits(64),
                    thumb64_rgb=thumb,
                    aspect_ratio=1.0,
                    width=256,
                    height=256,
                ),
            )
            for i in range(30)
        ]

        cat_index = HammingMIHIndex.build((fp for _, _, fp in catalog), allow_soft=True)
        tomb_index = HammingMIHIndex.build((fp for _, _, fp in tombstones), allow_soft=False)

        m5 = _mask_for_band_flips((16, 16, 16, 16), (2, 1, 1, 1))
        m12 = _mask_for_band_flips((16, 16, 16, 16), (3, 3, 3, 3))
        m14 = _mask_for_band_flips((12, 12, 12, 10, 9, 9), (3, 3, 2, 2, 2, 2))
        queries = [
            # Exact SHA-256 catalog match
            ReactionFingerprint(sha256=catalog[5][2].sha256, phash=0, dhash=0, thumb64_rgb=thumb, aspect_ratio=1.0, width=256, height=256),
            # Hard perceptual catalog match
            ReactionFingerprint(sha256="q-hard", phash=catalog[12][2].phash ^ m5, dhash=catalog[12][2].dhash ^ m5, thumb64_rgb=thumb, aspect_ratio=1.0, width=256, height=256),
            # Soft d=12 catalog match
            ReactionFingerprint(sha256="q-soft12", phash=catalog[25][2].phash ^ m12, dhash=catalog[25][2].dhash ^ ((1 << 64) - 1), thumb64_rgb=thumb, aspect_ratio=1.0, width=256, height=256),
            # Soft d=14 both catalog match
            ReactionFingerprint(sha256="q-soft14", phash=catalog[40][2].phash ^ m14, dhash=catalog[40][2].dhash ^ m14, thumb64_rgb=thumb, aspect_ratio=1.0, width=256, height=256),
            # Hard perceptual tombstone match
            ReactionFingerprint(sha256="q-tomb", phash=tombstones[7][2].phash ^ m5, dhash=tombstones[7][2].dhash ^ m5, thumb64_rgb=thumb, aspect_ratio=1.0, width=256, height=256),
            # Unrelated miss
            ReactionFingerprint(sha256="q-miss", phash=rng.getrandbits(64), dhash=rng.getrandbits(64), thumb64_rgb=thumb, aspect_ratio=1.0, width=256, height=256),
        ]

        for query in queries:
            linear = evaluate_dedup(query, catalog, tombstones)
            indexed = evaluate_dedup(
                query, catalog, tombstones, catalog_index=cat_index, tombstone_index=tomb_index,
            )
            self.assertEqual(indexed, linear, f"Indexed evaluate_dedup mismatch for {query.sha256}")

    def test_mih_scale_speedup_budget_at_n1200(self):
        rng = random.Random(12345)
        thumb = _rich_thumb_bytes()
        n = 1200
        entries = [
            _make_entry(f"scale-{i:04d}", rng.getrandbits(64), rng.getrandbits(64), thumb, enabled=True)
            for i in range(n)
        ]
        m4 = _mask_for_band_flips((16, 16, 16, 16), (1, 1, 1, 1))
        entries[999] = _make_entry(
            "scale-0999",
            entries[10]["fingerprint"].phash ^ m4,
            entries[10]["fingerprint"].dhash ^ m4,
            thumb,
            enabled=True,
        )

        t0 = time.perf_counter()
        res_hard = scan_catalog_duplicates(entries, include_similar=False)
        hard_ms = (time.perf_counter() - t0) * 1000

        t1 = time.perf_counter()
        res_soft = scan_catalog_duplicates(entries, include_similar=True)
        soft_ms = (time.perf_counter() - t1) * 1000

        self.assertEqual(len(res_hard["library_duplicate_groups"]), 1)
        self.assertEqual(len(res_soft["library_duplicate_groups"]), 1)
        # Generous CI bounds (actual on 1,200 stickers is ~3ms hard / ~18ms soft).
        self.assertLess(hard_ms, 500.0, f"Hard MIH scan too slow at N={n}: {hard_ms:.1f}ms")
        self.assertLess(soft_ms, 1000.0, f"Soft MIH scan too slow at N={n}: {soft_ms:.1f}ms")

    def test_companion_v2_dedup_and_storage_modules_have_zero_host_imports(self):
        root = Path(__file__).resolve().parents[1]
        for rel in (
            "companion_v2/expression/reaction_dedup.py",
            "companion_v2/storage/semantic.py",
        ):
            path = root / rel
            tree = ast.parse(path.read_text(encoding="utf-8-sig"), filename=str(path))
            forbidden = []
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    for alias in node.names:
                        if alias.name == "astrbot" or alias.name.startswith(("astrbot.", "astrbot_host")):
                            forbidden.append(alias.name)
                elif isinstance(node, ast.ImportFrom):
                    mod = node.module or ""
                    if mod == "astrbot" or mod.startswith(("astrbot.", "astrbot_host")):
                        forbidden.append(mod)
            self.assertEqual(forbidden, [], f"{rel} must not import host modules: {forbidden}")


class IgnoredSoftPairsAndSoftMergeAPITests(SemanticRequests, unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        temporary = TemporaryDirectory(prefix="companion-mih-soft-e2e-")
        self.addCleanup(temporary.cleanup)
        self.native = support.WebContext()
        types = support.NativeAdapterTypes(
            "4.27.2", support.FakeEvent, support.FakeProvider,
            NS, NS, support.FakeReverseApi,
        )
        self.controller = support.AstrBotStagingController(
            self.native, support.host_config(), Path(temporary.name),
            native_types=types, now=lambda: support.NOW,
        )
        self.addAsyncCleanup(self.controller.terminate)
        self.selection = {
            "target_id": self.controller.settings.profile_id,
            "role_id": self.controller.settings.role_id,
        }
        self.register_semantic()

    async def _start(self):
        (await self.controller.initialize_profile()).unwrap()
        (await self.controller.start()).unwrap()
        service = self.controller.session.application.semantics
        service.gateway.port = SemanticPort()
        context = self.controller.session.profile.target
        owner = service.ensure_reaction_catalog(context)
        return service, owner

    def test_store_ignored_pairs_schema_cleanup_and_owner_promotion(self):
        with TemporaryDirectory() as temporary:
            store = SemanticStore(Path(temporary))
            with store.db(read_only=True) as db:
                self.assertEqual(db.execute("PRAGMA user_version").fetchone()[0], 9)
                tables = {row[0] for row in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
                self.assertIn("reaction_dedup_ignored_pairs", tables)

            pair = store.add_ignored_reaction_pair("owner-a", "z-id", "a-id", now=100.0)
            self.assertEqual(pair, ("a-id", "z-id"))
            self.assertEqual(store.list_ignored_reaction_pairs("owner-a"), frozenset({("a-id", "z-id")}))

            # Promote owner copies ignored pairs too
            png = _encode_image(_make_sticker_image((128, 128)), "PNG")
            store.put("owner-a", "reaction", "a-id", {"name": "A"}, content=png, enabled=True)
            store.put("owner-a", "reaction", "z-id", {"name": "Z"}, content=png, enabled=True)
            self.assertTrue(store.promote_reaction_owner("owner-a", "owner-b"))
            self.assertEqual(store.list_ignored_reaction_pairs("owner-b"), frozenset({("a-id", "z-id")}))

            # Deleting one item cleans up any ignored pair referencing it
            store.delete("owner-a", "reaction", "z-id", expected=1)
            self.assertEqual(store.list_ignored_reaction_pairs("owner-a"), frozenset())

            # Merging cleans up ignored pairs referencing removed item AND prunes stale similar_items
            store.put("owner-b", "reaction", "a-id", {
                "name": "A", "description": "主图",
                "similar_items": [{"id": "z-id", "title": "Z", "similarity": 0.92, "kind": "caption_variant"}],
            }, expected=1, enabled=True)
            merged = store.merge_reaction_duplicate("owner-b", "a-id", "z-id", expected_keep_revision=2, expected_remove_revision=1)
            self.assertTrue(merged["metadata_enriched"])
            self.assertEqual(store.list_ignored_reaction_pairs("owner-b"), frozenset())
            kept = store.get("owner-b", "reaction", "a-id")
            self.assertNotIn("similar_items", kept["payload"])

    async def test_ignore_similar_pair_and_soft_merge_endpoints_end_to_end(self):
        service, owner = await self._start()

        base = inspect_image(_encode_image(_make_sticker_image((320, 320)), "PNG"), 0)
        cap1 = inspect_image(_encode_image(_make_sticker_image((320, 320), caption="早安哦"), "PNG"), 0)
        cap2 = inspect_image(_encode_image(_make_sticker_image((320, 320), caption="晚安啦"), "PNG"), 0)

        e_base = service.store.put(owner, "reaction", base.descriptor.content_hash, {
            "name": "底图主图", "description": "眨眼", "visible_text": "", "tags": "", "emotions": "开心", "intents": "",
            "descriptor": {"width": 320, "height": 320, "byte_count": len(base.content), "mime_type": "image/png",
                           "position": 0, "content_hash": base.descriptor.content_hash},
            "collection_source": "manual", "analysis": "manual",
        }, content=base.content, enabled=True)
        e_cap1 = service.store.put(owner, "reaction", cap1.descriptor.content_hash, {
            "name": "早安换字版", "description": "", "visible_text": "早安哦", "tags": "问候", "emotions": "", "intents": "",
            "descriptor": {"width": 320, "height": 320, "byte_count": len(cap1.content), "mime_type": "image/png",
                           "position": 0, "content_hash": cap1.descriptor.content_hash},
            "collection_source": "manual", "analysis": "manual",
        }, content=cap1.content, enabled=True)
        e_cap2 = service.store.put(owner, "reaction", cap2.descriptor.content_hash, {
            "name": "晚安换字版", "description": "", "visible_text": "晚安啦", "tags": "晚安", "emotions": "", "intents": "",
            "descriptor": {"width": 320, "height": 320, "byte_count": len(cap2.content), "mime_type": "image/png",
                           "position": 0, "content_hash": cap2.descriptor.content_hash},
            "collection_source": "manual", "analysis": "manual",
        }, content=cap2.content, enabled=True)

        # Initial scan surfaces soft pairs between base and both caption variants
        scan1 = await self.semantic_request(self.selection, action="scan_reaction_duplicates", include_similar=True)
        self.assertEqual(scan1["status"], "ok", scan1)
        token = scan1["data"]["edit_token"]
        sim_pairs1 = {frozenset((p["left"]["id"], p["right"]["id"])) for p in scan1["data"]["similar_pairs"]}
        self.assertIn(frozenset((e_base["id"], e_cap1["id"])), sim_pairs1)
        self.assertIn(frozenset((e_base["id"], e_cap2["id"])), sim_pairs1)

        # Stale edit_token is rejected
        bad_ignore = await self.semantic_request(
            self.selection,
            action="ignore_reaction_similar_pair",
            edit_token="0" * 64,
            left_id=e_base["id"],
            right_id=e_cap1["id"],
        )
        self.assertEqual(bad_ignore["data"]["code"], "semantic_conflict")

        # Mark (e_base, e_cap1) as distinct -> persists and is suppressed on subsequent scans
        ok_ignore = await self.semantic_request(
            self.selection,
            action="ignore_reaction_similar_pair",
            edit_token=token,
            left_id=e_cap1["id"],
            right_id=e_base["id"],
        )
        self.assertEqual(ok_ignore["status"], "ok", ok_ignore)
        self.assertTrue(ok_ignore["data"]["ignored"])

        scan2 = await self.semantic_request(self.selection, action="scan_reaction_duplicates", include_similar=True)
        self.assertEqual(scan2["status"], "ok", scan2)
        sim_pairs2 = {frozenset((p["left"]["id"], p["right"]["id"])) for p in scan2["data"]["similar_pairs"]}
        self.assertNotIn(frozenset((e_base["id"], e_cap1["id"])), sim_pairs2)
        self.assertIn(frozenset((e_base["id"], e_cap2["id"])), sim_pairs2)

        # Quick merge soft pair (keep e_base, remove e_cap2) via cleanup_reaction_duplicates
        merge_resp = await self.semantic_request(
            self.selection,
            action="cleanup_reaction_duplicates",
            edit_token=scan2["data"]["edit_token"],
            mode="merge_library",
            merge_pairs=[{
                "keep_id": e_base["id"],
                "remove_id": e_cap2["id"],
                "keep_revision": e_base["revision"],
                "remove_revision": e_cap2["revision"],
            }],
        )
        self.assertEqual(merge_resp["status"], "ok", merge_resp)
        self.assertEqual(merge_resp["data"]["merged_count"], 1)
        kept = service.store.get(owner, "reaction", e_base["id"])
        self.assertEqual(kept["payload"]["tags"], "晚安")


if __name__ == "__main__":
    unittest.main()
