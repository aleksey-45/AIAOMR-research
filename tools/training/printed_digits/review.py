#!/usr/bin/env python3
r"""文件系统即标签：printed digits 候选人工清洗/审阅工作区。

工作区结构（默认 build/tmp/training/printed_digits/review/，git 忽略）::

    review/
      0/ 1/ ... 9/ X/            # 训练标签：把图片拖进对应文件夹
      other/ digit_fragment/     # 完整非目标符号 / 数字残片（被截断、缺笔的数字字形）
      deferred/                  # 暂不处理（不是标签；可随时再拖出来）
      excluded_timesig/          # 拍号排除（由 extract 的排除清单自动预置，勿改）
      excluded_nondigit/         # 非数字排除（字母 o、五线内采样碎片等；非标签、不进负样本）
      inbox/<source>/            # 待审阅：tab / printed_measure / multi_rest_count / ...
      contexts/<同名>.png        # 只读上下文预览（红框=候选；不参与移动/同步）
      state/                     # labels.jsonl / summary.md / 历史与快照
      README.md, workspace.json

候选图片文件名 = 来源短标签__unit_key(/换成__)__export_id.png；
PNG 内还嵌了 candidate_id / source / unit_key 元数据。图片位置就是它的当前状态：

- 在 inbox/<source>/：未标注
- 在 0..9 / X / other / digit_fragment：人工标签（0-9+X 为训练正类；other 与 digit_fragment 非目标）
- 在 deferred/：暂缓，不计入标签
- 在 excluded_timesig/：拍号排除，不计入标签
- 在 excluded_nondigit/：非数字样本排除（字母 o、五线内采样碎片等），不计标签、不进负样本

移动是唯一事实来源；sync 只读扫描目录并把结果写成标签快照。不要复制图片
（同一候选出现在两个位置会被报错拦下）；不要删除图片（确实不要了请放 deferred/）。

用法（研究仓根目录）::

    .\.venv\Scripts\python.exe -X utf8 -m tools.training.printed_digits.review prepare
    .\.venv\Scripts\python.exe -X utf8 -m tools.training.printed_digits.review status
    .\.venv\Scripts\python.exe -X utf8 -m tools.training.printed_digits.review sync
    .\.venv\Scripts\python.exe -X utf8 -m tools.training.printed_digits.review serve --port 8765
"""

from __future__ import annotations

import argparse
import concurrent.futures
import hashlib
import json
import os
import sys
import threading
import time
import traceback
from dataclasses import dataclass, field
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, quote, urlparse

from PIL import Image, ImageDraw, PngImagePlugin

REVIEW_VERSION = "0.3.0"
WORKSPACE_SCHEMA_VERSION = 1
REPO_ROOT = Path(__file__).resolve().parents[3]
DEFAULT_DATA_ROOT = REPO_ROOT / "build/tmp/training/printed_digits"
DEFAULT_MANIFEST = DEFAULT_DATA_ROOT / "manifest.jsonl"
DEFAULT_REVIEW_ROOT = DEFAULT_DATA_ROOT / "review"
DEFAULT_EXCLUSIONS = DEFAULT_DATA_ROOT / "timesig_exclusions.json"

TARGET_CLASS_ORDER = ["0", "1", "2", "3", "4", "5", "6", "7", "8", "9", "X"]
LABEL_DIRS = tuple(TARGET_CLASS_ORDER) + ("other", "digit_fragment")
LABEL_DISPLAY_NAMES = {"digit_fragment": "数字残片"}
SPECIAL_DIRS = ("deferred", "excluded_timesig", "excluded_nondigit")
PLACEMENT_DIRS = LABEL_DIRS + SPECIAL_DIRS
MANUAL_MOVE_TARGETS = LABEL_DIRS + ("deferred", "excluded_nondigit")
CONFIRMED_BROWSE_DIRS = LABEL_DIRS + ("excluded_nondigit",)
INBOX_DIR = "inbox"
STATE_DIR = "state"
CONTEXT_DIR = "contexts"
STATIC_DIRS = (STATE_DIR, CONTEXT_DIR)
SUGGESTIONS_FILE = "suggestions.jsonl"
PREFILL_META_FILE = "prefill_meta.json"
TRIAGE_FILE = "triage.jsonl"
MATRIX_BATCH_SIZE = 336
DEFAULT_PREFILL_SOURCES = ("tab", "printed_measure", "multi_rest_count", "tempo")
SOURCE_ORDER = (
    "tab",
    "printed_measure",
    "multi_rest_count",
    "repeat_ending",
    "tuplet",
    "tempo",
)
SOURCE_ORDER_RANK = {s: i for i, s in enumerate(SOURCE_ORDER)}
SOURCE_TAGS = {
    "tab": "tab",
    "printed_measure": "pm",
    "multi_rest_count": "mr",
    "repeat_ending": "re",
    "tuplet": "tu",
    "tempo": "tp",
}
IGNORED_FILES = frozenset({"desktop.ini", "Thumbs.db", ".DS_Store"})
DISPLAY_NAMES = {
    "printed_measure": "小节号 printed_measure",
    "multi_rest_count": "多小节计数 multi_rest_count",
    "repeat_ending": "反复/房号 repeat_ending",
    "tuplet": "三连音邻域 tuplet",
    "tempo": "速度标记 tempo",
    "tab": "TAB 品数/闷音",
}
SOURCE_HINTS = {
    "tab": "0–9 / X；被截断、缺笔的数字字形放数字残片（f）。",
    "printed_measure": "多为 0–9；清晰完整的非数字（#、字母等）放 other；被截断、缺笔的数字放数字残片（f）。",
    "multi_rest_count": "多为大号 0–9；非数字放 other，残缺数字放数字残片（f）。",
    "repeat_ending": "少数是真数字；已批量归 other，从 other 回捞 0–9/X；4x 的 x 按视觉与上下文判断，残缺数字放数字残片（f）。",
    "tuplet": "大多是符头/符干碎片；已批量归 other，回捞明显是 0–9/X 的数字。",
    "tempo": "全库仅 7 个，逐个目检。",
}
PREVIEW_TARGET = 160
PREVIEW_MARGIN = 10


class ReviewError(RuntimeError):
    """工作区配置/扫描错误（fail loud）。"""


def _now_iso() -> str:
    return datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _write_text_atomic(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(text, encoding="utf-8", newline="\n")
    os.replace(tmp, path)


def _write_json(path: Path, payload: Any) -> None:
    _write_text_atomic(
        path, json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
    )


def _write_jsonl(path: Path, rows: list[dict[str, Any]]) -> None:
    text = "".join(json.dumps(r, ensure_ascii=False, sort_keys=True) + "\n" for r in rows)
    _write_text_atomic(path, text)


def _load_json(path: Path, ctx: str) -> dict[str, Any]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ReviewError(f"无法读取 {ctx} {path}: {exc}") from exc
    if not isinstance(data, dict):
        raise ReviewError(f"{ctx} 顶层必须是 object: {path}")
    return data


def load_manifest(path: Path) -> tuple[list[dict[str, Any]], str]:
    """读取候选清单，返回 (records, sha256)。"""
    try:
        raw = path.read_bytes()
    except OSError as exc:
        raise ReviewError(f"无法读取 manifest: {path} ({exc})") from exc
    sha = hashlib.sha256(raw).hexdigest()
    records: list[dict[str, Any]] = []
    seen: set[str] = set()
    for lineno, line in enumerate(raw.decode("utf-8").splitlines(), start=1):
        if not line.strip():
            continue
        try:
            rec = json.loads(line)
        except json.JSONDecodeError as exc:
            raise ReviewError(f"manifest 第 {lineno} 行非 JSON: {path}: {exc}") from exc
        cid = rec.get("candidate_id")
        if not isinstance(cid, str) or not cid:
            raise ReviewError(f"manifest 第 {lineno} 行缺 candidate_id: {path}")
        if cid in seen:
            raise ReviewError(f"manifest 重复 candidate_id: {cid}")
        source = rec.get("source")
        if source not in SOURCE_TAGS:
            raise ReviewError(f"manifest 第 {lineno} 行未知 source={source!r}: {cid}")
        for key in ("export_id", "unit_key", "mask_path"):
            if not isinstance(rec.get(key), str) or not rec[key]:
                raise ReviewError(f"manifest 第 {lineno} 行缺 {key}: {cid}")
        seen.add(cid)
        records.append(rec)
    if not records:
        raise ReviewError(f"manifest 为空: {path}")
    return records, sha


def load_timesig_exclusions(path: Path) -> dict[str, str]:
    """读取 timesig_exclusions.json，返回 candidate_id -> reason。"""
    if not path.is_file():
        raise ReviewError(
            f"拍号排除清单缺失: {path}（先运行 extract.py 生成，或显式传 --exclusions）"
        )
    payload = _load_json(path, "拍号排除清单")
    rows = payload.get("excluded")
    if not isinstance(rows, list):
        raise ReviewError(f"拍号排除清单缺 excluded 列表: {path}")
    out: dict[str, str] = {}
    for row in rows:
        cid = row.get("candidate_id") if isinstance(row, dict) else None
        if not isinstance(cid, str) or not cid:
            raise ReviewError(f"拍号排除清单条目非法: {row!r}")
        if cid in out:
            raise ReviewError(f"拍号排除清单重复 candidate_id: {cid}")
        out[cid] = str(row.get("reason", "timesig"))
    return out


def candidate_filename(rec: dict[str, Any]) -> str:
    """候选 -> 审阅 PNG 文件名；与 source/unit_key/export_id 一一对应。"""
    tag = SOURCE_TAGS[rec["source"]]
    unit = rec["unit_key"].replace("/", "__")
    return f"{tag}__{unit}__{rec['export_id']}.png"


def _selection(
    records: list[dict[str, Any]], sources: list[str], limit_per_source: int | None
) -> list[str]:
    unknown = [s for s in sources if s not in SOURCE_TAGS]
    if unknown:
        raise ReviewError(f"未知 source: {unknown}（允许 {list(SOURCE_ORDER)}）")
    if limit_per_source is not None and limit_per_source < 1:
        raise ReviewError("--limit-per-source 必须 >= 1")
    picked: list[str] = []
    for source in SOURCE_ORDER:
        if source not in sources:
            continue
        pool = sorted(
            (r for r in records if r["source"] == source),
            key=lambda r: (r["unit_key"], r["candidate_id"]),
        )
        if limit_per_source is not None and len(pool) > limit_per_source:
            # 均匀步长抽样，覆盖各单元而不是只取最前面的几个单元
            step = len(pool) / limit_per_source
            pool = [pool[int(i * step)] for i in range(limit_per_source)]
        picked.extend(r["candidate_id"] for r in pool)
    return picked


def _render_preview(mask_path: Path, rec: dict[str, Any], out_path: Path) -> None:
    """把原始二值 mask（255=墨）放大成白底黑墨 PNG，并嵌入候选元数据。"""
    try:
        with Image.open(mask_path) as src:
            mask = src.convert("L")
    except OSError as exc:
        raise ReviewError(f"无法读取 mask {mask_path} ({rec['candidate_id']}): {exc}") from exc
    if mask.size != (int(rec["width"]), int(rec["height"])):
        raise ReviewError(
            f"mask 尺寸与 manifest 不一致: {rec['candidate_id']} png={mask.size} "
            f"manifest={(rec['width'], rec['height'])}"
        )
    ink = mask.point(lambda v: 0 if v >= 128 else 255)  # 黑墨白底，便于在资源管理器预览
    w, h = ink.size
    scale = max(2, min(8, PREVIEW_TARGET // max(w, h)))
    big = ink.resize((w * scale, h * scale), Image.NEAREST)
    canvas = Image.new("L", (big.width + 2 * PREVIEW_MARGIN, big.height + 2 * PREVIEW_MARGIN), 255)
    canvas.paste(big, (PREVIEW_MARGIN, PREVIEW_MARGIN))
    ImageDraw.Draw(canvas).rectangle([0, 0, canvas.width - 1, canvas.height - 1], outline=225)
    info = PngImagePlugin.PngInfo()
    info.add_text("candidate_id", rec["candidate_id"])
    info.add_text("source", rec["source"])
    info.add_text("unit_key", rec["unit_key"])
    out_path.parent.mkdir(parents=True, exist_ok=True)
    tmp = out_path.with_name(out_path.name + ".tmp")
    canvas.save(tmp, format="PNG", optimize=True, pnginfo=info)
    os.replace(tmp, out_path)


def _context_source(manifest_path: Path, rec: dict[str, Any]) -> tuple[Path, list[int], int, int]:
    """读取 manifest 里的上下文裁剪引用并做边界校验。"""
    rel = rec.get("context_path")
    if not isinstance(rel, str) or not rel:
        raise ReviewError(
            f"manifest 记录缺 context_path（请用含上下文的 v2 导出重建）: {rec['candidate_id']}"
        )
    path = manifest_path.parent / rel
    if not path.is_file():
        raise ReviewError(f"上下文裁剪文件缺失: {rec['candidate_id']} -> {path}")
    cbox = rec.get("context_bbox")
    bbox = rec.get("bbox")
    if (
        not isinstance(cbox, list)
        or len(cbox) != 4
        or any(isinstance(v, bool) or not isinstance(v, int) for v in cbox)
        or not isinstance(bbox, list)
        or len(bbox) != 4
    ):
        raise ReviewError(f"context_bbox/bbox 非法: {rec['candidate_id']}")
    x0, y0, x1, y1 = cbox
    if x1 <= x0 or y1 <= y0:
        raise ReviewError(f"context_bbox 非正面积: {rec['candidate_id']} {cbox}")
    if not (x0 <= bbox[0] and y0 <= bbox[1] and x1 >= bbox[2] and y1 >= bbox[3]):
        raise ReviewError(f"context_bbox 未覆盖候选 bbox: {rec['candidate_id']} {cbox} vs {bbox}")
    cw, ch = rec.get("context_width"), rec.get("context_height")
    if cw != x1 - x0 or ch != y1 - y0:
        raise ReviewError(f"context_width/height 与 context_bbox 不符: {rec['candidate_id']}")
    return path, cbox, int(cw), int(ch)


def _render_context_preview(
    context_path: Path, rec: dict[str, Any], out_path: Path, max_side: int = 360
) -> None:
    """把产品导出的灰度上下文裁剪放大，并用红框标出候选 bbox（只用于人工审阅）。"""
    try:
        with Image.open(context_path) as src:
            context = src.convert("L")
    except OSError as exc:
        raise ReviewError(
            f"无法读取上下文裁剪 {context_path} ({rec['candidate_id']}): {exc}"
        ) from exc
    cbox = rec["context_bbox"]
    cw = cbox[2] - cbox[0]
    ch = cbox[3] - cbox[1]
    if context.size != (cw, ch):
        raise ReviewError(
            f"上下文裁剪尺寸不一致: {rec['candidate_id']} png={context.size} manifest={(cw, ch)}"
        )
    bbox = rec["bbox"]
    bx0, by0 = bbox[0] - cbox[0], bbox[1] - cbox[1]
    bx1, by1 = bbox[2] - cbox[0], bbox[3] - cbox[1]
    if not (0 <= bx0 < bx1 <= cw and 0 <= by0 < by1 <= ch):
        raise ReviewError(f"候选 bbox 不在 context_bbox 内: {rec['candidate_id']}")
    scale = max(1, min(4, max_side // max(cw, ch)))
    big = context.resize((cw * scale, ch * scale), Image.NEAREST)
    canvas = big.convert("RGB")
    draw = ImageDraw.Draw(canvas)
    draw.rectangle(
        [bx0 * scale, by0 * scale, bx1 * scale - 1, by1 * scale - 1],
        outline=(210, 35, 35),
        width=max(1, min(3, scale)),
    )
    draw.rectangle([0, 0, canvas.width - 1, canvas.height - 1], outline=(210, 206, 198))
    info = PngImagePlugin.PngInfo()
    info.add_text("candidate_id", rec["candidate_id"])
    info.add_text("source", rec["source"])
    info.add_text("unit_key", rec["unit_key"])
    out_path.parent.mkdir(parents=True, exist_ok=True)
    tmp = out_path.with_name(out_path.name + ".tmp")
    canvas.save(tmp, format="PNG", pnginfo=info)
    os.replace(tmp, out_path)


def _run_render_tasks(tasks: list[tuple[Any, tuple[Any, ...]]]) -> None:
    """并行生成预览（失败即抛出；已写文件在重跑时按幂等跳过）。"""
    if not tasks:
        return
    if len(tasks) < 32:
        for fn, args in tasks:
            fn(*args)
        return
    with concurrent.futures.ThreadPoolExecutor(max_workers=8) as pool:
        futures = [pool.submit(fn, *args) for fn, args in tasks]
        for fut in concurrent.futures.as_completed(futures):
            fut.result()


def _glyph_bits(mask_path: Path) -> int:
    """16x24 保长宽比 letterbox 二值特征（384-bit int），用于轻量 kNN 初始标签建议。"""
    with Image.open(mask_path) as src:
        im = src.convert("L").point(lambda v: 255 if v >= 128 else 0)
    w, h = im.size
    scale = min(16.0 / w, 24.0 / h)
    nw, nh = max(1, round(w * scale)), max(1, round(h * scale))
    small = im.resize((nw, nh), Image.LANCZOS)
    canvas = Image.new("L", (16, 24), 0)
    canvas.paste(small, ((16 - nw) // 2, (24 - nh) // 2))
    bits = 0
    pix = canvas.load()
    for y in range(24):
        for x in range(16):
            if pix[x, y] >= 128:
                bits |= 1 << (y * 16 + x)
    return bits


def load_suggestions(review_root: Path) -> dict[str, dict[str, Any]]:
    """读取 state/suggestions.jsonl；建议不是标签，只有人工通过后才进 label 目录。"""
    path = Path(review_root) / STATE_DIR / SUGGESTIONS_FILE
    if not path.is_file():
        return {}
    out: dict[str, dict[str, Any]] = {}
    for lineno, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
        if not line.strip():
            continue
        try:
            rec = json.loads(line)
        except json.JSONDecodeError as exc:
            raise ReviewError(f"suggestions 第 {lineno} 行非 JSON: {path}: {exc}") from exc
        cid = rec.get("candidate_id")
        label = rec.get("suggested_label")
        if not isinstance(cid, str) or not cid or cid in out:
            raise ReviewError(f"suggestions 第 {lineno} 行 candidate_id 非法或重复: {cid!r}")
        if label not in TARGET_CLASS_ORDER:
            raise ReviewError(f"suggestions 第 {lineno} 行 suggested_label 非法: {label!r}")
        batch_id = rec.get("batch_id")
        if not isinstance(batch_id, str) or not batch_id:
            raise ReviewError(f"suggestions 第 {lineno} 行缺 batch_id: {cid}")
        out[cid] = rec
    return out


def _load_triage(root: Path) -> dict[str, dict[str, Any]]:
    """读取可选的 state/triage.jsonl（图像匹配分；仅用于排序/展示，不是标签）。"""
    path = Path(root) / STATE_DIR / TRIAGE_FILE
    if not path.is_file():
        return {}
    out: dict[str, dict[str, Any]] = {}
    for lineno, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
        if not line.strip():
            continue
        try:
            rec = json.loads(line)
        except json.JSONDecodeError as exc:
            raise ReviewError(f"triage 第 {lineno} 行非 JSON: {path}: {exc}") from exc
        cid = rec.get("candidate_id")
        if not isinstance(cid, str) or not cid:
            raise ReviewError(f"triage 第 {lineno} 行 candidate_id 非法: {cid!r}")
        out[cid] = rec
    return out


def _write_suggestions(review_root: Path, suggestions: dict[str, dict[str, Any]]) -> None:
    rows = sorted(suggestions.values(), key=lambda r: (r["suggested_label"], r["batch_id"], r["candidate_id"]))
    _write_jsonl(Path(review_root) / STATE_DIR / SUGGESTIONS_FILE, rows)


def _suggestions_summary(
    suggestions: dict[str, dict[str, Any]], placements: dict[str, str]
) -> dict[str, Any]:
    pending_by_label = {label: 0 for label in TARGET_CLASS_ORDER}
    batches: dict[str, dict[str, Any]] = {}
    pending = 0
    for cid, rec in suggestions.items():
        label = rec["suggested_label"]
        batch_id = rec["batch_id"]
        batch = batches.setdefault(
            batch_id,
            {
                "batch_id": batch_id,
                "label": label,
                "batch_index": int(rec.get("batch_index", 0)),
                "total": 0,
                "pending": 0,
            },
        )
        batch["total"] += 1
        zone = placements.get(cid)
        if zone is not None and zone.startswith(f"{INBOX_DIR}/"):
            batch["pending"] += 1
            pending_by_label[label] += 1
            pending += 1
    order = {label: i for i, label in enumerate(TARGET_CLASS_ORDER)}
    batch_rows = [
        b for b in batches.values() if b["pending"] > 0
    ]
    batch_rows.sort(key=lambda b: (order[b["label"]], b["batch_index"], b["batch_id"]))
    return {
        "suggestions_total": len(suggestions),
        "pending_suggestions": pending,
        "pending_by_label": pending_by_label,
        "batches": batch_rows,
    }


def prefill_suggestions(
    review_root: Path = DEFAULT_REVIEW_ROOT,
    sources: list[str] | None = None,
    batch_size: int = MATRIX_BATCH_SIZE,
    k: int = 3,
) -> dict[str, Any]:
    """用已确认的 0-9/X 标签做 16x24 Hamming kNN，为未标候选生成“初始标签建议”。

    只写 state/suggestions.jsonl（不经人工确认绝不进 labels / label 目录）。按 label
    分组、每组按 336 个切静态 batch，供矩阵复核：用户把异样项改标或“通过本批”后才确认。
    """
    root = Path(review_root).resolve()
    selected_sources = list(DEFAULT_PREFILL_SOURCES) if sources is None else list(sources)
    unknown = [s for s in selected_sources if s not in SOURCE_TAGS]
    if unknown:
        raise ReviewError(f"未知 source: {unknown}")
    if batch_size < 1:
        raise ReviewError("batch size 必须 >= 1")
    meta, records_by_id, filename_to_cid, selected_ids, exclusions = _load_workspace_context(root)
    scan = scan_review_workspace(root, records_by_id, filename_to_cid, selected_ids, exclusions)
    if scan.errors:
        raise ReviewError("\n".join(scan.errors[:10]))
    manifest_path = Path(meta["manifest_path"])
    seeds: list[tuple[int, str]] = []
    seed_counts = {label: 0 for label in TARGET_CLASS_ORDER}
    for cid, zone in scan.placements.items():
        if zone in TARGET_CLASS_ORDER:
            rec = records_by_id[cid]
            try:
                bits = _glyph_bits(manifest_path.parent / rec["mask_path"])
            except OSError as exc:
                raise ReviewError(f"读取种子 mask 失败: {cid}: {exc}") from exc
            seeds.append((bits, zone))
            seed_counts[zone] += 1
    if not seeds:
        raise ReviewError(
            "还没有已确认的 0-9/X 标签作为种子；先在经典模式或已确认标签里标一些种子"
        )
    eligible: list[str] = []
    for cid, zone in scan.placements.items():
        if not zone.startswith(f"{INBOX_DIR}/"):
            continue
        if records_by_id[cid]["source"] in selected_sources:
            eligible.append(cid)
    eligible.sort(
        key=lambda cid: (
            SOURCE_ORDER_RANK[records_by_id[cid]["source"]],
            records_by_id[cid]["unit_key"],
            cid,
        )
    )
    grouped: dict[str, list[tuple[str, int]]] = {label: [] for label in TARGET_CLASS_ORDER}
    for cid in eligible:
        rec = records_by_id[cid]
        bits = _glyph_bits(manifest_path.parent / rec["mask_path"])
        nearest = sorted((((bits ^ sb).bit_count(), label) for sb, label in seeds))[:k]
        votes: dict[str, float] = {}
        best_dist: dict[str, int] = {}
        for dist, label in nearest:
            votes[label] = votes.get(label, 0.0) + 1.0 / (dist + 1.0)
            if label not in best_dist or dist < best_dist[label]:
                best_dist[label] = dist
        pred = max(
            votes,
            key=lambda label: (votes[label], -best_dist.get(label, 10**9), -TARGET_CLASS_ORDER.index(label)),
        )
        grouped[pred].append((cid, nearest[0][0]))
    suggestions: list[dict[str, Any]] = []
    batch_rows: list[dict[str, Any]] = []
    for label in TARGET_CLASS_ORDER:
        items = grouped[label]
        for start in range(0, len(items), batch_size):
            batch_index = start // batch_size + 1
            batch_id = f"{label}-b{batch_index:02d}"
            chunk = items[start : start + batch_size]
            batch_rows.append(
                {
                    "batch_id": batch_id,
                    "label": label,
                    "batch_index": batch_index,
                    "total": len(chunk),
                    "pending": len(chunk),
                }
            )
            for cid, nearest_dist in chunk:
                suggestions.append(
                    {
                        "candidate_id": cid,
                        "suggested_label": label,
                        "batch_id": batch_id,
                        "batch_index": batch_index,
                        "nearest_distance": nearest_dist,
                        "k": k,
                        "method": "knn_16x24_letterbox_hamming",
                        "seed_manifest_sha256": meta["manifest_sha256"],
                    }
                )
    _write_suggestions(root, {r["candidate_id"]: r for r in suggestions})
    _write_json(
        root / STATE_DIR / PREFILL_META_FILE,
        {
            "created_at": _now_iso(),
            "manifest_sha256": meta["manifest_sha256"],
            "method": "knn_16x24_letterbox_hamming",
            "k": k,
            "batch_size": batch_size,
            "sources": selected_sources,
            "seed_counts": seed_counts,
            "total_suggestions": len(suggestions),
            "batches": batch_rows,
        },
    )
    return {
        "review_root": str(root),
        "seeds": len(seeds),
        "seed_counts": seed_counts,
        "sources": selected_sources,
        "suggested": len(suggestions),
        "by_label": {label: len(grouped[label]) for label in TARGET_CLASS_ORDER},
        "batches": len(batch_rows),
    }


def _read_workspace_meta(root: Path) -> dict[str, Any] | None:
    meta_path = root / "workspace.json"
    if not meta_path.is_file():
        return None
    meta = _load_json(meta_path, "workspace.json")
    if meta.get("kind") != "printed_digits_review_workspace":
        raise ReviewError(f"workspace.json kind 不符: {meta_path}")
    if meta.get("schema_version") != WORKSPACE_SCHEMA_VERSION:
        raise ReviewError(f"workspace.json schema_version 不符: {meta_path}")
    return meta


def _review_guide(meta: dict[str, Any]) -> str:
    total = meta["counts"]["total"]
    by_source = meta["counts"]["by_source"]
    source_lines = "\n".join(
        f"- inbox/{s}/：{by_source.get(s, 0)} 个（{DISPLAY_NAMES[s]}）" for s in SOURCE_ORDER
    )
    return rf"""# 印刷数字候选清洗工作区（{total} 个候选）

> 这是 build/tmp/training/printed_digits/review/ 下的生成工作区（git 忽略）。
> 候选来自 manifest sha256 {meta['manifest_sha256']}，来源：{', '.join(meta['sources'])}。

## 推荐工作流：初始标签建议 → 同标签矩阵复核

1. 先有几条已确认的 0-9/X 标签作种子（经典模式 / 文件夹拖拽均可）。
2. 生成初始标签建议（只写 state/suggestions.jsonl，不是标签）：

       .\.venv\Scripts\python.exe -X utf8 -m tools.training.printed_digits.review prefill

   默认用已确认的 0-9/X 做 16×24 字形 Hamming kNN，只为 tab / printed_measure /
   multi_rest_count / tempo 的未标候选给出初始标签；按标签分组、每 336 个切一个静态批次。
3. 运行 serve 打开 http://127.0.0.1:8765/ → “待复核”页：选标签 → 选批次，矩阵一次显示
   最多 336 个“初始标签相同”的小图。**点异常小图 → 改成正确标签；其余保持初始标签；
   最后点“通过本批”**，通过项才写入 0–9/X 标签。
4. “已确认”页按同样矩阵展示人工已确认项，可继续点异常改标。
   已确认项包括 0–9、X、other 与数字残片（digit_fragment）。
   不再设 uncertain 分区：每个候选最终都必须落到 0–9 / X / other / digit_fragment 之一；
   一时判断不了可先放 deferred（不是标签），但最终要定。
5. `repeat_ending` + `tuplet` 已按 owner 决定合组批量归 `other`（2026-12-30）；要回捞真数字时进
   “已确认 → other”（前 12 个是原有 other，之后依次是 repeat_ending 1,702、tuplet 25,040），
   点开改标到 0–9/X 即离开 other。想逐张看大图+上下文时用 /classic 逐张模式。

## 矩阵页键盘快捷键

- 方向键：移动选中框（↑/↓ 跳一行，←/→ 一列）；Home / End 跳到页首 / 页尾。
- 0–9、X、o(other)、f(数字残片 digit_fragment)、d(deferred)：直接归类选中项（等价于点开改标）；
  成功后选中框自动落到下一项。
- Enter / 空格：打开选中项的大图+上下文；大图打开时方向键切换候选，PageUp/PageDown
  翻页并保持大图。
- PageUp / PageDown 或 [ / ]：已确认页翻页；待复核页翻当前标签下的批次。
- Esc：关闭大图。鼠标点选小图仍会打开大图并把选中框移到该项。

## 简单用法：拖图片

打开本文件夹，把图片从 inbox/<source>/ **移动（拖动/剪切粘贴）** 到左侧对应文件夹：

| 文件夹 | 含义 |
|---|---|
| 0 … 9 | 清晰的单个数字字形（训练正类） |
| X | TAB 闷音 x / X（训练正类，绝不进 other） |
| other | 清晰、完整、确定不是 0–9/X 的候选（如 # 升号、字母、完整非数字符号）；当前另含按 owner 决定批量归入的 repeat_ending/tuplet（26,742 条，待人工回捞真数字） |
| digit_fragment | 数字残片：被截断、缺笔、只剩一部分的数字字形；不是完整单字或闷音，不进 0–9/X 正类，也不进 other 负样本 |
| deferred | 暂不处理/整源搁置（不是标签，可之后拖回或直接拖进标签夹） |
| excluded_timesig | 拍号排除（已自动放好，**不要改**；既不进 0–9/X 也不进 other） |
| excluded_nondigit | 非数字排除（字母 o、五线内采样的符号碎片、owner 指示剔除的极细 1 残片等；既不进 0–9/X 也不进 other，不进负样本） |

**不要复制图片**（同一候选出现在两个文件夹会被 sync 报错拦下）；**不要删除图片**
（确实不要了请移到 deferred/ 或 excluded_nondigit/）。移动错了直接再拖到正确文件夹即可。

各来源的待审阅数量（来源只是元数据，不影响标签空间）：

{source_lines}

提示：`repeat_ending` / `tuplet` 已按 owner 决定合组归 `other`（26,742 条）；回捞真数字去“已确认 → other”，改标后自动离开 other。

判断字形时看 contexts/<同名>.png：这是产品导出的上下文裁剪（含谱线与邻字，红框=候选），
只读生成、不随候选移动，也不参与同步；键盘审阅页会自动并排显示。contexts/ 不要手动改。

## 键盘审阅页（更快；同样只是移动这些文件）

    .\.venv\Scripts\python.exe -X utf8 -m tools.training.printed_digits.review serve --port 8765

浏览器打开 http://127.0.0.1:8765 ：默认是矩阵复核页；逐张模式在 http://127.0.0.1:8765/classic
（按 0–9、x、o(other)、f(数字残片)、d(deferred) 移动当前图片，Backspace 撤销上一步）。
两种方式可随时混用；矩阵复核后自动同步标签快照。

## 保存标签与查看进度

    # 扫描文件夹 -> 写 state/labels.jsonl、state/summary.md、state/progress.json
    .\.venv\Scripts\python.exe -X utf8 -m tools.training.printed_digits.review sync

    # 只看当前进度（不写文件）
    .\.venv\Scripts\python.exe -X utf8 -m tools.training.printed_digits.review status

state/labels.jsonl 每行：candidate_id、label（0-9/X/other/digit_fragment）、source、
source_group、unit_key、review_stage=first_pass、review_status=unverified_second_review、
review_method=folder_location、recorded_at，并固定 manifest_sha256 / product_commit /
product_exe_sha256 / export_schema_version / mask_sha256（候选 ID 不是重提取安全的，
标签必须绑定 manifest 与产品版本）。拍号排除与 deferred 分列在
state/exclusions.jsonl / state/deferred.jsonl，不进 labels。

## 标签口径（按仓库 AGENTS.md / PREREG 预置，先按此执行）

- 0–9：单个、完整、可辨认的数字字形；不要把一个连通域里的多位数字（如 “84”）拆开标。
- X：清晰的独立 x/X（TAB 闷音）。来源只是元数据，不要在表里按来源拆类别。
- other：形状完整、确定不是 0–9/X 且确实进入候选分类域的符号（# 升号、字母等）。
  仅靠上下文 / 几何才能排除的碎片（符头、符干、谱线等）归 excluded_nondigit / 候选层排除，不塞进 other；
  被截断、缺笔的数字字形归 digit_fragment；
  **例外（owner 2026-12-30 决定）**：repeat_ending + tuplet 整组先批量归 other，后续人工回捞真数字。
- digit_fragment（数字残片）：被截断、缺笔、只剩一部分的数字字形；不是完整单字或闷音，
  不进主训练与主指标，也不进 other 负样本。**不再设 uncertain 分区；人类复核时给每个候选确定标签**
  （一时无法判断可暂放 deferred，但最终须落到确定标签）。
- excluded_timesig：拍号区域候选由 timesig_exclusions.json 预置，既不标 0–9/X 也不标 other。
- excluded_nondigit：非数字样本排除（英文单词里的字母 o、五线内采样的符号碎片、owner 指示剔除的极细 1 残片等），
  由 owner 指示批量移入；不计标签、不进正类也不进 other 负样本；明细见
  state/nondigit_exclusions.json。
- deferred：暂缓；不计标签，status 单列；最终仍须归类。

## 重新生成 / 扩展

prepare 是幂等的：已在任意标签/暂缓/排除/inbox 文件夹里的图片不会被重置。
换来源组合或抽样请用新的 --out 目录。默认会创建全部 6 个来源的图片。
"""


def _ensure_dirs(root: Path, sources: list[str]) -> None:
    for name in PLACEMENT_DIRS:
        (root / name).mkdir(parents=True, exist_ok=True)
    for source in sources:
        (root / INBOX_DIR / source).mkdir(parents=True, exist_ok=True)
    (root / STATE_DIR).mkdir(parents=True, exist_ok=True)
    (root / CONTEXT_DIR).mkdir(parents=True, exist_ok=True)


def _scan_existing_filenames(root: Path) -> set[str]:
    """prepare 幂等用：收集工作区现有候选文件名（忽略 state/ 与系统文件）。"""
    existing: set[str] = set()
    for dirpath, dirnames, filenames in os.walk(root):
        rel = Path(dirpath).relative_to(root)
        if rel.parts and rel.parts[0] in STATIC_DIRS:
            dirnames[:] = []
            continue
        if not rel.parts:
            dirnames[:] = [d for d in dirnames if d not in STATIC_DIRS]
        for name in filenames:
            if name in IGNORED_FILES or not name.lower().endswith(".png"):
                continue
            existing.add(name)
    return existing


def prepare_workspace(
    manifest_path: Path = DEFAULT_MANIFEST,
    review_root: Path = DEFAULT_REVIEW_ROOT,
    exclusions_path: Path = DEFAULT_EXCLUSIONS,
    sources: list[str] | None = None,
    limit_per_source: int | None = None,
) -> dict[str, Any]:
    """生成/续建审阅工作区；已在工作区任何位置的候选不会被重置或复制。"""
    manifest_path = Path(manifest_path).resolve()
    review_root = Path(review_root).resolve()
    exclusions_path = Path(exclusions_path).resolve()
    selected_sources = list(SOURCE_ORDER) if sources is None else list(sources)
    records, manifest_sha = load_manifest(manifest_path)
    exclusions = load_timesig_exclusions(exclusions_path)
    selected_ids = _selection(records, selected_sources, limit_per_source)
    if not selected_ids:
        raise ReviewError("所选来源没有任何候选，无法生成工作区")
    by_id = {r["candidate_id"]: r for r in records}
    unknown_excl = sorted(set(exclusions) - set(by_id))
    if unknown_excl:
        raise ReviewError(f"拍号排除清单含 manifest 中不存在的候选: {unknown_excl[:5]}")

    meta = _read_workspace_meta(review_root)
    if meta is not None:
        if meta.get("manifest_sha256") != manifest_sha:
            raise ReviewError(
                "review 工作区绑定的 manifest 与当前不一致；请换一个 --out 目录重新 prepare"
            )
        if meta.get("sources") != selected_sources or meta.get(
            "limit_per_source"
        ) != limit_per_source:
            raise ReviewError(
                "review 工作区已用不同来源/抽样参数生成；如需变更请换一个 --out 目录"
            )
        if meta.get("candidate_ids") != selected_ids:
            raise ReviewError("review 工作区候选选集与当前计算不一致；请换一个 --out 目录")

    _ensure_dirs(review_root, selected_sources)
    existing = _scan_existing_filenames(review_root)

    created = 0
    skipped = 0
    contexts_created = 0
    by_zone: dict[str, int] = {}
    tasks: list[tuple[Any, tuple[Any, ...]]] = []
    for cid in selected_ids:
        rec = by_id[cid]
        fname = candidate_filename(rec)
        if fname in existing:
            skipped += 1
        else:
            zone = "excluded_timesig" if cid in exclusions else f"{INBOX_DIR}/{rec['source']}"
            out_path = review_root / zone / fname
            mask_path = manifest_path.parent / rec["mask_path"]
            tasks.append((_render_preview, (mask_path, rec, out_path)))
            created += 1
            by_zone[zone] = by_zone.get(zone, 0) + 1
        context_src, _cbox, _cw, _ch = _context_source(manifest_path, rec)
        context_out = review_root / CONTEXT_DIR / fname
        if not context_out.is_file():
            tasks.append((_render_context_preview, (context_src, rec, context_out)))
            contexts_created += 1
    _run_render_tasks(tasks)

    counts: dict[str, Any] = {
        "total": len(selected_ids),
        "by_source": {
            s: sum(1 for cid in selected_ids if by_id[cid]["source"] == s)
            for s in selected_sources
        },
        "excluded_timesig": sum(1 for cid in selected_ids if cid in exclusions),
    }
    meta = {
        "schema_version": WORKSPACE_SCHEMA_VERSION,
        "kind": "printed_digits_review_workspace",
        "review_version": REVIEW_VERSION,
        "manifest_path": str(manifest_path),
        "manifest_sha256": manifest_sha,
        "exclusions_path": str(exclusions_path),
        "exclusions_sha256": _sha256_file(exclusions_path),
        "sources": selected_sources,
        "limit_per_source": limit_per_source,
        "candidate_ids": selected_ids,
        "counts": counts,
        "created_at": _now_iso(),
    }
    _write_json(review_root / "workspace.json", meta)
    _write_text_atomic(review_root / "README.md", _review_guide(meta))
    return {
        "review_root": str(review_root),
        "total": len(selected_ids),
        "created": created,
        "contexts_created": contexts_created,
        "already_present": skipped,
        "created_by_zone": dict(sorted(by_zone.items())),
        "by_source": counts["by_source"],
        "excluded_timesig": counts["excluded_timesig"],
    }


@dataclass
class ScanResult:
    placements: dict[str, str] = field(default_factory=dict)
    paths: dict[str, str] = field(default_factory=dict)
    errors: list[str] = field(default_factory=list)
    renamed: list[dict[str, str]] = field(default_factory=list)


def scan_review_workspace(
    root: Path,
    records_by_id: dict[str, dict[str, Any]],
    filename_to_cid: dict[str, str],
    selected_ids: set[str],
    exclusions: dict[str, str],
) -> ScanResult:
    """扫描工作区所有候选图片位置；未知/重复/缺失/越界都记入 errors。

    路径全程用字符串/相对 POSIX 路径，避免为 59k 个文件逐个构造 Path 对象
    （全量扫描从 ~2.6s 降到 ~0.3s，服务启动与刷新都受益）。
    """
    result = ScanResult()
    if not root.is_dir():
        result.errors.append(f"review 工作区不存在: {root}")
        return result
    root_str = os.fspath(root)
    for dirpath, dirnames, filenames in os.walk(root_str):
        rel_dir = os.path.relpath(dirpath, root_str)
        rel_dir_posix = "" if rel_dir == "." else rel_dir.replace(os.sep, "/")
        parts_dir = rel_dir_posix.split("/") if rel_dir_posix else []
        if parts_dir and parts_dir[0] in STATIC_DIRS:
            dirnames[:] = []
            continue
        if not parts_dir:
            dirnames[:] = [d for d in dirnames if d not in STATIC_DIRS]
        for name in filenames:
            if name in IGNORED_FILES:
                continue
            rel_posix = f"{rel_dir_posix}/{name}" if rel_dir_posix else name
            parts = rel_posix.split("/")
            if len(parts) == 1:
                if name in ("README.md", "workspace.json") or name.startswith("."):
                    continue
                result.errors.append(f"review 根目录出现未知文件: {rel_posix}")
                continue
            zone = parts[0]
            if zone in PLACEMENT_DIRS:
                if len(parts) != 2:
                    result.errors.append(f"候选文件不得放进子目录: {rel_posix}")
                    continue
                zone_key = zone
            elif zone == INBOX_DIR:
                if len(parts) != 3:
                    result.errors.append(f"inbox 结构应为 inbox/<source>/<file>: {rel_posix}")
                    continue
                if parts[1] not in SOURCE_TAGS:
                    result.errors.append(f"inbox 下未知来源目录: {rel_posix}")
                    continue
                zone_key = f"{INBOX_DIR}/{parts[1]}"
            else:
                result.errors.append(f"未知审阅目录: {rel_posix}")
                continue
            if os.path.splitext(name)[1].lower() != ".png":
                result.errors.append(f"审阅目录出现非 PNG 文件: {rel_posix}")
                continue
            cid = filename_to_cid.get(name)
            if cid is None:
                # 文件名被改过时，退回读取 PNG 内嵌元数据
                try:
                    with Image.open(os.path.join(dirpath, name)) as im:
                        cid = im.info.get("candidate_id")
                except OSError as exc:
                    result.errors.append(f"无法读取未知图片 {rel_posix}: {exc}")
                    continue
                if not isinstance(cid, str) or cid not in records_by_id:
                    result.errors.append(
                        f"未知图片（文件名和 PNG 元数据都匹配不到候选项）: {rel_posix}"
                    )
                    continue
                result.renamed.append({"candidate_id": cid, "path": rel_posix})
            if cid not in selected_ids:
                result.errors.append(f"候选不属于当前工作区选集: {cid} ({rel_posix})")
                continue
            if cid in result.placements:
                result.errors.append(
                    f"同一候选出现多份（移动时请勿复制）: {cid} -> "
                    f"{result.placements[cid]} 与 {rel_posix}"
                )
                continue
            result.placements[cid] = zone_key
            result.paths[cid] = rel_posix
    for cid in sorted(selected_ids - set(result.placements)):
        result.errors.append(f"候选图片缺失（不要删除；暂不处理请移到 deferred/）: {cid}")
    for cid, zone_key in sorted(result.placements.items()):
        if cid in exclusions and zone_key != "excluded_timesig":
            result.errors.append(
                f"拍号排除候选必须留在 excluded_timesig/: {cid} 当前在 {zone_key}"
            )
        if cid not in exclusions and zone_key == "excluded_timesig":
            result.errors.append(f"非拍号候选不应放入 excluded_timesig/: {cid}")
    return result


def _load_workspace_context(
    review_root: Path,
) -> tuple[dict[str, Any], dict[str, dict[str, Any]], dict[str, str], set[str], dict[str, str]]:
    root = Path(review_root).resolve()
    meta = _read_workspace_meta(root)
    if meta is None:
        raise ReviewError(f"不是已生成的 review 工作区（缺 workspace.json）: {root}")
    manifest_path = Path(meta.get("manifest_path", ""))
    if not manifest_path.is_file():
        raise ReviewError(f"workspace 绑定的 manifest 不存在: {manifest_path}")
    records, manifest_sha = load_manifest(manifest_path)
    if manifest_sha != meta.get("manifest_sha256"):
        raise ReviewError("manifest 已被修改，与 workspace.json 记录的 sha256 不一致")
    exclusions_path = Path(meta.get("exclusions_path", ""))
    if not exclusions_path.is_file():
        exclusions_path = manifest_path.parent / "timesig_exclusions.json"
    exclusions = load_timesig_exclusions(exclusions_path)
    if meta.get("exclusions_sha256") and _sha256_file(exclusions_path) != meta["exclusions_sha256"]:
        raise ReviewError("timesig_exclusions.json 已被修改，与 workspace.json 记录不一致")
    records_by_id = {r["candidate_id"]: r for r in records}
    filename_to_cid = {candidate_filename(r): r["candidate_id"] for r in records}
    selected_ids = set(meta.get("candidate_ids", []))
    if not selected_ids:
        raise ReviewError(f"workspace.json 缺 candidate_ids: {root}")
    unknown = sorted(selected_ids - set(records_by_id))
    if unknown:
        raise ReviewError(f"workspace 选择了 manifest 中不存在的候选: {unknown[:5]}")
    return meta, records_by_id, filename_to_cid, selected_ids, exclusions


def _summarize_scan(
    meta: dict[str, Any],
    records_by_id: dict[str, dict[str, Any]],
    selected_ids: set[str],
    placements: dict[str, str],
) -> dict[str, Any]:
    zone_counts: dict[str, int] = {name: 0 for name in PLACEMENT_DIRS}
    for source in SOURCE_ORDER:
        zone_counts[f"{INBOX_DIR}/{source}"] = 0
    by_source: dict[str, dict[str, int]] = {}
    for source in meta["sources"]:
        by_source[source] = {
            "total": 0,
            "positive": 0,
            "X": 0,
            "other": 0,
            "digit_fragment": 0,
            "deferred": 0,
            "excluded": 0,
            "excluded_nondigit": 0,
            "unlabeled": 0,
        }
    per_unit: dict[str, dict[str, int]] = {}
    for cid in selected_ids:
        rec = records_by_id[cid]
        zone = placements.get(cid, f"{INBOX_DIR}/{rec['source']}")
        zone_counts[zone] = zone_counts.get(zone, 0) + 1
        row = by_source[rec["source"]]
        row["total"] += 1
        if zone in TARGET_CLASS_ORDER and zone != "X":
            row["positive"] += 1
        elif zone == "X":
            row["X"] += 1
        elif zone == "other":
            row["other"] += 1
        elif zone == "digit_fragment":
            row["digit_fragment"] += 1
        elif zone == "deferred":
            row["deferred"] += 1
        elif zone == "excluded_timesig":
            row["excluded"] += 1
        elif zone == "excluded_nondigit":
            row["excluded_nondigit"] += 1
        elif zone.startswith(f"{INBOX_DIR}/"):
            row["unlabeled"] += 1
        else:
            raise ReviewError(f"未处理的 placement zone={zone!r} ({cid})")
        unit_key = rec["unit_key"]
        unit_row = per_unit.setdefault(
            unit_key,
            {
                "total": 0,
                "unlabeled": 0,
                "deferred": 0,
                "excluded": 0,
                "excluded_nondigit": 0,
            },
        )
        unit_row["total"] += 1
        if zone.startswith(f"{INBOX_DIR}/"):
            unit_row["unlabeled"] += 1
        elif zone == "deferred":
            unit_row["deferred"] += 1
        elif zone == "excluded_timesig":
            unit_row["excluded"] += 1
        elif zone == "excluded_nondigit":
            unit_row["excluded_nondigit"] += 1
    label_counts = {label: zone_counts.get(label, 0) for label in LABEL_DIRS}
    total = len(selected_ids)
    reviewed = sum(label_counts.values())
    deferred = zone_counts.get("deferred", 0)
    excluded = zone_counts.get("excluded_timesig", 0)
    excluded_nondigit = zone_counts.get("excluded_nondigit", 0)
    unlabeled = sum(zone_counts.get(f"{INBOX_DIR}/{s}", 0) for s in SOURCE_ORDER)
    positive = sum(label_counts[c] for c in TARGET_CLASS_ORDER)
    return {
        "total": total,
        "reviewed": reviewed,
        "positive": positive,
        "label_counts": label_counts,
        "zone_counts": {k: v for k, v in sorted(zone_counts.items())},
        "deferred": deferred,
        "excluded_timesig": excluded,
        "excluded_nondigit": excluded_nondigit,
        "unlabeled": unlabeled,
        "by_source": by_source,
        "per_unit": {k: per_unit[k] for k in sorted(per_unit)},
        "remaining_total": unlabeled + deferred,
    }

def _scan_bucket(zone: str) -> str:
    if zone in TARGET_CLASS_ORDER:
        return "X" if zone == "X" else "positive"
    if zone in ("other", "digit_fragment", "deferred"):
        return zone
    if zone == "excluded_timesig":
        return "excluded"
    if zone == "excluded_nondigit":
        return "excluded_nondigit"
    if zone.startswith(f"{INBOX_DIR}/"):
        return "unlabeled"
    raise ReviewError(f"未处理的 placement zone={zone!r}")


def _apply_scan_cache_delta(
    summary: dict[str, Any], source: str, unit_key: str, zone: str, sign: int
) -> None:
    """把一次移动对 overview 计数的影响 O(1) 增量写进缓存。"""
    zone_counts = summary["zone_counts"]
    zone_counts[zone] = zone_counts.get(zone, 0) + sign
    bucket = _scan_bucket(zone)
    row = summary["by_source"].get(source)
    if row is not None:
        row[bucket] = row.get(bucket, 0) + sign
    unit_row = summary["per_unit"].get(unit_key)
    if unit_row is not None and bucket in (
        "unlabeled",
        "deferred",
        "excluded",
        "excluded_nondigit",
    ):
        unit_row[bucket] += sign


def _refresh_scan_cache_totals(summary: dict[str, Any]) -> None:
    zone_counts = summary["zone_counts"]
    label_counts = summary["label_counts"]
    for label in LABEL_DIRS:
        label_counts[label] = zone_counts.get(label, 0)
    summary["reviewed"] = sum(label_counts.values())
    summary["positive"] = sum(label_counts[c] for c in TARGET_CLASS_ORDER)
    summary["deferred"] = zone_counts.get("deferred", 0)
    summary["excluded_timesig"] = zone_counts.get("excluded_timesig", 0)
    summary["excluded_nondigit"] = zone_counts.get("excluded_nondigit", 0)
    summary["unlabeled"] = sum(zone_counts.get(f"{INBOX_DIR}/{s}", 0) for s in SOURCE_ORDER)
    summary["remaining_total"] = summary["unlabeled"] + summary["deferred"]


def _label_rows(
    records_by_id: dict[str, dict[str, Any]],
    placements: dict[str, str],
    exclusions: dict[str, str],
    recorded_at: str,
    manifest_sha256: str,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], list[dict[str, Any]]]:
    labels: list[dict[str, Any]] = []
    excluded_rows: list[dict[str, Any]] = []
    deferred_rows: list[dict[str, Any]] = []
    for cid in sorted(placements):
        rec = records_by_id[cid]
        zone = placements[cid]
        base = {
            "candidate_id": cid,
            "source": rec["source"],
            "source_group": rec.get("source_group", "non_tab"),
            "unit_key": rec["unit_key"],
        }
        if zone in LABEL_DIRS:
            labels.append(
                {
                    **base,
                    "label": zone,
                    "review_stage": "first_pass",
                    "review_status": "unverified_second_review",
                    "review_method": "folder_location",
                    "recorded_at": recorded_at,
                    "manifest_sha256": manifest_sha256,
                    "product_commit": rec.get("product_commit"),
                    "product_exe_sha256": rec.get("product_exe_sha256"),
                    "export_schema_version": rec.get("export_schema_version"),
                    "mask_sha256": rec.get("mask_sha256"),
                }
            )
        elif zone == "excluded_timesig":
            excluded_rows.append(
                {**base, "status": "excluded_timesig", "reason": exclusions.get(cid, "timesig")}
            )
        elif zone == "excluded_nondigit":
            excluded_rows.append(
                {**base, "status": "excluded_nondigit", "reason": "nondigit_exclusion"}
            )
        elif zone == "deferred":
            deferred_rows.append({**base, "status": "deferred"})
        elif zone.startswith(f"{INBOX_DIR}/"):
            continue
        else:
            raise ReviewError(f"无法记录未知位置: {cid} -> {zone}")
    return labels, excluded_rows, deferred_rows


def _summary_md(summary: dict[str, Any], meta: dict[str, Any], generated_at: str) -> str:
    lc = summary["label_counts"]
    lines = [
        "# Printed Digits 清洗进度",
        "",
        f"- 生成时间：{generated_at}",
        f"- manifest：{meta.get('manifest_path', '')}",
        f"- 总候选：**{summary['total']}**；已标注（含 other/数字残片）：**{summary['reviewed']}**；"
        f"正类 0–9+X：**{summary['positive']}**；deferred：**{summary['deferred']}**；"
        f"拍号排除：**{summary['excluded_timesig']}**；非数字剔除：**{summary['excluded_nondigit']}**；"
        f"未审阅：**{summary['unlabeled']}**。",
        "",
        "## 标签分布",
        "",
        "| label | 数量 |",
        "|---|---:|",
    ]
    for label in LABEL_DIRS:
        shown = f"{label}（{LABEL_DISPLAY_NAMES[label]}）" if label in LABEL_DISPLAY_NAMES else label
        lines.append(f"| {shown} | {lc[label]} |")
    lines += [
        "",
        "## 按来源进度",
        "",
        "| source | total | 未审阅 | 0–9 | X | other | 数字残片 | deferred | 拍号排除 | 非数字剔除 |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for source in meta["sources"]:
        row = summary["by_source"][source]
        lines.append(
            f"| {source} | {row['total']} | {row['unlabeled']} | {row['positive']} | {row['X']} | "
            f"{row['other']} | {row['digit_fragment']} | {row['deferred']} | {row['excluded']} | "
            f"{row['excluded_nondigit']} |"
        )
    lines += [
        "",
        "## 逐单元剩余（按未审阅数降序，前 40）",
        "",
        "| unit_key | total | 未审阅 | deferred | 拍号排除 | 非数字剔除 |",
        "|---|---:|---:|---:|---:|---:|",
    ]
    units = sorted(summary["per_unit"].items(), key=lambda kv: (-kv[1]["unlabeled"], kv[0]))
    for unit_key, row in units[:40]:
        if row["unlabeled"] == 0 and row["total"] > 0:
            continue
        lines.append(
            f"| {unit_key} | {row['total']} | {row['unlabeled']} | {row['deferred']} | "
            f"{row['excluded']} | {row['excluded_nondigit']} |"
        )
    if summary["unlabeled"] == 0 and summary["deferred"] == 0:
        lines += ["", "全部候选均已处理（无未审阅/暂缓）。"]
    lines.append("")
    return "\n".join(lines)


def _append_history(path: Path, events: list[dict[str, Any]]) -> None:
    if not events:
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8", newline="\n") as fh:
        for event in events:
            fh.write(json.dumps(event, ensure_ascii=False, sort_keys=True) + "\n")


def sync_workspace(
    review_root: Path = DEFAULT_REVIEW_ROOT,
    *,
    dry_run: bool = False,
    labels_out: Path | None = None,
) -> dict[str, Any]:
    """扫描文件夹位置并写标签快照；有冲突/未知/缺失时 fail loud（不写快照）。"""
    root = Path(review_root).resolve()
    meta, records_by_id, filename_to_cid, selected_ids, exclusions = _load_workspace_context(root)
    scan = scan_review_workspace(root, records_by_id, filename_to_cid, selected_ids, exclusions)
    if scan.errors:
        return {"ok": False, "errors": scan.errors, "review_root": str(root)}
    timestamp = _now_iso()
    summary = _summarize_scan(meta, records_by_id, selected_ids, scan.placements)
    suggestions = load_suggestions(root)
    summary.update(_suggestions_summary(suggestions, scan.placements))
    summary.update(
        {
            "ok": True,
            "review_root": str(root),
            "generated_at": timestamp,
            "renamed_files": scan.renamed,
            "dry_run": dry_run,
        }
    )
    if dry_run:
        return summary

    state = root / STATE_DIR
    prev_placements: dict[str, str] = {}
    prev_path = state / "placements.json"
    if prev_path.is_file():
        prev = _load_json(prev_path, "placements.json")
        prev_map = prev.get("placements", {})
        if isinstance(prev_map, dict):
            prev_placements = {str(k): str(v) for k, v in prev_map.items()}
    events: list[dict[str, Any]] = []
    for cid in sorted(set(prev_placements) | set(scan.placements)):
        old = prev_placements.get(cid)
        new = scan.placements.get(cid)
        if old != new:
            events.append(
                {
                    "recorded_at": timestamp,
                    "candidate_id": cid,
                    "source": records_by_id[cid]["source"],
                    "from": old,
                    "to": new,
                }
            )
    labels, excluded_rows, deferred_rows = _label_rows(
        records_by_id, scan.placements, exclusions, timestamp, meta["manifest_sha256"]
    )
    _write_jsonl(state / "labels.jsonl", labels)
    _write_jsonl(state / "exclusions.jsonl", excluded_rows)
    _write_jsonl(state / "deferred.jsonl", deferred_rows)
    _write_json(
        state / "progress.json",
        {
            "generated_at": timestamp,
            "manifest_sha256": meta["manifest_sha256"],
            "summary": summary,
        },
    )
    _write_json(
        state / "placements.json",
        {"generated_at": timestamp, "placements": dict(sorted(scan.placements.items()))},
    )
    _append_history(state / "sync_history.jsonl", events)
    _write_text_atomic(state / "summary.md", _summary_md(summary, meta, timestamp))
    if labels_out is not None:
        out_path = Path(labels_out)
        _write_jsonl(out_path, labels)
        summary["labels_out"] = str(out_path.resolve())
    return summary


def _print_summary(summary: dict[str, Any], *, compact: bool = False) -> None:
    if not summary.get("ok"):
        print("扫描失败，未写任何快照：", file=sys.stderr)
        for err in summary.get("errors", []):
            print(f"  - {err}", file=sys.stderr)
        return
    lc = summary["label_counts"]
    print(
        f"总候选 {summary['total']} | 已标注 {summary['reviewed']} | 正类(0-9+X) "
        f"{summary['positive']} | deferred {summary['deferred']} | 排除 "
        f"{summary['excluded_timesig']} | 非数字剔除 {summary['excluded_nondigit']} | "
        f"未审阅 {summary['unlabeled']}"
    )
    print("标签：" + " ".join(f"{k}={lc[k]}" for k in LABEL_DIRS))
    if summary.get("pending_suggestions"):
        pending = summary["pending_by_label"]
        print(
            f"待复核初始标签建议：{summary['pending_suggestions']}（"
            + " ".join(f"{k}={pending[k]}" for k in TARGET_CLASS_ORDER if pending[k])
            + f"；{len(summary.get('batches', []))} 个未完成批次）"
        )
    if not compact:
        print("按来源：")
        for source, row in summary["by_source"].items():
            print(
                f"  {source:<18} total={row['total']:>6} 未审阅={row['unlabeled']:>6} "
                f"正类={row['positive']:>5} X={row['X']:>3} other={row['other']:>4} "
                f"数字残片={row['digit_fragment']:>4} deferred={row['deferred']:>4} "
                f"非数字剔除={row['excluded_nondigit']:>4} "
                f"排除={row['excluded']:>3}"
            )
        if summary.get("renamed_files"):
            print(f"提示：{len(summary['renamed_files'])} 个文件被改名，已按 PNG 元数据恢复映射。")
    if summary.get("dry_run"):
        print("（dry-run：未写快照）")
    else:
        print(f"标签快照：{Path(summary['review_root']) / 'state' / 'labels.jsonl'}")
        print(f"进度摘要：{Path(summary['review_root']) / 'state' / 'summary.md'}")


# ---------------------------------------------------------------------------
# 本地键盘审阅服务：所有操作仍然只是把候选文件在文件夹之间移动
# ---------------------------------------------------------------------------


@dataclass
class ReviewState:
    root: Path
    lock: threading.RLock = field(default_factory=threading.RLock)
    meta: dict[str, Any] = field(default_factory=dict)
    records_by_id: dict[str, dict[str, Any]] = field(default_factory=dict)
    filename_to_cid: dict[str, str] = field(default_factory=dict)
    selected_ids: set[str] = field(default_factory=set)
    exclusions: dict[str, str] = field(default_factory=dict)
    scan: ScanResult = field(default_factory=ScanResult)
    undo_stack: list[dict[str, str]] = field(default_factory=list)
    suggestions: dict[str, dict[str, Any]] = field(default_factory=dict)
    triage: dict[str, dict[str, Any]] = field(default_factory=dict)
    _scan_summary_cache: dict[str, Any] | None = field(default=None, init=False, repr=False)
    _suggestions_generation: int = field(default=0, init=False, repr=False)
    _suggestions_written_generation: int = field(default=0, init=False, repr=False)
    _snapshot_lock: threading.Lock = field(default_factory=threading.Lock, init=False, repr=False)

    def __post_init__(self) -> None:
        self.root = Path(self.root).resolve()
        self._reload_locked()

    def _reload_locked(self) -> None:
        (
            self.meta,
            self.records_by_id,
            self.filename_to_cid,
            self.selected_ids,
            self.exclusions,
        ) = _load_workspace_context(self.root)
        self.scan = scan_review_workspace(
            self.root,
            self.records_by_id,
            self.filename_to_cid,
            self.selected_ids,
            self.exclusions,
        )
        if self.scan.errors:
            raise ReviewError("\n".join(self.scan.errors))
        self.suggestions = load_suggestions(self.root)
        self.triage = _load_triage(self.root)
        self._scan_summary_cache = None
        self._suggestions_generation = 0
        self._suggestions_written_generation = 0

    def reload(self) -> None:
        with self.lock:
            self._reload_locked()
            self.undo_stack.clear()

    def _scan_summary_locked(self) -> dict[str, Any]:
        if self._scan_summary_cache is None:
            self._scan_summary_cache = _summarize_scan(
                self.meta, self.records_by_id, self.selected_ids, self.scan.placements
            )
        return self._scan_summary_cache

    def _apply_placement_change_to_cache(
        self, rec: dict[str, Any], old_zone: str, new_zone: str
    ) -> None:
        cache = self._scan_summary_cache
        if cache is None:
            return
        _apply_scan_cache_delta(cache, rec["source"], rec["unit_key"], old_zone, -1)
        _apply_scan_cache_delta(cache, rec["source"], rec["unit_key"], new_zone, 1)
        _refresh_scan_cache_totals(cache)

    def _overview_locked(self) -> dict[str, Any]:
        scan = self._scan_summary_locked()
        summary = {
            **scan,
            "label_counts": dict(scan["label_counts"]),
            "zone_counts": dict(scan["zone_counts"]),
            "by_source": {k: dict(v) for k, v in scan["by_source"].items()},
            "per_unit": {k: dict(v) for k, v in scan["per_unit"].items()},
        }
        summary.update(_suggestions_summary(self.suggestions, self.scan.placements))
        return summary

    def snapshot(self) -> dict[str, Any]:
        """从内存状态快速写快照：不重读 manifest、不重扫目录（后台同步/“保存”用）。"""
        with self._snapshot_lock:
            with self.lock:
                meta = self.meta
                records_by_id = self.records_by_id
                placements = dict(self.scan.placements)
                exclusions = self.exclusions
                suggestions = dict(self.suggestions)
                generation = self._suggestions_generation
                write_suggestions = generation != self._suggestions_written_generation
                scan = self._scan_summary_locked()
                summary = {
                    **scan,
                    "label_counts": dict(scan["label_counts"]),
                    "zone_counts": dict(scan["zone_counts"]),
                    "by_source": {k: dict(v) for k, v in scan["by_source"].items()},
                    "per_unit": {k: dict(v) for k, v in scan["per_unit"].items()},
                }
            timestamp = _now_iso()
            summary.update(_suggestions_summary(suggestions, placements))
            summary.update(
                {
                    "ok": True,
                    "review_root": str(self.root),
                    "generated_at": timestamp,
                    "renamed_files": [],
                    "dry_run": False,
                }
            )
            labels, excluded_rows, deferred_rows = _label_rows(
                records_by_id, placements, exclusions, timestamp, meta["manifest_sha256"]
            )
            state = self.root / STATE_DIR
            _write_jsonl(state / "labels.jsonl", labels)
            _write_jsonl(state / "exclusions.jsonl", excluded_rows)
            _write_jsonl(state / "deferred.jsonl", deferred_rows)
            _write_json(
                state / "progress.json",
                {
                    "generated_at": timestamp,
                    "manifest_sha256": meta["manifest_sha256"],
                    "summary": summary,
                },
            )
            _write_json(
                state / "placements.json",
                {"generated_at": timestamp, "placements": dict(sorted(placements.items()))},
            )
            if write_suggestions:
                _write_suggestions(self.root, suggestions)
                with self.lock:
                    self._suggestions_written_generation = max(
                        self._suggestions_written_generation, generation
                    )
            _write_text_atomic(state / "summary.md", _summary_md(summary, meta, timestamp))
            return summary

    def overview(self) -> dict[str, Any]:
        with self.lock:
            return self._overview_locked()

    def queue(self, source: str | None) -> list[str]:
        if source in (None, "", "all"):
            wanted = set(SOURCE_ORDER)
        elif source in SOURCE_TAGS:
            wanted = {source}
        else:
            raise ReviewError(f"未知 source 过滤: {source!r}")
        with self.lock:
            rows = [
                cid
                for cid, zone in self.scan.placements.items()
                if zone.startswith(f"{INBOX_DIR}/")
                and self.records_by_id[cid]["source"] in wanted
            ]
        rows.sort(
            key=lambda cid: (
                SOURCE_ORDER_RANK[self.records_by_id[cid]["source"]],
                self.records_by_id[cid]["unit_key"],
                cid,
            )
        )
        return rows

    def item(self, cid: str) -> dict[str, Any]:
        with self.lock:
            rec = self.records_by_id.get(cid)
            if rec is None:
                raise ReviewError(f"未知 candidate_id: {cid}")
            return {
                "candidate_id": cid,
                "source": rec["source"],
                "source_group": rec.get("source_group", "non_tab"),
                "unit_key": rec["unit_key"],
                "cls": rec.get("cls", ""),
                "instrument": rec.get("instrument", ""),
                "page": rec.get("page"),
                "system": rec.get("system"),
                "cell_index": rec.get("cell_index"),
                "bbox": rec.get("bbox"),
                "width": rec.get("width"),
                "height": rec.get("height"),
                "coord_space": rec.get("coord_space", ""),
                "zone": self.scan.placements.get(cid, ""),
                "filename": self.scan.paths.get(cid, ""),
                "image_url": "/api/image?cid=" + quote(cid, safe=""),
                "context_url": (
                    "/api/context?cid=" + quote(cid, safe="")
                    if (self.root / CONTEXT_DIR / candidate_filename(rec)).is_file()
                    else ""
                ),
                "hint": SOURCE_HINTS.get(rec["source"], ""),
                "suggested_label": (self.suggestions.get(cid) or {}).get("suggested_label", ""),
                "batch_id": (self.suggestions.get(cid) or {}).get("batch_id", ""),
            }

    def find(self, query: str, limit: int = 50) -> dict[str, Any]:
        """按 candidate_id 子串检索候选，供复核页直接定位到单图改标。"""
        q = query.strip().lower()
        if not q:
            raise ReviewError("find 需要非空 q")
        if limit < 1 or limit > 200:
            raise ReviewError(f"find limit 必须在 1..200: {limit}")
        with self.lock:
            matched: list[dict[str, Any]] = []
            for cid, rec in self.records_by_id.items():
                if q not in cid.lower():
                    continue
                zone = self.scan.placements.get(cid, "")
                matched.append(
                    {
                        "candidate_id": cid,
                        "source": rec["source"],
                        "unit_key": rec["unit_key"],
                        "zone": zone,
                        "initial_label": zone,
                        "image_url": "/api/image?cid=" + quote(cid, safe=""),
                        "context_url": (
                            "/api/context?cid=" + quote(cid, safe="")
                            if (self.root / CONTEXT_DIR / candidate_filename(rec)).is_file()
                            else ""
                        ),
                    }
                )

            def _rank(it: dict[str, Any]) -> tuple[int, int, int, str]:
                low = it["candidate_id"].lower()
                exact = 0 if low == q else 1
                in_local = 0 if q in low.split(":")[-1] else 1
                return (exact, in_local, len(low), it["candidate_id"])

            matched.sort(key=_rank)
            return {"query": query, "total": len(matched), "items": matched[:limit]}

    def image_path(self, cid: str) -> Path:
        with self.lock:
            rel = self.scan.paths.get(cid)
            if rel is None:
                raise ReviewError(f"候选图片不在工作区: {cid}")
            path = self.root / rel
            if not path.is_file():
                raise ReviewError(f"候选图片文件已不存在: {cid} ({path})")
            return path

    def context_path(self, cid: str) -> Path:
        with self.lock:
            rec = self.records_by_id.get(cid)
            if rec is None:
                raise ReviewError(f"未知 candidate_id: {cid}")
            path = self.root / CONTEXT_DIR / candidate_filename(rec)
            if not path.is_file():
                raise ReviewError(f"上下文预览不存在: {cid} ({path})")
            return path

    def _matrix_item_locked(self, cid: str, initial_label: str, index: int) -> dict[str, Any]:
        rec = self.records_by_id[cid]
        return {
            "candidate_id": cid,
            "index": index,
            "source": rec["source"],
            "unit_key": rec["unit_key"],
            "initial_label": initial_label,
            "triage": self.triage.get(cid),
            "zone": self.scan.placements.get(cid, ""),
            "image_url": "/api/image?cid=" + quote(cid, safe=""),
            "context_url": (
                "/api/context?cid=" + quote(cid, safe="")
                if (self.root / CONTEXT_DIR / candidate_filename(rec)).is_file()
                else ""
            ),
        }

    def matrix(
        self,
        kind: str,
        label: str,
        batch_id: str | None = None,
        page: int = 0,
    ) -> dict[str, Any]:
        """矩阵复核数据：pending 按初始标签 + 静态 batch；confirmed 按已确认标签分页。"""
        with self.lock:
            if kind == "pending":
                if label not in TARGET_CLASS_ORDER:
                    raise ReviewError(f"pending 矩阵的 label 必须是 0-9/X: {label!r}")
                batches: dict[str, list[str]] = {}
                for cid, rec in self.suggestions.items():
                    zone = self.scan.placements.get(cid, "")
                    if rec["suggested_label"] != label or not zone.startswith(f"{INBOX_DIR}/"):
                        continue
                    batches.setdefault(rec["batch_id"], []).append(cid)
                if not batches:
                    return {
                        "kind": "pending",
                        "label": label,
                        "batch_id": "",
                        "batches": [],
                        "items": [],
                        "total_pending": 0,
                    }
                def batch_index(bid: str) -> int:
                    return int(self.suggestions[batches[bid][0]].get("batch_index", 0))
                ordered = sorted(batches, key=lambda bid: (batch_index(bid), bid))
                chosen = batch_id if batch_id in batches else ordered[0]
                cids = sorted(
                    batches[chosen],
                    key=lambda cid: (int((self.triage.get(cid) or {}).get("d_pos", 10**9)), cid),
                )
                items = [self._matrix_item_locked(cid, label, i) for i, cid in enumerate(cids, 1)]
                return {
                    "kind": "pending",
                    "label": label,
                    "batch_id": chosen,
                    "batch_index": batch_index(chosen),
                    "batch_count": len(ordered),
                    "batch_total": len(cids),
                    "total_pending": sum(len(v) for v in batches.values()),
                    "batches": [
                        {
                            "batch_id": bid,
                            "batch_index": batch_index(bid),
                            "pending": len(batches[bid]),
                            "total": sum(
                                1
                                for r in self.suggestions.values()
                                if r["batch_id"] == bid
                            ),
                        }
                        for bid in ordered
                    ],
                    "items": items,
                }
            if kind == "confirmed":
                if label not in CONFIRMED_BROWSE_DIRS:
                    raise ReviewError(f"confirmed 矩阵的 label 非法: {label!r}")
                cids = [
                    cid
                    for cid, zone in self.scan.placements.items()
                    if zone == label
                ]
                if label == "other" and self.triage:
                    def triage_key(cid: str) -> tuple[Any, ...]:
                        t = self.triage.get(cid) or {}
                        d_pos = int(t.get("d_pos", 10**9))
                        margin = int(t.get("margin", -10**9))
                        shortlist = 0 if (margin >= 0 and d_pos <= 60) else 1
                        return (
                            shortlist,
                            -margin,
                            d_pos,
                            SOURCE_ORDER_RANK[self.records_by_id[cid]["source"]],
                            self.records_by_id[cid]["unit_key"],
                            cid,
                        )

                    cids.sort(key=triage_key)
                else:
                    cids.sort(
                        key=lambda cid: (
                            SOURCE_ORDER_RANK[self.records_by_id[cid]["source"]],
                            self.records_by_id[cid]["unit_key"],
                            cid,
                        )
                    )
                page_size = MATRIX_BATCH_SIZE
                pages = max(1, (len(cids) + page_size - 1) // page_size)
                page = max(0, min(page, pages - 1))
                chunk = cids[page * page_size : (page + 1) * page_size]
                items = [
                    self._matrix_item_locked(cid, label, i)
                    for i, cid in enumerate(chunk, 1)
                ]
                return {
                    "kind": "confirmed",
                    "label": label,
                    "page": page,
                    "pages": pages,
                    "page_size": page_size,
                    "total": len(cids),
                    "items": items,
                }
            raise ReviewError(f"未知矩阵类型: {kind!r}")

    def matrix_relabel(self, cid: str, target: str) -> dict[str, Any]:
        """矩阵里把某个异样项改为目标标签（立即成为已确认标签）。"""
        with self.lock:
            if target not in MANUAL_MOVE_TARGETS:
                raise ReviewError(f"非法目标标签: {target!r}")
            return self.move(cid, target, origin="matrix", method="matrix_relabel")

    def matrix_accept(self, label: str, batch_id: str) -> dict[str, Any]:
        """本批通过：把该 batch 里仍是 inbox 的项按初始标签确认为人工标签。"""
        if label not in TARGET_CLASS_ORDER:
            raise ReviewError(f"非法初始标签: {label!r}")
        with self.lock:
            pending = sorted(
                cid
                for cid, rec in self.suggestions.items()
                if rec["suggested_label"] == label
                and rec["batch_id"] == batch_id
                and self.scan.placements.get(cid, "").startswith(f"{INBOX_DIR}/")
            )
            events: list[dict[str, Any]] = []
            accepted = 0
            for cid in pending:
                if self._move_locked(cid, label, "matrix", "matrix_batch_accept", events):
                    accepted += 1
            _append_history(self.root / STATE_DIR / "ui_history.jsonl", events)
            return {
                "ok": True,
                "accepted": accepted,
                "label": label,
                "batch_id": batch_id,
                "overview": self._overview_locked(),
            }

    def _move_locked(
        self,
        cid: str,
        target: str,
        origin: str,
        method: str,
        events: list[dict[str, Any]],
    ) -> bool:
        """执行一次移动（调用方持锁）；历史事件交给调用方批量落盘。"""
        rec = self.records_by_id.get(cid)
        if rec is None:
            raise ReviewError(f"未知 candidate_id: {cid}")
        if target not in MANUAL_MOVE_TARGETS:
            raise ReviewError(f"非法目标文件夹: {target!r}")
        if cid in self.exclusions:
            raise ReviewError("拍号排除候选必须留在 excluded_timesig/，不接受改标")
        old_zone = self.scan.placements.get(cid)
        if old_zone is None:
            raise ReviewError(f"候选不在工作区: {cid}")
        if old_zone == target:
            return False
        old_path = self.root / self.scan.paths[cid]
        fname = old_path.name
        new_path = self.root / target / fname
        new_path.parent.mkdir(parents=True, exist_ok=True)
        if new_path.exists():
            raise ReviewError(f"目标已存在同名文件，拒绝覆盖: {new_path}")
        os.replace(old_path, new_path)
        self.scan.placements[cid] = target
        self.scan.paths[cid] = new_path.relative_to(self.root).as_posix()
        if cid in self.suggestions:
            self.suggestions.pop(cid, None)
            self._suggestions_generation += 1
        self.undo_stack.append(
            {"candidate_id": cid, "from": old_zone, "to": target, "filename": fname}
        )
        events.append(
            {
                "recorded_at": _now_iso(),
                "candidate_id": cid,
                "source": rec["source"],
                "from": old_zone,
                "to": target,
                "origin": origin,
                "method": method,
            }
        )
        self._apply_placement_change_to_cache(rec, old_zone, target)
        return True

    def move(
        self,
        cid: str,
        target: str,
        origin: str = "ui",
        method: str = "folder_location",
        with_overview: bool = True,
    ) -> dict[str, Any]:
        with self.lock:
            events: list[dict[str, Any]] = []
            changed = self._move_locked(cid, target, origin, method, events)
            _append_history(self.root / STATE_DIR / "ui_history.jsonl", events)
            if not changed:
                return {"ok": True, "changed": False, "overview": self._overview_locked()}
            result: dict[str, Any] = {"ok": True, "changed": True, "item": self.item(cid)}
            if with_overview:
                result["overview"] = self._overview_locked()
            return result

    def undo(self) -> dict[str, Any]:
        with self.lock:
            if not self.undo_stack:
                raise ReviewError("没有可撤销的操作（撤销仅覆盖本次服务启动后的移动）")
            last = self.undo_stack.pop()
            cid = last["candidate_id"]
            current = self.scan.placements.get(cid)
            if current != last["to"]:
                raise ReviewError(f"撤销失败：{cid} 当前不在 {last['to']}（可能已被外部移动）")
            src = self.root / self.scan.paths[cid]
            dest = self.root / last["from"] / last["filename"]
            if dest.exists():
                raise ReviewError(f"撤销失败：目标已存在 {dest}")
            dest.parent.mkdir(parents=True, exist_ok=True)
            os.replace(src, dest)
            self.scan.placements[cid] = last["from"]
            self.scan.paths[cid] = dest.relative_to(self.root).as_posix()
            self._apply_placement_change_to_cache(
                self.records_by_id[cid], last["to"], last["from"]
            )
            _append_history(
                self.root / STATE_DIR / "ui_history.jsonl",
                [
                    {
                        "recorded_at": _now_iso(),
                        "candidate_id": cid,
                        "source": self.records_by_id[cid]["source"],
                        "from": last["to"],
                        "to": last["from"],
                        "origin": "ui_undo",
                    }
                ],
            )
            return {"ok": True, "overview": self._overview_locked(), "item": self.item(cid)}


class SyncScheduler:
    """后台防抖同步：从内存状态写快照，不再重读 manifest / 重扫 59k 目录。"""

    def __init__(self, state: ReviewState, debounce_s: float = 0.6) -> None:
        self.state = state
        self.root = state.root
        self.debounce_s = debounce_s
        self._event = threading.Event()
        self._thread = threading.Thread(target=self._run, name="review-sync", daemon=True)
        self._thread.start()

    def trigger(self) -> None:
        self._event.set()

    def _log(self, payload: dict[str, Any]) -> None:
        try:
            _append_history(self.root / STATE_DIR / "sync_worker.log", [payload])
        except OSError:
            pass

    def _run(self) -> None:
        while True:
            self._event.wait()
            time.sleep(self.debounce_s)
            self._event.clear()
            for attempt in range(3):
                try:
                    summary = self.state.snapshot()
                    if summary.get("ok"):
                        break
                    self._log({"recorded_at": _now_iso(), "attempt": attempt + 1, "ok": False, "errors": summary.get("errors", [])[:5]})
                except Exception:
                    self._log({"recorded_at": _now_iso(), "attempt": attempt + 1, "ok": False, "error": traceback.format_exc()})
                time.sleep(0.4)


class ReviewRequestHandler(BaseHTTPRequestHandler):
    state: ReviewState
    ui_path: Path
    classic_ui_path: Path
    scheduler: SyncScheduler | None = None

    protocol_version = "HTTP/1.1"
    server_version = "AIAOMRReview/0.1"

    def log_message(self, fmt: str, *args: Any) -> None:
        return

    def _send(
        self, status: int, body: bytes, content_type: str, cache: str = "no-store"
    ) -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", cache)
        self.end_headers()
        self.wfile.write(body)

    def _send_json(self, status: int, payload: Any) -> None:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self._send(status, body, "application/json; charset=utf-8")

    def do_GET(self) -> None:  # noqa: N802
        parsed = urlparse(self.path)
        query = parse_qs(parsed.query)
        try:
            if parsed.path in ("/", "/index.html"):
                self._send(200, self.ui_path.read_bytes(), "text/html; charset=utf-8")
            elif parsed.path == "/classic":
                self._send(200, self.classic_ui_path.read_bytes(), "text/html; charset=utf-8")
            elif parsed.path == "/api/overview":
                self._send_json(200, self.state.overview())
            elif parsed.path == "/api/matrix":
                kind = query.get("kind", ["pending"])[0]
                label = query.get("label", [""])[0]
                batch_id = query.get("batch_id", [""])[0] or None
                try:
                    page = int(query.get("page", ["0"])[0])
                except ValueError:
                    page = 0
                self._send_json(200, self.state.matrix(kind, label, batch_id, page))
            elif parsed.path == "/api/queue":
                source = query.get("source", ["all"])[0]
                self._send_json(200, {"queue": self.state.queue(source)})
            elif parsed.path == "/api/item":
                cid = query.get("cid", [""])[0]
                self._send_json(200, self.state.item(cid))
            elif parsed.path == "/api/find":
                q = query.get("q", [""])[0]
                try:
                    limit = int(query.get("limit", ["50"])[0])
                except ValueError as exc:
                    raise ReviewError("find limit 必须是整数") from exc
                self._send_json(200, self.state.find(q, limit))
            elif parsed.path == "/api/image":
                cid = query.get("cid", [""])[0]
                self._send(200, self.state.image_path(cid).read_bytes(), "image/png", "public, max-age=86400")
            elif parsed.path == "/api/context":
                cid = query.get("cid", [""])[0]
                self._send(200, self.state.context_path(cid).read_bytes(), "image/png", "public, max-age=86400")
            elif parsed.path == "/api/health":
                self._send_json(200, {"ok": True})
            else:
                self._send_json(404, {"ok": False, "error": "not found"})
        except ReviewError as exc:
            self._send_json(400, {"ok": False, "error": str(exc)})
        except Exception as exc:  # 服务端 fail loud：返回错误给页面并打印堆栈
            traceback.print_exc()
            self._send_json(500, {"ok": False, "error": f"{type(exc).__name__}: {exc}"})

    def do_POST(self) -> None:  # noqa: N802
        parsed = urlparse(self.path)
        length = int(self.headers.get("Content-Length", "0") or "0")
        raw = self.rfile.read(length) if length > 0 else b"{}"
        try:
            payload = json.loads(raw.decode("utf-8")) if raw.strip() else {}
        except json.JSONDecodeError:
            payload = {}
        try:
            if parsed.path == "/api/move":
                cid = payload.get("cid")
                target = payload.get("target")
                if not isinstance(cid, str) or not isinstance(target, str):
                    raise ReviewError("move 需要 cid 与 target")
                result = self.state.move(cid, target)
                if self.scheduler is not None:
                    self.scheduler.trigger()
                self._send_json(200, result)
            elif parsed.path == "/api/matrix/relabel":
                cid = payload.get("cid")
                target = payload.get("target")
                if not isinstance(cid, str) or not isinstance(target, str):
                    raise ReviewError("matrix/relabel 需要 cid 与 target")
                result = self.state.matrix_relabel(cid, target)
                if self.scheduler is not None:
                    self.scheduler.trigger()
                self._send_json(200, result)
            elif parsed.path == "/api/matrix/accept":
                label = payload.get("label")
                batch_id = payload.get("batch_id")
                if not isinstance(label, str) or not isinstance(batch_id, str):
                    raise ReviewError("matrix/accept 需要 label 与 batch_id")
                result = self.state.matrix_accept(label, batch_id)
                if self.scheduler is not None:
                    self.scheduler.trigger()
                self._send_json(200, result)
            elif parsed.path == "/api/undo":
                result = self.state.undo()
                if self.scheduler is not None:
                    self.scheduler.trigger()
                self._send_json(200, result)
            elif parsed.path == "/api/refresh":
                self.state.reload()
                if self.scheduler is not None:
                    self.scheduler.trigger()
                self._send_json(200, {"ok": True, "overview": self.state.overview()})
            elif parsed.path == "/api/sync":
                if self.scheduler is not None:
                    summary = self.state.snapshot()
                else:
                    summary = sync_workspace(self.state.root)
                if not summary.get("ok"):
                    self._send_json(409, summary)
                else:
                    self._send_json(200, {"ok": True, "summary": summary})
            else:
                self._send_json(404, {"ok": False, "error": "not found"})
        except ReviewError as exc:
            self._send_json(400, {"ok": False, "error": str(exc)})
        except Exception as exc:
            traceback.print_exc()
            self._send_json(500, {"ok": False, "error": f"{type(exc).__name__}: {exc}"})


def create_review_server(
    review_root: Path, host: str = "127.0.0.1", port: int = 0, async_sync: bool = False
) -> tuple[ThreadingHTTPServer, ReviewState]:
    """构造 HTTP 服务（port=0 由系统分配，测试也用此入口）。"""
    root = Path(review_root).resolve()
    state = ReviewState(root)
    ui_path = Path(__file__).with_name("review_ui.html")
    if not ui_path.is_file():
        raise ReviewError(f"审阅页面文件不存在: {ui_path}")
    classic_ui_path = Path(__file__).with_name("review_ui_classic.html")
    if not classic_ui_path.is_file():
        raise ReviewError(f"经典审阅页面文件不存在: {classic_ui_path}")

    class Handler(ReviewRequestHandler):
        pass

    scheduler: SyncScheduler | None = None
    if async_sync:
        scheduler = SyncScheduler(state)
        scheduler.trigger()
    Handler.state = state
    Handler.ui_path = ui_path
    Handler.classic_ui_path = classic_ui_path
    Handler.scheduler = scheduler
    return ThreadingHTTPServer((host, port), Handler), state


def serve_review(review_root: Path, host: str, port: int) -> None:
    root = Path(review_root).resolve()
    server, _state = create_review_server(root, host, port, async_sync=True)
    actual = server.server_address
    print(f"审阅服务已启动：http://{actual[0]}:{actual[1]}/  (工作区 {root})")
    print("按 Ctrl+C 停止；按键操作等价于在文件夹间移动图片，可随时用 Explorer 查看。")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\n停止审阅服务。")
    finally:
        server.server_close()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="printed digits 候选审阅工作区（移动文件夹即标注）")
    sub = parser.add_subparsers(dest="command", required=True)

    p_prep = sub.add_parser("prepare", help="生成/续建审阅工作区（放大预览 PNG）")
    p_prep.add_argument("--manifest", type=Path, default=DEFAULT_MANIFEST)
    p_prep.add_argument("--out", type=Path, default=DEFAULT_REVIEW_ROOT)
    p_prep.add_argument("--exclusions", type=Path, default=DEFAULT_EXCLUSIONS)
    p_prep.add_argument(
        "--sources",
        nargs="+",
        choices=list(SOURCE_ORDER),
        default=None,
        help="只生成这些来源（默认全部 6 个来源）",
    )
    p_prep.add_argument(
        "--limit-per-source",
        type=int,
        default=None,
        help="每个来源均匀抽样 N 个候选（试洗/演练用）",
    )

    p_sync = sub.add_parser("sync", help="扫描文件夹位置并写标签快照/进度")
    p_sync.add_argument("--review-root", type=Path, default=DEFAULT_REVIEW_ROOT)
    p_sync.add_argument("--dry-run", action="store_true", help="只检查并打印，不写 state 快照")
    p_sync.add_argument(
        "--labels-out", type=Path, default=None, help="额外把标签 JSONL 写到指定路径"
    )

    p_status = sub.add_parser("status", help="只看进度（不写文件）")
    p_status.add_argument("--review-root", type=Path, default=DEFAULT_REVIEW_ROOT)

    p_prefill = sub.add_parser(
        "prefill", help="用已确认的 0-9/X 标签做 kNN，为未标候选生成初始标签建议与矩阵批次"
    )
    p_prefill.add_argument("--review-root", type=Path, default=DEFAULT_REVIEW_ROOT)
    p_prefill.add_argument(
        "--sources",
        nargs="+",
        choices=list(SOURCE_ORDER),
        default=None,
        help="只为这些来源生成建议（默认 tab + printed_measure + multi_rest_count + tempo）",
    )
    p_prefill.add_argument("--batch-size", type=int, default=MATRIX_BATCH_SIZE)
    p_prefill.add_argument("--k", type=int, default=3)

    p_serve = sub.add_parser("serve", help="启动本地键盘审阅页（仍是移动文件夹）")
    p_serve.add_argument("--review-root", type=Path, default=DEFAULT_REVIEW_ROOT)
    p_serve.add_argument("--host", default="127.0.0.1")
    p_serve.add_argument("--port", type=int, default=8765)

    args = parser.parse_args(argv)
    try:
        if args.command == "prepare":
            summary = prepare_workspace(
                manifest_path=args.manifest,
                review_root=args.out,
                exclusions_path=args.exclusions,
                sources=args.sources,
                limit_per_source=args.limit_per_source,
            )
            print(
                f"审阅工作区：{summary['review_root']} | 候选 {summary['total']} | "
                f"新生成 {summary['created']} | 已存在跳过 {summary['already_present']} | "
                f"拍号预置 {summary['excluded_timesig']}"
            )
            for source, n in summary["by_source"].items():
                print(f"  {source:<18} {n}")
            print(f"下一步：{Path(summary['review_root']) / 'README.md'}")
            return 0
        if args.command == "sync":
            summary = sync_workspace(
                args.review_root, dry_run=args.dry_run, labels_out=args.labels_out
            )
            _print_summary(summary)
            return 0 if summary.get("ok") else 1
        if args.command == "status":
            summary = sync_workspace(args.review_root, dry_run=True)
            _print_summary(summary, compact=True)
            return 0 if summary.get("ok") else 1
        if args.command == "prefill":
            result = prefill_suggestions(
                args.review_root,
                sources=args.sources,
                batch_size=args.batch_size,
                k=args.k,
            )
            print(
                f"初始标签建议：{result['suggested']} 个候选（种子 {result['seeds']}："
                f"{result['seed_counts']}；{result['batches']} 个批次，batch={args.batch_size}）"
            )
            print("按初始标签：" + " ".join(f"{k}={v}" for k, v in result["by_label"].items() if v))
            print("只写了 state/suggestions.jsonl（不是标签）；打开 serve 的矩阵复核页逐批确认。")
            return 0
        if args.command == "serve":
            serve_review(args.review_root, args.host, args.port)
            return 0
        parser.error(f"unknown command: {args.command}")
    except ReviewError as exc:
        print(f"错误：{exc}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
