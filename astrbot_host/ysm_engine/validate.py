"""
Strict YSM 2.5 / 2.6 Model Pack Validator.

Checks:
  1. UTF-8 (no BOM) valid JSON across all pack files.
  2. ysm.json spec=2, metadata.name, metadata.license.type, exact-case and in-pack file references exist.
  3. YSM 2.6.0 UV Standard: texture_width == PNG width, integer non-zero uv & uv_size, in-bounds.
  4. Required YSM bones & locators present and properly nested.
  5. arm.json has root LeftArm & RightArm with zero root rotation and valid UVs.
  6. All animation bone references exist in main.json; all 29 core YSM animations present.
"""
from __future__ import annotations

import argparse
import json
import math
import re
import sys
from pathlib import Path
from tempfile import gettempdir
from typing import Dict, List, Set, Tuple
from PIL import Image

REQUIRED_BONES = [
    "All",
    "Waist",
    "Body",
    "AllHead",
    "Head",
    "ViewLocator",
    "RightArm",
    "RightHand",
    "RightHandLocator",
    "LeftArm",
    "LeftHand",
    "LeftHandLocator",
    "RightLeg",
    "LeftLeg",
    "ElytraLocator",
    "BackpackLocator",
    "LeftShoulderLocator",
    "RightShoulderLocator",
]

REQUIRED_MAIN_ANIMS = [
    "empty",
    "gui",
    "idle",
    "walk",
    "run",
    "sneaking",
    "sneak",
    "jump",
    "swim",
    "swim_stand",
    "fly",
    "elytra_fly",
    "sit",
    "boat",
    "ride",
    "ride_pig",
    "sleep",
    "climb",
    "climbing",
    "ladder_up",
    "ladder_stillness",
    "ladder_down",
    "swing_hand",
    "swing_offhand",
    "use_mainhand",
    "use_offhand",
    "attacked",
    "death",
    "parallel0",
]


def _is_safe_pack_rel(rel) -> bool:
    """Rejects empty, absolute, drive-qualified, backslash, or parent-escaping paths."""
    if not isinstance(rel, str) or not rel:
        return False
    # YSM manifests use forward-slash relative paths; reject backslashes so a
    # POSIX validator and a Windows game client agree on the same path.
    if "\\" in rel or "\x00" in rel:
        return False
    p = Path(rel)
    if p.is_absolute() or p.drive:
        return False
    if not p.parts:
        return False
    if any(part == ".." for part in p.parts):
        return False
    return True


def _check_exact_case_path(root: Path, rel: str) -> bool:
    if not _is_safe_pack_rel(rel):
        return False
    root_resolved = root.resolve()
    cur = root
    for part in Path(rel).parts:
        if not cur.is_dir():
            return False
        names = {p.name for p in cur.iterdir()}
        if part not in names:
            return False
        nxt = cur / part
        try:
            if not nxt.resolve().is_relative_to(root_resolved):
                return False
        except (OSError, ValueError):
            return False
        cur = nxt
    return cur.is_file()


_DOUBLE_QUOTED_HOST_PATH_RE = re.compile(
    r'"(?:[A-Za-z]:(?:\\\\|\\|/)|(?:\\\\){1,2}[^\\\r\n"<>|]+\\|/(?:Users|home|tmp|var|private|opt|etc|root|srv|mnt|Volumes|proc|sys|dev|app|workspace)/)[^"\r\n]+"',
    re.IGNORECASE,
)
_SINGLE_QUOTED_HOST_PATH_RE = re.compile(
    r"'(?:[A-Za-z]:(?:\\\\|\\|/)|(?:\\\\){1,2}[^\\\r\n<>|]+\\|/(?:Users|home|tmp|var|private|opt|etc|root|srv|mnt|Volumes|proc|sys|dev|app|workspace)/)[^'\r\n]*(?:'[A-Za-z][^'\r\n]*)*'",
    re.IGNORECASE,
)
_HOST_PATH_START_RE = re.compile(
    r"(?<![A-Za-z0-9_./:-])(?:"
    r"[A-Za-z]:(?:\\\\|\\|/)"
    r"|(?:\\\\){1,2}[^\\\s'\"`<>|,;):]+(?:\\\\|\\)"
    r"|/(?:Users|home|tmp|var|private|opt|etc|root|srv|mnt|Volumes|proc|sys|dev|app|workspace)/"
    r")",
    re.IGNORECASE,
)
_TEMP_WORK_PREFIX_RE = re.compile(
    r"(?<![A-Za-z0-9_.-])companion-ysm-(?:import-|task-)?[^\s/\\'\"`<>|]+(?:\\\\|\\|/)"
)
_COMPANION_TEMP_HOST_RE = re.compile(
    r"(?<![A-Za-z0-9_./:-])(?:[A-Za-z]:(?:\\\\|\\|/)|(?:\\\\){1,2}|/)[^\r\n\"`<>|,;):]{0,256}?companion-ysm-(?:import-|task-)?[^\s/\\'\"`<>|]+(?:\\\\|\\|/)",
    re.IGNORECASE,
)
_FILE_EXT_RE = re.compile(r"\.[A-Za-z0-9]{1,6}\Z")
_HARD_STOP_CHARS = frozenset("\r\n\"`<>|,;):")
_TRAILING_DIR_STOPWORDS = frozenset({
    "and", "or", "in", "is", "was", "are", "were", "for", "to", "of", "on", "at",
    "with", "from", "by", "not", "no", "has", "have", "had", "failed", "error",
    "missing", "invalid", "unexpectedly", "line", "char", "column", "expected",
})
_MAX_SEG_LOOKAHEAD = 80


def _reject_non_finite(token: str):
    raise ValueError(f"non-finite JSON constant: {token}")


def _is_exact_int(value) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _is_finite_number(value) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def _path_basename_or_placeholder(raw_path: str) -> str:
    normalized = raw_path.replace("\\\\", "/").replace("\\", "/").rstrip("/")
    tail = normalized.rsplit("/", 1)[-1]
    return tail if tail and "." in tail and not tail.startswith(".") else "<path>"


def _is_closing_quote(text: str, pos: int) -> bool:
    ch = text[pos]
    if ch != "'":
        return False
    prev_ok = pos > 0 and text[pos - 1].isalnum()
    next_ok = pos + 1 < len(text) and text[pos + 1].isalpha()
    return not (prev_ok and next_ok)


def _scan_unquoted_host_paths(text: str) -> str:
    """Strictly linear O(N) redactor for unquoted Windows, UNC, and POSIX host paths."""
    out: List[str] = []
    n = len(text)
    cursor = 0
    while cursor < n:
        match = _HOST_PATH_START_RE.search(text, cursor)
        if match is None:
            out.append(text[cursor:])
            break
        start = match.start()
        prefix = match.group(0)
        sep = "\\" if "\\" in prefix else "/"
        other_sep = "/" if sep == "\\" else "\\"
        pos = match.end()
        seg_start = pos

        while pos < n:
            ch = text[pos]
            if ch in _HARD_STOP_CHARS or ch == other_sep or _is_closing_quote(text, pos):
                break
            if ch == sep:
                pos += 1
                if sep == "\\" and pos < n and text[pos] == "\\":
                    pos += 1
                seg_start = pos
                continue
            if ch == " ":
                cur_seg = text[seg_start:pos]
                if not cur_seg or _FILE_EXT_RE.search(cur_seg):
                    break
                # Look ahead within a bounded window to see if this space is inside a
                # multi-word directory name (followed by another separator) or a final
                # multi-word directory name (e.g. "Alice Smith" / "My Folder").
                probe = pos + 1
                limit = min(n, pos + 1 + _MAX_SEG_LOOKAHEAD)
                found_sep = -1
                if probe < n and text[probe] not in (" ", sep, other_sep) and text[probe] not in _HARD_STOP_CHARS:
                    word_start = probe
                    while probe < limit:
                        pch = text[probe]
                        if pch in _HARD_STOP_CHARS or pch == other_sep or _is_closing_quote(text, probe):
                            break
                        if pch == sep:
                            found_sep = probe
                            break
                        if pch == " ":
                            prev_word = text[word_start:probe]
                            if _FILE_EXT_RE.search(prev_word):
                                break
                            if probe + 1 < n and text[probe + 1] in (sep, other_sep):
                                break
                            word_start = probe + 1
                        probe += 1
                if found_sep != -1:
                    pos = found_sep + 1
                    if sep == "\\" and pos < n and text[pos] == "\\":
                        pos += 1
                    seg_start = pos
                    continue
                # No further separator: allow a trailing multi-word folder token like
                # "Alice Smith" or "My Folder" when Title-Cased/numeric and not prose.
                nxt_start = pos + 1
                nxt_end = nxt_start
                while nxt_end < n:
                    nch = text[nxt_end]
                    if nch == " " or nch == sep or nch == other_sep or nch in _HARD_STOP_CHARS or _is_closing_quote(text, nxt_end):
                        break
                    nxt_end += 1
                nxt_word = text[nxt_start:nxt_end]
                if (
                    nxt_word
                    and nxt_word.lower() not in _TRAILING_DIR_STOPWORDS
                    and (nxt_word[0].isupper() or nxt_word[0].isdigit())
                    and (nxt_end == n or text[nxt_end] in _HARD_STOP_CHARS or _is_closing_quote(text, nxt_end))
                ):
                    pos = nxt_end
                    break
                break
            pos += 1

        out.append(text[cursor:start])
        out.append(_path_basename_or_placeholder(text[start:pos]))
        cursor = pos
    return "".join(out)


def sanitize_host_paths(text: str, base_dir: Path | None = None) -> str:
    """Strip host filesystem paths and temporary directory prefixes from error messages."""
    cleaned = str(text)
    temp_root = Path(gettempdir())
    bases: List[Path] = []
    if temp_root.is_absolute():
        bases.append(temp_root)
    bases.append(temp_root.resolve())
    if base_dir is not None:
        base = Path(base_dir)
        if base.is_absolute():
            bases.append(base)
        bases.append(base.resolve())
    candidates = []
    for base in bases:
        raw = str(base).rstrip("/\\")
        posix = base.as_posix().rstrip("/")
        if raw:
            candidates.extend([raw, raw.replace("\\", "\\\\")])
        if posix:
            candidates.append(posix)
    for prefix in sorted(set(candidates), key=len, reverse=True):
        if not prefix or prefix in ("/", "\\"):
            continue
        sep_pattern = re.compile(
            r"(?<![A-Za-z0-9_./:-])" + re.escape(prefix) + r"(?:\\\\|\\|/)(?=\S)",
            re.IGNORECASE,
        )
        cleaned = sep_pattern.sub("", cleaned)
        bare_pattern = re.compile(
            r"(?<![A-Za-z0-9_./:-])" + re.escape(prefix) + r"(?=$|[\s'\"`<>|,;):])",
            re.IGNORECASE,
        )
        cleaned = bare_pattern.sub("<path>", cleaned)

    if "companion-ysm-" in cleaned.lower():
        cleaned = _COMPANION_TEMP_HOST_RE.sub("", cleaned)

    def _replace_quoted(match: re.Match) -> str:
        raw = match.group(0)
        quote = raw[0]
        return f"{quote}{_path_basename_or_placeholder(raw[1:-1])}{quote}"

    cleaned = _DOUBLE_QUOTED_HOST_PATH_RE.sub(_replace_quoted, cleaned)
    cleaned = _SINGLE_QUOTED_HOST_PATH_RE.sub(_replace_quoted, cleaned)
    cleaned = _scan_unquoted_host_paths(cleaned)
    if "companion-ysm-" in cleaned.lower():
        cleaned = _TEMP_WORK_PREFIX_RE.sub("", cleaned)
    return cleaned


_sanitize_detail = sanitize_host_paths


def _load_json_no_bom(path: Path, errors: List[str], *, label: str | None = None):
    display = label or path.name
    try:
        raw = path.read_bytes()
    except OSError as e:
        errors.append(f"Unreadable JSON file {display}: {type(e).__name__}")
        return None
    if raw.startswith(b"\xef\xbb\xbf"):
        errors.append(f"UTF-8 BOM detected (disallowed by YSM): {display}")
        raw = raw[3:]
    try:
        return json.loads(raw.decode("utf-8"), parse_constant=_reject_non_finite)
    except (UnicodeDecodeError, json.JSONDecodeError, ValueError, RecursionError) as e:
        errors.append(f"Invalid JSON in {display}: {_sanitize_detail(str(e))}")
        return None


def _load_json_object(path: Path, errors: List[str], *, label: str) -> dict | None:
    before = len(errors)
    data = _load_json_no_bom(path, errors, label=label)
    if data is None and len(errors) > before:
        return None
    if not isinstance(data, dict):
        errors.append(f"{label}: root must be a JSON object, got {type(data).__name__}")
        return None
    return data


def _extract_bones_map(geo) -> Dict[str, dict]:
    if not isinstance(geo, dict):
        return {}
    geos = geo.get("minecraft:geometry")
    if not isinstance(geos, list) or not geos or not isinstance(geos[0], dict):
        return {}
    bones = geos[0].get("bones")
    if not isinstance(bones, list):
        return {}
    mapping: Dict[str, dict] = {}
    for bone in bones:
        if isinstance(bone, dict):
            bname = bone.get("name")
            if isinstance(bname, str) and bname.strip():
                mapping[bname] = bone
    return mapping


def _check_geo_uvs(geo: dict, tex_w: int, tex_h: int, label: str, errors: List[str]) -> Set[str]:
    bone_names: Set[str] = set()
    if not isinstance(geo, dict):
        errors.append(f"{label}: root must be a JSON object")
        return bone_names
    if geo.get("format_version") != "1.12.0":
        errors.append(f"{label}: format_version should be '1.12.0', got {geo.get('format_version')!r}")
    geos = geo.get("minecraft:geometry")
    if not isinstance(geos, list) or not geos:
        errors.append(f"{label}: missing minecraft:geometry array")
        return bone_names
    g0 = geos[0]
    if not isinstance(g0, dict):
        errors.append(f"{label}: minecraft:geometry[0] must be an object")
        return bone_names
    desc = g0.get("description")
    if not isinstance(desc, dict):
        errors.append(f"{label}: description must be an object")
        desc = {}
    desc_w = desc.get("texture_width")
    desc_h = desc.get("texture_height")
    if not (_is_exact_int(desc_w) and _is_exact_int(desc_h) and desc_w == tex_w and desc_h == tex_h):
        errors.append(
            f"{label}: texture_width/height ({desc_w}x{desc_h}) "
            f"must match PNG ({tex_w}x{tex_h}) for YSM 2.6.0 UV unit=1"
        )
    bones = g0.get("bones", [])
    if not isinstance(bones, list):
        errors.append(f"{label}: bones must be an array")
        return bone_names
    for bi, b in enumerate(bones):
        if not isinstance(b, dict):
            errors.append(f"{label}: bones[{bi}] must be an object")
            continue
        bname = b.get("name")
        if not isinstance(bname, str) or not bname.strip():
            errors.append(f"{label}: bones[{bi}].name must be a non-empty string")
            continue
        if bname in bone_names:
            errors.append(f"{label}: duplicate bone '{bname}'")
        bone_names.add(bname)
        parent = b.get("parent")
        if parent is not None and (not isinstance(parent, str) or not parent.strip()):
            errors.append(f"{label}: bone '{bname}' parent must be a string")
        cubes = b.get("cubes", [])
        if not isinstance(cubes, list):
            errors.append(f"{label}: bone '{bname}' cubes must be an array")
            continue
        for ci, c in enumerate(cubes):
            if not isinstance(c, dict):
                errors.append(f"{label}: bone '{bname}' cube {ci} must be an object")
                continue
            uv = c.get("uv")
            if not isinstance(uv, dict):
                errors.append(f"{label}: bone '{bname}' cube {ci} does not use per-face UV dict")
                continue
            for fname, fuv in uv.items():
                if not isinstance(fuv, dict):
                    errors.append(f"{label}: {bname}[{ci}].{fname} UV face must be an object")
                    continue
                raw_uv = fuv.get("uv")
                raw_size = fuv.get("uv_size")
                if not isinstance(raw_uv, list) or len(raw_uv) != 2:
                    errors.append(f"{label}: {bname}[{ci}].{fname}.uv must be a 2-item array")
                    u = v = None
                else:
                    u, v = raw_uv
                if not isinstance(raw_size, list) or len(raw_size) != 2:
                    errors.append(f"{label}: {bname}[{ci}].{fname}.uv_size must be a 2-item array")
                    uw = vh = None
                else:
                    uw, vh = raw_size
                for val, tag in ((u, "u"), (v, "v"), (uw, "uv_size[0]"), (vh, "uv_size[1]")):
                    if not _is_exact_int(val):
                        errors.append(f"{label}: {bname}[{ci}].{fname}.{tag}={val!r} must be exact int")
                if _is_exact_int(uw) and _is_exact_int(vh):
                    if uw == 0 or vh == 0:
                        errors.append(f"{label}: {bname}[{ci}].{fname} has zero uv_size ({uw}, {vh})")
                    if _is_exact_int(u) and _is_exact_int(v):
                        x0, x1 = min(u, u + uw), max(u, u + uw)
                        y0, y1 = min(v, v + vh), max(v, v + vh)
                        if x0 < 0 or y0 < 0 or x1 > tex_w or y1 > tex_h:
                            errors.append(
                                f"{label}: {bname}[{ci}].{fname} UV [{x0},{y0}]->[{x1},{y1}] out of bounds ({tex_w}x{tex_h})"
                            )
    return bone_names


def validate_pack(pack_dir: Path, quiet: bool = False) -> List[str]:
    """Validates an unpacked YSM 2.5/2.6 model directory and returns a list of error strings."""
    pack_dir = Path(pack_dir)
    errors: List[str] = []
    warnings: List[str] = []

    ysm_path = pack_dir / "ysm.json"
    if not ysm_path.exists():
        return ["Missing ysm.json in pack directory"]

    ysm = _load_json_object(ysm_path, errors, label="ysm.json")
    if ysm is None:
        return errors

    spec = ysm.get("spec")
    if not (_is_exact_int(spec) and spec == 2):
        errors.append(f"ysm.json: spec must be 2, got {spec!r}")

    metadata = ysm.get("metadata")
    if not isinstance(metadata, dict):
        errors.append("ysm.json: metadata must be an object")
    else:
        if not isinstance(metadata.get("name"), str) or not metadata["name"].strip():
            errors.append("ysm.json: metadata.name is required")
        license_info = metadata.get("license")
        if not isinstance(license_info, dict):
            errors.append("ysm.json: metadata.license is required")
        elif not isinstance(license_info.get("type"), str) or not license_info["type"].strip():
            errors.append("ysm.json: metadata.license.type is required")

    files = ysm.get("files")
    if not isinstance(files, dict):
        errors.append("ysm.json: files must be an object")
        files = {}
    player = files.get("player", {})
    if not isinstance(player, dict):
        errors.append("ysm.json: files.player must be an object")
        player = {}
    model_cfg = player.get("model", {})
    if not isinstance(model_cfg, dict):
        errors.append("ysm.json: files.player.model must be an object")
        model_cfg = {}
    main_rel = model_cfg.get("main")
    arm_rel = model_cfg.get("arm")
    tex_list = player.get("texture", [])
    anim_cfg = player.get("animation", {})

    for key, rel in [("model.main", main_rel), ("model.arm", arm_rel)]:
        if not rel:
            errors.append(f"ysm.json: missing or wrong-case path for {key}: {rel!r}")
        elif not _is_safe_pack_rel(rel):
            errors.append(f"ysm.json: {key} must stay inside the pack: {rel!r}")
        elif not _check_exact_case_path(pack_dir, rel):
            errors.append(f"ysm.json: missing or wrong-case path for {key}: {rel!r}")

    if not isinstance(tex_list, list) or not tex_list:
        errors.append("ysm.json: files.player.texture must be a non-empty array")
        tex_w = tex_h = 512
    else:
        tex_paths: List[Tuple[int, str]] = []
        for i, entry in enumerate(tex_list):
            tex_rel = entry.get("uv") if isinstance(entry, dict) else entry
            if not _is_safe_pack_rel(tex_rel):
                errors.append(f"ysm.json: texture[{i}] must stay inside the pack: {tex_rel!r}")
            elif not _check_exact_case_path(pack_dir, tex_rel):
                errors.append(f"ysm.json: missing or wrong-case texture[{i}]: {tex_rel!r}")
            else:
                tex_paths.append((i, tex_rel))

        if not tex_paths:
            tex_w = tex_h = 512
        else:
            tex_w = tex_h = 512
            base_size = None
            for i, tex_rel in tex_paths:
                try:
                    with Image.open(pack_dir / tex_rel) as im:
                        im.load()
                        size = im.size
                        mode = im.mode
                        fmt = im.format
                except Exception as e:
                    errors.append(
                        f"ysm.json: unreadable texture[{i}] {tex_rel!r}: {_sanitize_detail(str(e), pack_dir)}"
                    )
                    continue

                if i == 0:
                    base_size = size
                    tex_w, tex_h = size
                elif base_size is not None and size != base_size:
                    errors.append(
                        f"ysm.json: texture[{i}] size {size[0]}x{size[1]} does not match "
                        f"texture[0] {base_size[0]}x{base_size[1]}: {tex_rel!r}"
                    )
                if fmt != "PNG":
                    errors.append(f"ysm.json: texture[{i}] is not a PNG ({fmt}): {tex_rel!r}")
                if mode != "RGBA":
                    warnings.append(f"Texture {tex_rel} mode is {mode}, RGBA recommended")

    main_bones: Set[str] = set()
    main_bones_map: Dict[str, dict] = {}
    if main_rel and _check_exact_case_path(pack_dir, main_rel):
        main_geo = _load_json_object(pack_dir / main_rel, errors, label=main_rel)
        if main_geo is not None:
            main_bones = _check_geo_uvs(main_geo, tex_w, tex_h, main_rel, errors)
            main_bones_map = _extract_bones_map(main_geo)

            for req in REQUIRED_BONES:
                if req not in main_bones:
                    errors.append(f"main.json: missing required YSM bone/locator '{req}'")

            def has_ancestor(bname: str, anc: str) -> bool:
                cur = bname
                seen = set()
                while isinstance(cur, str) and cur and cur not in seen:
                    seen.add(cur)
                    p = main_bones_map.get(cur, {}).get("parent")
                    if not isinstance(p, str):
                        return False
                    if p == anc:
                        return True
                    cur = p
                return False

            parent_checks = [
                ("RightHandLocator", "RightHand"),
                ("RightHand", "RightArm"),
                ("LeftHandLocator", "LeftHand"),
                ("LeftHand", "LeftArm"),
                ("Head", "AllHead"),
                ("ViewLocator", "Head"),
                ("AllHead", "Body"),
            ]
            for child, anc in parent_checks:
                if child in main_bones_map and anc in main_bones_map:
                    if not has_ancestor(child, anc):
                        errors.append(f"main.json: '{child}' must be nested under '{anc}'")

    if arm_rel and _check_exact_case_path(pack_dir, arm_rel):
        arm_geo = _load_json_object(pack_dir / arm_rel, errors, label=arm_rel)
        if arm_geo is not None:
            arm_bones = _check_geo_uvs(arm_geo, tex_w, tex_h, arm_rel, errors)
            arm_map = _extract_bones_map(arm_geo)
            for side in ("LeftArm", "RightArm"):
                if side not in arm_bones or side not in arm_map:
                    errors.append(f"arm.json: missing root bone '{side}'")
                else:
                    if "parent" in arm_map[side]:
                        errors.append(f"arm.json: '{side}' must be a root bone (no parent)")
                    rot = arm_map[side].get("rotation", [0, 0, 0])
                    if (not isinstance(rot, list) or len(rot) != 3
                            or any(not _is_finite_number(r) for r in rot)):
                        errors.append(f"arm.json: '{side}' rotation must be [0,0,0], got {rot!r}")
                    elif any(abs(float(r)) > 1e-4 for r in rot):
                        errors.append(f"arm.json: '{side}' rotation must be [0,0,0], got {rot}")

    if not isinstance(anim_cfg, dict):
        errors.append("ysm.json: files.player.animation must be an object")
        anim_cfg = {}
    for akey, arel in anim_cfg.items():
        if not _is_safe_pack_rel(arel):
            errors.append(f"ysm.json: animation.{akey} must stay inside the pack: {arel!r}")
            continue
        if not _check_exact_case_path(pack_dir, arel):
            errors.append(f"ysm.json: missing animation.{akey}: {arel!r}")
            continue
        adata = _load_json_object(pack_dir / arel, errors, label=arel)
        if adata is None:
            continue
        if adata.get("format_version") != "1.8.0":
            warnings.append(f"{arel}: format_version is {adata.get('format_version')!r}, '1.8.0' recommended")
        anims = adata.get("animations")
        if not isinstance(anims, dict):
            errors.append(f"{arel}: animations must be an object")
            continue
        if akey == "main":
            for req_a in REQUIRED_MAIN_ANIMS:
                if req_a not in anims:
                    errors.append(f"{arel}: missing required YSM main animation '{req_a}'")
        for aname, acfg in anims.items():
            if not isinstance(acfg, dict):
                errors.append(f"{arel} -> animation '{aname}' must be an object")
                continue
            bones_cfg = acfg.get("bones")
            if bones_cfg is None:
                if "bones" in acfg:
                    errors.append(f"{arel} -> animation '{aname}' bones must be an object")
                continue
            if not isinstance(bones_cfg, dict):
                errors.append(f"{arel} -> animation '{aname}' bones must be an object")
                continue
            for bname in bones_cfg.keys():
                if main_bones and bname not in main_bones:
                    errors.append(f"{arel} -> animation '{aname}' references unknown bone '{bname}'")

    lang_rel = files.get("language_path", "lang")
    if not _is_safe_pack_rel(lang_rel):
        errors.append(f"ysm.json: language_path must stay inside the pack: {lang_rel!r}")
    else:
        lang_dir = pack_dir / lang_rel
        try:
            pack_root = pack_dir.resolve()
            if not lang_dir.resolve().is_relative_to(pack_root):
                errors.append(f"ysm.json: language_path must stay inside the pack: {lang_rel!r}")
            elif lang_dir.is_dir():
                for lf in lang_dir.glob("*.json"):
                    rel_lf = lf.relative_to(pack_dir).as_posix()
                    if not lf.resolve().is_relative_to(pack_root):
                        errors.append(f"ysm.json: language file must stay inside the pack: {rel_lf!r}")
                        continue
                    _load_json_object(lf, errors, label=rel_lf)
        except (OSError, ValueError):
            errors.append(f"ysm.json: invalid language_path: {lang_rel!r}")

    if not quiet:
        print(f"=== YSM Validation Report for {pack_dir} ===")
        print(f"  Bones in main.json: {len(main_bones)} | Texture: {tex_w}x{tex_h}")
        if warnings:
            print(f"  Warnings ({len(warnings)}):")
            for w in warnings:
                print(f"    [WARN] {w}")
        if errors:
            print(f"  ERRORS ({len(errors)}):")
            for e in errors:
                print(f"    [FAIL] {e}")
        else:
            print("  ALL CHECKS PASSED (0 errors)!")
    return errors


def main(argv: List[str] | None = None):
    parser = argparse.ArgumentParser(description="Validate a YSM 2.5/2.6 model pack directory.")
    parser.add_argument("pack_dir", type=Path, help="Path to unpacked YSM model folder containing ysm.json")
    args = parser.parse_args(argv)
    errs = validate_pack(args.pack_dir)
    sys.exit(0 if not errs else 1)


if __name__ == "__main__":
    main()
