#!/usr/bin/env python3
r"""Printed digits（0–9 + X 统一 11 类）全来源候选数据提取与清单构建（仅提取，不含标签）。

当前阶段（实验准备 / 数据集建立）只做候选提取：
- 枚举产品 'assessment/<P|V>/<instrument>/<unit>/manifest.json' 的全部正式单元（跳过 '_' 开头
  目录如 '_template'，不读嵌套 'expected/manifest.json'）；按 'manifest.images' 原顺序逐帧
  传给产品 'aiaomr run'，透传 'stitch_domain'/'instruments'/'rows'（与产品评估 cli_run 一致），
  '--class <P|V>' 显式类提示跳过 AI（无网络/密钥），调用 '--dump-training-glyphs' 导出产品候选：
  - source_group='tab'：进入产品 TAB 候选管线的全部非括号单字候选（含数字与闷音候选）；
  - source_group='non_tab'（宽版）：skeleton 导出的多小节计数、印刷小节号、tempo、
    repeat/ending 文字带、tuplet 邻域五类细源候选（细 source 仅作追溯元数据，不作模型输入特征）。
- 汇总各单元独立导出为统一 'manifest.jsonl'（确定性排序、canonical JSON），记录来源分组、
  产品 commit、exe SHA256、configs 哈希、mask PNG 的 SHA256 与几何字段。不写 label 字段，
  也不把产品预测值当标签。标签（0–9 / X / other / digit_fragment 数字残片）在后续阶段经 truth 对齐 + 二审产生。
- 单元 CLI 失败写入失败清单并最终返回非零；清单结构/掩码文件缺失直接抛异常（fail loud，不静默丢）。

用法示例（在研究仓根目录）：
    .\.venv\Scripts\python.exe -m tools.training.printed_digits.extract
"""

from __future__ import annotations

import argparse
import concurrent.futures
import hashlib
import json
import re
import struct
import subprocess
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

EXTRACT_VERSION = "0.4.0"
# v2: binary masks + contexts; v3 adds grayscale glyph crops (`gray/*.png`, `gray_path`,
# `gray_polarity="ink_dark"`). Both are accepted so v2 exports remain readable.
EXPORT_SCHEMA_VERSIONS = (2, 3)
SOURCE_GROUPS = ("tab", "non_tab")
STITCH_DOMAINS = frozenset({"scan", "ordered_sequence", "video_row"})
# 统一模型目标类别顺序：0..9 品数字形，索引 10 = 闷音 X（与产品 kMuteLabel=10 一致）。
TARGET_CLASS_ORDER = ["0", "1", "2", "3", "4", "5", "6", "7", "8", "9", "X"]
CELL_FILE_RE = re.compile(r"^cell_(\d+)\.json$")
NONTAB_SOURCES = frozenset(
    {"multi_rest_count", "printed_measure", "tempo", "repeat_ending", "tuplet"}
)
NONTAB_SHORT_TAGS = {
    "multi_rest_count": "mr",
    "printed_measure": "pm",
    "tempo": "tp",
    "repeat_ending": "re",
    "tuplet": "tu",
}
REPO_ROOT = Path(__file__).resolve().parents[3]


@dataclass(frozen=True)
class UnitSpec:
    unit_key: str
    cls: str
    instrument: str
    unit_id: str
    unit_dir: Path
    images: tuple[Path, ...]
    manifest: dict[str, Any]


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def load_json_object(path: Path) -> dict[str, Any]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError(f"无法读取 JSON {path}: {exc}") from exc
    if not isinstance(data, dict):
        raise ValueError(f"JSON 顶层必须是 object: {path}")
    return data


def _write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
    path.write_text(text, encoding="utf-8", newline="\n")


def discover_units(assessment_root: Path, classes: tuple[str, ...] = ("P", "V")) -> list[UnitSpec]:
    """枚举 'assessment/<cls>/<instrument>/<unit>/manifest.json' 正式单元，严格校验图像齐全。"""
    if not assessment_root.is_dir():
        raise FileNotFoundError(f"assessment 目录不存在: {assessment_root}")
    units: list[UnitSpec] = []
    for cls in classes:
        cls_dir = assessment_root / cls
        if not cls_dir.is_dir():
            continue
        for inst_dir in sorted(cls_dir.iterdir(), key=lambda p: p.name):
            if not inst_dir.is_dir() or inst_dir.name.startswith("_"):
                continue
            for unit_dir in sorted(inst_dir.iterdir(), key=lambda p: p.name):
                manifest_path = unit_dir / "manifest.json"
                if (
                    not unit_dir.is_dir()
                    or unit_dir.name.startswith("_")
                    or not manifest_path.is_file()
                ):
                    continue
                unit_key = f"{cls}/{inst_dir.name}/{unit_dir.name}"
                manifest = load_json_object(manifest_path)
                raw_images = manifest.get("images")
                if not isinstance(raw_images, list) or not raw_images:
                    raise ValueError(f"{unit_key}: manifest.images 必须是非空列表")
                images: list[Path] = []
                for rel in raw_images:
                    if not isinstance(rel, str) or not rel.strip():
                        raise ValueError(f"{unit_key}: manifest.images 含非字符串条目 {rel!r}")
                    image_path = (unit_dir / rel).resolve()
                    if not image_path.is_file():
                        raise FileNotFoundError(f"{unit_key}: manifest 声明的图像不存在: {rel}")
                    images.append(image_path)
                instrument = manifest.get("instrument")
                if not isinstance(instrument, str) or not instrument:
                    instrument = inst_dir.name
                units.append(
                    UnitSpec(
                        unit_key=unit_key,
                        cls=cls,
                        instrument=instrument,
                        unit_id=unit_dir.name,
                        unit_dir=unit_dir,
                        images=tuple(images),
                        manifest=manifest,
                    )
                )
    units.sort(key=lambda u: u.unit_key)
    return units


def manifest_layout_args(unit: UnitSpec) -> list[str]:
    """与产品 assessment cli_run 一致的 manifest 布局/拼接透传参数。"""
    extra: list[str] = []
    stitch_domain = unit.manifest.get("stitch_domain")
    if stitch_domain is not None:
        if not isinstance(stitch_domain, str) or stitch_domain not in STITCH_DOMAINS:
            raise ValueError(f"{unit.unit_key}: 非法 stitch_domain={stitch_domain!r}")
        extra += ["--stitch-domain", stitch_domain]
    instruments = unit.manifest.get("instruments")
    if isinstance(instruments, str) and instruments.strip():
        extra += ["--instruments", instruments.strip()]
    else:
        rows = unit.manifest.get("rows")
        if isinstance(rows, list) and rows:
            extra += ["--rows", ",".join(str(row) for row in rows)]
    return extra


def build_command(
    exe: Path, unit: UnitSpec, out_sub: Path, dump_dir: Path, export_dir: Path
) -> list[str]:
    """构造单单元只读导出命令：按 manifest.images 顺序逐文件输入，显式独立导出目录。"""
    cmd = [
        str(exe),
        "run",
        "--input",
        *[str(p) for p in unit.images],
        "--out",
        str(out_sub),
        "--song",
        unit.unit_id,
        "--until",
        "measure",
        "--class",
        unit.cls,
        "--dump",
        str(dump_dir),
        "--dump-level",
        "json",
        "--no-review",
        "--json",
        "--dump-training-glyphs",
        str(export_dir),
    ]
    return cmd + manifest_layout_args(unit)


def compute_provenance(product_root: Path, exe: Path) -> dict[str, Any]:
    if not exe.is_file():
        raise FileNotFoundError(f"产品可执行文件不存在: {exe}")
    commit = subprocess.run(
        ["git", "-C", str(product_root), "rev-parse", "HEAD"],
        check=True,
        capture_output=True,
        text=True,
    ).stdout.strip()
    dirty_text = subprocess.run(
        ["git", "-C", str(product_root), "status", "--porcelain"],
        check=True,
        capture_output=True,
        text=True,
    ).stdout.strip()
    config_dir = product_root / "configs"
    if not config_dir.is_dir():
        raise FileNotFoundError(f"产品 configs 目录不存在: {config_dir}")
    config_digest = hashlib.sha256()
    for toml in sorted(config_dir.glob("*.toml"), key=lambda p: p.name):
        config_digest.update(toml.name.encode("utf-8") + b"\0")
        config_digest.update(bytes.fromhex(sha256_file(toml)))
    return {
        "product_commit": commit,
        "product_dirty": bool(dirty_text),
        "product_exe_sha256": sha256_file(exe),
        "config_sha256": config_digest.hexdigest(),
        "extract_version": EXTRACT_VERSION,
    }


def clean_unit_raw_dir(unit_raw_root: Path, out_root: Path) -> None:
    """只允许清理 '<out_root>/raw/<cls>/<inst>/<unit>' 四层受控目录，防误删外部路径。"""
    import shutil

    resolved = unit_raw_root.resolve()
    guard = out_root.resolve()
    rel = resolved.relative_to(guard) if guard in resolved.parents else None
    if (
        rel is None
        or len(rel.parts) != 4
        or rel.parts[0] != "raw"
        or rel.parts[1] not in ("P", "V")
        or rel.parts[2].startswith("_")
        or rel.parts[3].startswith("_")
    ):
        raise ValueError(f"拒绝清理非受控单元目录: {unit_raw_root}")
    if resolved.exists():
        shutil.rmtree(resolved)


def run_single_unit(
    unit: UnitSpec,
    product_root: Path,
    exe: Path,
    out_root: Path,
    provenance: dict[str, Any],
    timeout_s: float,
) -> dict[str, Any]:
    unit_raw_root = out_root / "raw" / unit.unit_key
    clean_unit_raw_dir(unit_raw_root, out_root)
    unit_raw_root.mkdir(parents=True, exist_ok=True)
    export_dir = unit_raw_root / "export"
    dump_dir = unit_raw_root / "dump"
    out_sub = unit_raw_root / "out"
    command = build_command(exe, unit, out_sub, dump_dir, export_dir)
    log_path = unit_raw_root / "run.log"
    started = time.perf_counter()
    with log_path.open("w", encoding="utf-8", newline="\n") as log_fh:
        proc = subprocess.run(
            command,
            cwd=str(product_root),
            stdout=log_fh,
            stderr=subprocess.STDOUT,
            timeout=timeout_s,
            check=False,
        )
    duration_s = round(time.perf_counter() - started, 3)
    run_info = {
        "unit_key": unit.unit_key,
        "command": command,
        "exit_code": proc.returncode,
        "provenance": provenance,
        "export_dir_rel": export_dir.relative_to(out_root).as_posix(),
        "dump_dir_rel": dump_dir.relative_to(out_root).as_posix(),
    }
    _write_json(unit_raw_root / "run_info.json", run_info)
    if proc.returncode != 0:
        raise RuntimeError(f"产品 CLI exit={proc.returncode}（日志 {log_path}）")
    return {"unit": unit, "run_info": run_info, "duration_s": duration_s}


def _validate_bbox(item: dict[str, Any], ctx: str) -> list[int]:
    bbox = item.get("bbox")
    width = item.get("width")
    height = item.get("height")
    if (
        not isinstance(bbox, list)
        or len(bbox) != 4
        or any(isinstance(v, bool) or not isinstance(v, int) for v in bbox)
        or isinstance(width, bool)
        or not isinstance(width, int)
        or isinstance(height, bool)
        or not isinstance(height, int)
    ):
        raise ValueError(f"{ctx}: bbox/width/height 类型错误 {item}")
    x0, y0, x1, y1 = bbox
    if x1 <= x0 or y1 <= y0 or (x1 - x0) != width or (y1 - y0) != height:
        raise ValueError(f"{ctx}: bbox 与 width/height 不自洽 {item}")
    return [x0, y0, x1, y1]


def _normalize_source_groups(source_groups: list[str] | tuple[str, ...]) -> tuple[str, ...]:
    unknown = sorted(set(source_groups) - set(SOURCE_GROUPS))
    if unknown:
        raise ValueError(f"非法 source_group: {unknown}（只允许 {list(SOURCE_GROUPS)}）")
    selected = set(source_groups)
    return tuple(g for g in SOURCE_GROUPS if g in selected)


def record_sort_key(r: dict[str, Any]) -> tuple[Any, ...]:
    group_rank = 0 if r.get("source_group", "tab") == "tab" else 1
    bbox = r.get("bbox")
    by = bbox[1] if isinstance(bbox, list) and len(bbox) == 4 else 0
    bx = bbox[0] if isinstance(bbox, list) and len(bbox) == 4 else 0
    return (
        r.get("unit_key", ""),
        group_rank,
        r.get("source", ""),
        int(r.get("cell_index", -1)),
        by,
        bx,
        r.get("candidate_id", ""),
    )


def _resolve_mask_inside(export_dir: Path, rel_mask: Any, ctx: str) -> Path:
    if not isinstance(rel_mask, str) or not rel_mask:
        raise ValueError(f"{ctx}: mask_path 非法 {rel_mask!r}")
    export_resolved = export_dir.resolve()
    mask_full = (export_dir / rel_mask).resolve()
    if export_resolved not in mask_full.parents or not mask_full.is_file():
        raise FileNotFoundError(f"{ctx}: 候选 mask 文件缺失或越界 {mask_full}")
    return mask_full


def _png_size(path: Path, ctx: str) -> tuple[int, int]:
    """只读 PNG IHDR 宽高（不整图解码，避免 56k 上下文校验拖慢提取）。"""
    try:
        with path.open("rb") as fh:
            head = fh.read(24)
    except OSError as exc:
        raise ValueError(f"{ctx}: context PNG 无法读取 {path}: {exc}") from exc
    if len(head) < 24 or head[:8] != b"\x89PNG\r\n\x1a\n" or head[12:16] != b"IHDR":
        raise ValueError(f"{ctx}: context 文件不是合法 PNG: {path}")
    width, height = struct.unpack(">II", head[16:24])
    return int(width), int(height)


def _resolve_context(
    out_root: Path, export_dir: Path, item: dict[str, Any], ctx: str, bbox: list[int]
) -> dict[str, Any]:
    """校验 v2 导出的上下文裁剪（contexts/*.png）并返回 manifest 字段。"""
    rel_context = item.get("context_path")
    if not isinstance(rel_context, str) or not rel_context:
        raise ValueError(f"{ctx}: context_path 缺失或非法 {rel_context!r}")
    context_bbox = item.get("context_bbox")
    if (
        not isinstance(context_bbox, list)
        or len(context_bbox) != 4
        or any(isinstance(v, bool) or not isinstance(v, int) for v in context_bbox)
    ):
        raise ValueError(f"{ctx}: context_bbox 类型错误 {context_bbox!r}")
    x0, y0, x1, y1 = context_bbox
    if x1 <= x0 or y1 <= y0:
        raise ValueError(f"{ctx}: context_bbox 非正面积 {context_bbox}")
    if not (x0 <= bbox[0] and y0 <= bbox[1] and x1 >= bbox[2] and y1 >= bbox[3]):
        raise ValueError(f"{ctx}: context_bbox {context_bbox} 未覆盖候选 bbox {bbox}")
    cw = item.get("context_width")
    ch = item.get("context_height")
    if (
        isinstance(cw, bool)
        or not isinstance(cw, int)
        or isinstance(ch, bool)
        or not isinstance(ch, int)
        or cw != x1 - x0
        or ch != y1 - y0
    ):
        raise ValueError(f"{ctx}: context_width/height 与 context_bbox 不自洽")
    context_full = _resolve_mask_inside(export_dir, rel_context, ctx)
    size = _png_size(context_full, ctx)
    if size != (cw, ch):
        raise ValueError(f"{ctx}: context PNG 尺寸 {size} 与 context_width/height {(cw, ch)} 不符")
    return {
        "context_path": context_full.relative_to(out_root.resolve()).as_posix(),
        "context_sha256": sha256_file(context_full),
        "context_bbox": [x0, y0, x1, y1],
        "context_width": cw,
        "context_height": ch,
    }


def _resolve_gray(
    out_root: Path,
    export_dir: Path,
    item: dict[str, Any],
    ctx: str,
    width: int,
    height: int,
    schema_version: int,
) -> dict[str, Any]:
    """v3 灰度字形裁剪：大小必须等于 bbox；ink_dark 由调用方校验。"""
    if schema_version < 3:
        return {}
    rel_gray = item.get("gray_path")
    if not isinstance(rel_gray, str) or not rel_gray:
        raise ValueError(f"{ctx}: gray_path 缺失或非法 {rel_gray!r}")
    gray_full = _resolve_mask_inside(export_dir, rel_gray, ctx)
    size = _png_size(gray_full, ctx)
    if size != (width, height):
        raise ValueError(f"{ctx}: gray PNG 尺寸 {size} 与 bbox {(width, height)} 不符")
    return {
        "gray_path": gray_full.relative_to(out_root.resolve()).as_posix(),
        "gray_sha256": sha256_file(gray_full),
    }


def build_manifest(
    out_root: Path,
    unit: UnitSpec,
    run_info: dict[str, Any],
    source_groups: tuple[str, ...] = SOURCE_GROUPS,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """从单单元产品导出 + skeleton dump 构建候选记录（纯读取，不碰 truth，不写 label）。"""
    groups = set(_normalize_source_groups(source_groups))
    export_dir = out_root / run_info["export_dir_rel"]
    dump_dir = out_root / run_info["dump_dir_rel"]
    sk_path = dump_dir / "skeleton" / "skeleton.json"
    skeleton_json = load_json_object(sk_path)
    raw_measures = skeleton_json.get("measures")
    if not isinstance(raw_measures, list):
        raise ValueError(f"{unit.unit_key}: skeleton.json 缺 measures 列表")
    cell_page_system: dict[int, tuple[int, int]] = {}
    for m in raw_measures:
        if isinstance(m, dict) and isinstance(m.get("index"), int):
            cell_page_system[int(m["index"])] = (int(m.get("page", 0)), int(m.get("system", 0)))
    system_page: dict[int, int] = {}
    raw_systems = skeleton_json.get("systems", [])
    if isinstance(raw_systems, list):
        for s in raw_systems:
            if isinstance(s, dict) and isinstance(s.get("index"), int):
                system_page[int(s["index"])] = int(s.get("page", 0))

    cells_dir = export_dir / "cells"
    cell_files: list[tuple[int, Path]] = []
    if cells_dir.is_dir():
        for p in cells_dir.iterdir():
            match = CELL_FILE_RE.match(p.name)
            if p.is_file() and match:
                cell_files.append((int(match.group(1)), p))
            elif p.is_file() and p.suffix == ".json":
                raise ValueError(f"{unit.unit_key}: cells 目录出现非规范文件名 {p.name}")
    cell_files.sort(key=lambda item: item[0])

    prov = run_info["provenance"]
    records: list[dict[str, Any]] = []
    tab_count = 0
    nontab_count = 0
    if "tab" in groups:
        for cell_num, cell_path in cell_files:
            cell = load_json_object(cell_path)
            schema_version = cell.get("schema_version")
            if (
                schema_version not in EXPORT_SCHEMA_VERSIONS
                or cell.get("kind") != "tab_glyph_training_export"
                or cell.get("coord_space") != "tab_input"
                or cell.get("bbox_format") != "[x, y, x1, y1]"
            ):
                raise ValueError(f"{unit.unit_key}: 导出 schema/coord_space 不符 {cell_path}")
            if schema_version == 3 and cell.get("gray_polarity") != "ink_dark":
                raise ValueError(f"{unit.unit_key}: cell {cell_path} 缺 gray_polarity=ink_dark")
            cell_index = int(cell["cell_index"])
            if cell_index != cell_num or cell_index not in cell_page_system:
                raise ValueError(f"{unit.unit_key}: cell_index={cell_index} 与 skeleton 对不上")
            candidates = cell.get("candidates")
            if (
                not isinstance(candidates, list)
                or len(candidates) != int(cell.get("candidate_count", -1))
            ):
                raise ValueError(f"{unit.unit_key}: cell {cell_index} candidate_count 不一致")
            page, system = cell_page_system[cell_index]
            spacing = float(cell.get("spacing", 0.0))
            for item in candidates:
                if not isinstance(item, dict):
                    raise ValueError(f"{unit.unit_key}: 候选条目非 object")
                if item.get("source", "tab") != "tab" or item.get("source_group", "tab") != "tab":
                    raise ValueError(f"{unit.unit_key}: TAB 候选 source/source_group 字段不符")
                bbox = _validate_bbox(item, f"{unit.unit_key}/cell{cell_index}")
                mask_full = _resolve_mask_inside(export_dir, item.get("mask_path"), unit.unit_key)
                context_fields = _resolve_context(
                    out_root, export_dir, item, f"{unit.unit_key}/cell{cell_index}", bbox
                )
                gray_fields = _resolve_gray(
                    out_root,
                    export_dir,
                    item,
                    f"{unit.unit_key}/cell{cell_index}",
                    int(item["width"]),
                    int(item["height"]),
                    schema_version,
                )
                glyph_index = int(item["glyph_index"])
                records.append(
                    {
                        "candidate_id": f"{unit.unit_key}:c{cell_index}:g{glyph_index}",
                        "export_id": f"c{cell_index}_g{glyph_index}",
                        "unit": unit.unit_id,
                        "unit_key": unit.unit_key,
                        "cls": unit.cls,
                        "instrument": unit.instrument,
                        "source": "tab",
                        "source_group": "tab",
                        "page": page,
                        "system": system,
                        "cell_index": cell_index,
                        "tab_line_index": int(item["tab_line_index"]),
                        "string": int(item["string"]),
                        "bbox": bbox,
                        "width": int(item["width"]),
                        "height": int(item["height"]),
                        "coord_space": "tab_input",
                        "spacing": spacing,
                        "mask_path": mask_full.relative_to(out_root.resolve()).as_posix(),
                        "mask_sha256": sha256_file(mask_full),
                        **context_fields,
                        **gray_fields,
                        "export_schema_version": schema_version,
                        "product_commit": prov["product_commit"],
                        "product_exe_sha256": prov["product_exe_sha256"],
                        "config_sha256": prov["config_sha256"],
                    }
                )
                tab_count += 1

    if "non_tab" in groups:
        nontab_dir = export_dir / "nontab_items"
        item_paths = (
            sorted(nontab_dir.glob("*.json"), key=lambda p: p.name) if nontab_dir.is_dir() else []
        )
        for item_path in item_paths:
            item = load_json_object(item_path)
            ctx = f"{unit.unit_key}/{item_path.name}"
            schema_version = item.get("schema_version")
            if (
                schema_version not in EXPORT_SCHEMA_VERSIONS
                or item.get("kind") != "nontab_glyph_training_item"
                or item.get("coord_space") != "skeleton_virtual_page"
                or item.get("bbox_format") != "[x, y, x1, y1]"
                or item.get("mask_ink_value") != 255
            ):
                raise ValueError(f"{ctx}: nontab 导出 schema/coord_space 不符")
            if schema_version == 3 and item.get("gray_polarity") != "ink_dark":
                raise ValueError(f"{ctx}: nontab 导出缺 gray_polarity=ink_dark")
            source = item.get("source")
            if not isinstance(source, str) or source not in NONTAB_SOURCES:
                raise ValueError(f"{ctx}: 未知 non_tab source={source!r}")
            if item.get("source_group", "non_tab") != "non_tab":
                raise ValueError(f"{ctx}: source_group 应为 non_tab")
            export_id = item.get("export_id")
            if not isinstance(export_id, str) or not export_id:
                raise ValueError(f"{ctx}: export_id 缺失或非法")
            for key in ("page", "system_index", "cell_index"):
                if isinstance(item.get(key), bool) or not isinstance(item.get(key), int):
                    raise ValueError(f"{ctx}: 字段 {key} 必须是整数")
            page = int(item["page"])
            system = int(item["system_index"])
            cell_index = int(item["cell_index"])
            # page 与 skeleton.json 同为 0 起、system/system_index 同为 1 起：交叉核验一致性
            if cell_index > 0 and cell_index in cell_page_system:
                exp_page, exp_sys = cell_page_system[cell_index]
                if page != exp_page or system != exp_sys:
                    raise ValueError(f"{ctx}: page/system 与 skeleton measures 不符")
            if system in system_page and system_page[system] != page:
                raise ValueError(f"{ctx}: page 与 skeleton systems 不符")
            bbox = _validate_bbox(item, ctx)
            mask_full = _resolve_mask_inside(export_dir, item.get("mask_path"), ctx)
            context_fields = _resolve_context(out_root, export_dir, item, ctx, bbox)
            gray_fields = _resolve_gray(
                out_root,
                export_dir,
                item,
                ctx,
                int(item["width"]),
                int(item["height"]),
                schema_version,
            )
            records.append(
                {
                    "candidate_id": f"{unit.unit_key}:{export_id}",
                    "export_id": export_id,
                    "unit": unit.unit_id,
                    "unit_key": unit.unit_key,
                    "cls": unit.cls,
                    "instrument": unit.instrument,
                    "source": source,
                    "source_group": "non_tab",
                    "page": page,
                    "system": system,
                    "cell_index": cell_index,
                    "tab_line_index": -1,
                    "string": 0,
                    "bbox": bbox,
                    "width": int(item["width"]),
                    "height": int(item["height"]),
                    "coord_space": "skeleton_virtual_page",
                    "spacing": 0.0,
                    "mask_path": mask_full.relative_to(out_root.resolve()).as_posix(),
                    "mask_sha256": sha256_file(mask_full),
                    **context_fields,
                    **gray_fields,
                    "export_schema_version": schema_version,
                    "product_commit": prov["product_commit"],
                    "product_exe_sha256": prov["product_exe_sha256"],
                    "config_sha256": prov["config_sha256"],
                }
            )
            nontab_count += 1

    records.sort(key=record_sort_key)
    unit_row = {
        "unit_key": unit.unit_key,
        "cls": unit.cls,
        "instrument": unit.instrument,
        "cells_with_json": len(cell_files) if "tab" in groups else 0,
        "tab_candidates": tab_count,
        "non_tab_candidates": nontab_count,
        "candidates": len(records),
    }
    return records, unit_row


def summarize_records(records: list[dict[str, Any]]) -> dict[str, Any]:
    by_cls: dict[str, int] = {}
    by_instrument: dict[str, int] = {}
    by_cls_instrument: dict[str, int] = {}
    by_source_group: dict[str, int] = {g: 0 for g in SOURCE_GROUPS}
    by_source: dict[str, int] = {}
    tab_unassigned_string = 0
    for r in records:
        by_cls[r["cls"]] = by_cls.get(r["cls"], 0) + 1
        inst = r["instrument"]
        by_instrument[inst] = by_instrument.get(inst, 0) + 1
        key = f"{r['cls']}/{inst}"
        by_cls_instrument[key] = by_cls_instrument.get(key, 0) + 1
        sg = r.get("source_group", "tab")
        by_source_group[sg] = by_source_group.get(sg, 0) + 1
        src = r.get("source", "tab")
        by_source[src] = by_source.get(src, 0) + 1
        if sg == "tab" and r["string"] <= 0:
            tab_unassigned_string += 1
    return {
        "total_candidates": len(records),
        "by_source_group": dict(sorted(by_source_group.items())),
        "by_source": dict(sorted(by_source.items())),
        "by_cls": dict(sorted(by_cls.items())),
        "by_instrument": dict(sorted(by_instrument.items())),
        "by_cls_instrument": dict(sorted(by_cls_instrument.items())),
        "tab_candidates_without_string": tab_unassigned_string,
    }


def _paint_mask_tiles(
    out_root: Path, sample: list[dict[str, Any]], label_fn: Any, tile_w: int, out_path: Path
) -> Path:
    from PIL import Image, ImageDraw

    cols = 16
    rows_n = (len(sample) + cols - 1) // cols
    tile_h = tile_w + 24
    sheet = Image.new("RGB", (cols * tile_w, rows_n * tile_h), (255, 255, 255))
    draw = ImageDraw.Draw(sheet)
    for idx, rec in enumerate(sample):
        gx, gy = (idx % cols) * tile_w, (idx // cols) * tile_h
        mask = Image.open(out_root / rec["mask_path"]).convert("L")
        # 黑墨白底显示：mask PNG 中 255 为墨，反色便于目视
        bw = mask.point(lambda v: 0 if v >= 128 else 255)
        bw.thumbnail((tile_w - 8, tile_h - 24))
        sheet.paste(bw.convert("RGB"), (gx + 4 + (tile_w - 8 - bw.width) // 2, gy + 4))
        draw.text((gx + 3, gy + tile_h - 18), label_fn(rec), fill=(0, 0, 0))
    sheet.save(out_path)
    return out_path


def write_contact_sheet(out_root: Path, records: list[dict[str, Any]], sample_n: int) -> Path | None:
    if sample_n <= 0 or not records:
        return None
    step = max(1, len(records) // sample_n)
    sample = records[::step][:sample_n]
    return _paint_mask_tiles(
        out_root,
        sample,
        lambda r: f"{r['cls']}:{r['cell_index']}:{r['string']}",
        72,
        out_root / "contact_sheet_sample.png",
    )


def write_nontab_contact_sheet(
    out_root: Path, records: list[dict[str, Any]], sample_n: int = 240
) -> Path | None:
    """生成 non_tab 专用分层抽样拼图（按细 source 轮转抽样，避免小源被 tuplet 淹没）。"""
    nontab = [r for r in records if r.get("source_group") == "non_tab"]
    if sample_n <= 0 or not nontab:
        return None
    buckets: dict[str, list[dict[str, Any]]] = {}
    for r in sorted(nontab, key=record_sort_key):
        buckets.setdefault(r["source"], []).append(r)
    for src, items in buckets.items():
        step = max(1, len(items) // max(1, sample_n))
        buckets[src] = items[::step][:sample_n]
    sample: list[dict[str, Any]] = []
    cursor = 0
    sources = sorted(buckets)
    while len(sample) < sample_n and sources:
        progressed = False
        for src in sources:
            if cursor < len(buckets[src]):
                sample.append(buckets[src][cursor])
                progressed = True
                if len(sample) >= sample_n:
                    break
        if not progressed:
            break
        cursor += 1
    return _paint_mask_tiles(
        out_root,
        sample,
        lambda r: f"{NONTAB_SHORT_TAGS.get(r['source'], 'nt')}:{r['cls']}:p{r['page']}",
        84,
        out_root / "contact_sheet_nontab.png",
    )


def write_dataset_outputs(
    out_root: Path,
    records: list[dict[str, Any]],
    unit_rows: list[dict[str, Any]],
    failed: list[dict[str, str]],
    provenance: dict[str, Any],
    source_groups: tuple[str, ...] = SOURCE_GROUPS,
) -> None:
    seen_ids: set[str] = set()
    for r in records:
        cid = r["candidate_id"]
        if cid in seen_ids:
            raise ValueError(f"重复 candidate_id（拒绝静默去重）: {cid}")
        seen_ids.add(cid)

    out_root.mkdir(parents=True, exist_ok=True)
    manifest_path = out_root / "manifest.jsonl"
    lines = [json.dumps(r, ensure_ascii=False, sort_keys=True) for r in records]
    manifest_path.write_text(
        ("\n".join(lines) + "\n") if lines else "", encoding="utf-8", newline="\n"
    )
    manifest_sha = sha256_file(manifest_path)
    summary_stats = summarize_records(records)

    meta = {
        "dataset_version": "printed_digits_candidates_v2",
        "task": "printed_digits_0_9_plus_X",
        "label_status": "unlabeled_candidates_only",
        "class_order": TARGET_CLASS_ORDER,
        "class_index_x": 10,
        "source_groups": list(_normalize_source_groups(source_groups)),
        "source_group_rule": (
            "source_group 只分 tab / non_tab 两组，仅用于分层统计与组平衡加权对照；"
            "细 source 仅作追溯元数据，两者均不作为模型输入特征。按 unit 切分 train/holdout。"
        ),
        "notes": (
            "当前为实验准备阶段的未贴标候选集（仅提取、不依赖 truth）。0–9 与闷音 X 为同一 11 类"
            "统一模型的目标类别（X 索引 10，绝不进 other）。page 与 skeleton.json 同为 0 起，"
            "system 为 1 起。标签后续经 truth 对齐与二审产生。"
        ),
        "provenance": provenance,
        "manifest_file": "manifest.jsonl",
        "manifest_sha256": manifest_sha,
        "total_candidates": summary_stats["total_candidates"],
        "units_ok": len(unit_rows),
        "units_failed": len(failed),
    }
    _write_json(out_root / "dataset_meta.json", meta)
    summary_payload = {
        "dataset_meta": {k: meta[k] for k in ("dataset_version", "label_status", "manifest_sha256")},
        "stats": summary_stats,
        "units": sorted(unit_rows, key=lambda u: u["unit_key"]),
        "failed_units": sorted(failed, key=lambda f: f["unit_key"]),
    }
    _write_json(out_root / "dataset_summary.json", summary_payload)

    total = summary_stats["total_candidates"]
    tab_n = summary_stats["by_source_group"].get("tab", 0)
    nontab_n = summary_stats["by_source_group"].get("non_tab", 0)
    sg_rows = []
    for g, n in summary_stats["by_source_group"].items():
        pct = 100.0 * n / max(1, total)
        meaning = "TAB 品数/闷音候选" if g == "tab" else "非 TAB（宽版五细源合并）"
        sg_rows.append(f"| {g} | {meaning} | {n} | {pct:.2f}% |")

    fine_rows = []
    for s, n in summary_stats["by_source"].items():
        grp = "tab" if s == "tab" else "non_tab"
        fine_rows.append(f"| {s} | {grp} | {n} |")

    inst_rows = []
    for k, v in summary_stats["by_cls_instrument"].items():
        parts = k.split("/")
        inst_rows.append(f"| {parts[0]} | {parts[1]} | {v} |")

    unit_md_rows = []
    for u in sorted(unit_rows, key=lambda u: u["unit_key"]):
        unit_md_rows.append(
            f"| {u['unit_key']} | {u['cells_with_json']} | {u.get('tab_candidates', 0)} "
            f"| {u.get('non_tab_candidates', 0)} | {u['candidates']} |"
        )

    commit = provenance["product_commit"]
    dirty = provenance["product_dirty"]
    exe_sha = provenance["product_exe_sha256"]
    cfg_sha = provenance["config_sha256"]
    md = [
        "# Printed Digits（0–9 + X）全来源候选提取盘点（未贴标签）",
        "",
        f"- 候选总数：**{total}**（tab={tab_n}，non_tab={nontab_n}）；成功单元：{len(unit_rows)}；失败单元：{len(failed)}。",
        f"- 产品 commit：'{commit}'（dirty={dirty}），exe sha256：'{exe_sha}'",
        f"- 配置哈希：'{cfg_sha}'；'manifest.jsonl' sha256：'{manifest_sha}'",
        "- 说明：本表是未标注候选数，不是已标注数字数；source_group 只分 tab / non_tab 两组用于分层评估与组平衡对照，细 source 仅作元数据（不作输入特征）。标签后续由 truth 对齐 + 二审产生。",
        "",
        "## 按 source_group 分布",
        "",
        "| source_group | 含义 | 候选数 | 占比 |",
        "|---|---|---:|---:|",
        *sg_rows,
        "",
        "## 按细 source 分布（元数据）",
        "",
        "| source | source_group | 候选数 |",
        "|---|---|---:|",
        *fine_rows,
        "",
        "## 按 P/V 与乐器分布",
        "",
        "| 类别 | 乐器 | 候选数 |",
        "|---|---|---:|",
        *inst_rows,
        "",
        "## 逐单元候选数",
        "",
        "| 单元 | cells JSON 数 | tab 候选数 | non_tab 候选数 | 合计候选数 |",
        "|---|---:|---:|---:|---:|",
        *unit_md_rows,
    ]
    if failed:
        md += ["", "## 失败单元", "", "| 单元 | 错误 |", "|---|---|"] + [
            f"| {f['unit_key']} | {f['error']} |" for f in failed
        ]
    (out_root / "dataset_summary.md").write_text("\n".join(md) + "\n", encoding="utf-8", newline="\n")



def compute_timesig_exclusions(
    out_root: Path,
    unit: UnitSpec,
    run_info: dict[str, Any],
    records: list[dict[str, Any]],
) -> dict[str, str]:
    """按产品 skeleton.json 已定位的拍号几何框计算应排除的 candidate_id（不检测几何、不改原清单）。

    返回 '{candidate_id: reason}'，reason 取 'sg_time' / 'ts_event_center' / 'header_time_zone'。
    拍号及其局部碎片在后续标签/子集阶段归 'excluded_timesig'（既不标 0–9/X，也不标 other 负样本）。
    坐标纪律：'tab_input' 局部 bbox 先加 'tab_box' 偏移换算到 'skeleton_virtual_page' 再比较，
    禁止把格内局部坐标直接和页面坐标比较；skeleton 的 'page' 字段（1 起）统一转为 0 起与清单对齐。
    """
    sk_path = (out_root / run_info["dump_dir_rel"] / "skeleton" / "skeleton.json").resolve()
    sk = load_json_object(sk_path)
    meta = sk.get("meta", {})
    sg_time: list[tuple[int, list[int]]] = []
    for g in meta.get("signature_glyphs", []):
        if isinstance(g, dict) and g.get("kind") == "time" and isinstance(g.get("box"), list):
            sg_time.append((int(g["page"]) - 1, [int(v) for v in g["box"]]))
    ev_time: list[tuple[int, list[int], int]] = []
    for ev in meta.get("time_sig_events", []):
        if isinstance(ev, dict) and isinstance(ev.get("box"), list) and ev["box"]:
            ev_time.append(
                (
                    int(ev.get("page", 1)) - 1,
                    [int(v) for v in ev["box"]],
                    int(ev.get("system", -1)),
                )
            )

    measures = sk.get("measures", [])
    m_by_id = {int(m["index"]): m for m in measures if isinstance(m, dict) and "index" in m}
    zones: list[tuple[int, list[int]]] = []
    staff_bands: dict[tuple[int, int], tuple[int, int]] = {}
    for sysm in sk.get("systems", []):
        if not isinstance(sysm, dict):
            continue
        s_page = next((m["page"] for m in measures if m.get("system") == sysm.get("index")), None)
        if s_page is None:
            continue
        system_index = int(sysm.get("index", -1))
        for row in sysm.get("rows", []):
            if not isinstance(row, dict) or row.get("kind") != "staff" or not row.get("lines"):
                continue
            cr = int(row.get("clef_key_right", 0) or 0)
            tr = int(row.get("time_right", 0) or row.get("header_right", 0) or 0)
            lines = row["lines"]
            y0, y1 = int(min(lines)), int(max(lines))
            staff_bands.setdefault((int(s_page), system_index), (y0, y1))
            if tr > cr > 0:
                zones.append((int(s_page), [cr, y0, tr, y1]))

    def inter_area(a: list[int], b: list[int]) -> int:
        w = max(0, min(a[2], b[2]) - max(a[0], b[0]))
        h = max(0, min(a[3], b[3]) - max(a[1], b[1]))
        return w * h

    excluded: dict[str, str] = {}
    for r in records:
        cid = r["candidate_id"]
        raw_b = r["bbox"]
        if r["coord_space"] == "skeleton_virtual_page":
            b = list(raw_b)
        elif r["coord_space"] == "tab_input":
            m = m_by_id.get(int(r["cell_index"]))
            if m is None or not m.get("tab_box"):
                raise ValueError(f"{cid}: 缺少 tab_box 无法换算 tab_input 坐标到页面坐标")
            tb0 = m["tab_box"]
            b = [tb0[0] + raw_b[0], tb0[1] + raw_b[1], tb0[0] + raw_b[2], tb0[1] + raw_b[3]]
            tby0, tby1 = int(tb0[1]), int(tb0[3])
            if not (tby0 - 80 <= b[1] and b[3] <= tby1 + 80):
                raise ValueError(f"{cid}: tab_input 换算后越出 tab_box 合理范围（坐标系异常）")
        else:
            raise ValueError(f"{cid}: 未知 coord_space {r['coord_space']}")

        page = int(r["page"])
        cx = (b[0] + b[2]) / 2.0
        cy = (b[1] + b[3]) / 2.0
        self_area = max(1, (b[2] - b[0]) * (b[3] - b[1]))
        reason: str | None = None
        for p0, tb in sg_time:
            if page != p0:
                continue
            if (tb[0] <= cx <= tb[2] and tb[1] <= cy <= tb[3]) or inter_area(b, tb) >= 0.3 * self_area:
                reason = "sg_time"
                break
        if reason is None:
            for p0, tb, event_system in ev_time:
                if page != p0 or not (tb[0] <= cx <= tb[2]):
                    continue
                # 只排除落在该拍号事件所属谱表纵带内的候选；否则会把拍号上方的
                # 印刷小节号（如 ishizue_no_kakan 第 117 小节的“1”）误当拍号。
                band = staff_bands.get((p0, event_system))
                if band is None or not (band[0] <= cy <= band[1]):
                    continue
                if tb[1] <= cy <= tb[3]:
                    reason = "ts_event_center"
                    break
        if reason is None:
            for p0, zb in zones:
                if page == p0 and zb[0] <= cx <= zb[2] and zb[1] <= cy <= zb[3]:
                    reason = "header_time_zone"
                    break
        if reason is not None:
            excluded[cid] = reason
    return excluded


def write_timesig_exclusions(
    out_root: Path,
    exclusions: list[dict[str, str]],
) -> Path:
    """写独立拍号排除清单 timesig_exclusions.json（不改动 manifest.jsonl）。"""
    rows = sorted(exclusions, key=lambda e: e["candidate_id"])
    payload = {
        "schema_version": 1,
        "kind": "printed_digits_timesig_exclusions",
        "label_rule": "excluded_timesig：拍号及其局部碎片既不标 0–9/X 正类，也不标 other 负样本；从训练与主指标排除并单独计数",
        "count": len(rows),
        "excluded": rows,
    }
    path = out_root / "timesig_exclusions.json"
    _write_json(path, payload)
    return path


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="提取全部 P/V 单元的 0–9+X 候选数据（含 tab 与 non_tab，不含标签）"
    )
    parser.add_argument("--product-root", type=Path, default=REPO_ROOT.parent / "AIAOMR")
    parser.add_argument("--exe", type=Path, default=None)
    parser.add_argument("--out", type=Path, default=REPO_ROOT / "build/tmp/training/printed_digits")
    parser.add_argument("--classes", nargs="+", default=["P", "V"], choices=["P", "V"])
    parser.add_argument(
        "--source-groups",
        nargs="+",
        default=["tab", "non_tab"],
        choices=["tab", "non_tab"],
        help="纳入清单的来源分组（默认 tab 和 non_tab 都纳入）",
    )
    parser.add_argument("--units", nargs="*", default=None, help="可选 unit_key 子集（如 P/bass/kletka）")
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--timeout", type=float, default=600.0, help="单单元 CLI 超时秒数")
    parser.add_argument(
        "--from-existing",
        action="store_true",
        help="不重跑产品 CLI，仅从 out/raw 下已有且 provenance 一致的导出重建 manifest",
    )
    parser.add_argument("--contact-sheet-n", type=int, default=240, help="抽样 contact sheet 张数，0=不生成")
    args = parser.parse_args(argv)

    if args.workers < 1:
        raise ValueError("--workers 必须 >= 1")
    product_root = args.product_root.resolve()
    exe = (args.exe or (product_root / "build/ninja/src/cli/aiaomr.exe")).resolve()
    out_root = args.out.resolve()
    selected_groups = _normalize_source_groups(args.source_groups)

    units = discover_units(product_root / "assessment", tuple(args.classes))
    if args.units is not None:
        by_key = {u.unit_key: u for u in units}
        unknown = sorted(set(args.units) - set(by_key))
        if unknown:
            raise ValueError(f"--units 指定了不存在的 unit_key: {unknown}")
        units = sorted((by_key[k] for k in args.units), key=lambda u: u.unit_key)

    provenance = compute_provenance(product_root, exe)
    print(
        f"发现 {len(units)} 个待提取单元（产品 commit {provenance['product_commit'][:10]}，"
        f"exe sha256 {provenance['product_exe_sha256'][:12]}...）"
    )

    ok_runs: list[dict[str, Any]] = []
    failed: list[dict[str, str]] = []
    if args.from_existing:
        for unit in units:
            raw_root = out_root / "raw" / unit.unit_key
            info_path = raw_root / "run_info.json"
            info = load_json_object(info_path)
            if info.get("provenance") != provenance:
                raise ValueError(
                    f"{unit.unit_key} 的已有导出 provenance 与当前产品不一致，请去掉 --from-existing 重跑"
                )
            if int(info.get("exit_code", -1)) != 0:
                failed.append({"unit_key": unit.unit_key, "error": f"先前 CLI exit={info['exit_code']}"})
            else:
                ok_runs.append({"unit": unit, "run_info": info})
    else:
        with concurrent.futures.ThreadPoolExecutor(max_workers=args.workers) as pool:
            futures = {
                pool.submit(
                    run_single_unit, u, product_root, exe, out_root, provenance, args.timeout
                ): u
                for u in units
            }
            for fut in concurrent.futures.as_completed(futures):
                u = futures[fut]
                try:
                    res = fut.result()
                    ok_runs.append(res)
                    print(f"[OK] {u.unit_key} ({res['duration_s']}s)", flush=True)
                except Exception as exc:  # 收集所有单元失败原因写入报告后统一非零退出
                    failed.append({"unit_key": u.unit_key, "error": f"{type(exc).__name__}: {exc}"})
                    print(f"[FAIL] {u.unit_key}: {exc}", flush=True)

    ok_runs.sort(key=lambda r: r["unit"].unit_key)
    all_records: list[dict[str, Any]] = []
    unit_rows: list[dict[str, Any]] = []
    for run in ok_runs:
        recs, row = build_manifest(out_root, run["unit"], run["run_info"], selected_groups)
        all_records.extend(recs)
        unit_rows.append(row)
    all_records.sort(key=record_sort_key)

    write_dataset_outputs(out_root, all_records, unit_rows, failed, provenance, selected_groups)
    excl_rows: list[dict[str, str]] = []
    run_info_by_key = {r['unit'].unit_key: r['run_info'] for r in ok_runs}
    recs_by_unit: dict[str, list[dict[str, Any]]] = {}
    for r in all_records:
        recs_by_unit.setdefault(r['unit_key'], []).append(r)
    for unit in units:
        urecs = recs_by_unit.get(unit.unit_key, [])
        if unit.unit_key not in run_info_by_key or not urecs:
            continue
        emap = compute_timesig_exclusions(out_root, unit, run_info_by_key[unit.unit_key], urecs)
        for r in urecs:
            cid = r['candidate_id']
            if cid in emap:
                excl_rows.append(
                    {
                        'candidate_id': cid,
                        'unit_key': unit.unit_key,
                        'source': r['source'],
                        'source_group': r['source_group'],
                        'reason': emap[cid],
                    }
                )
    ts_path = write_timesig_exclusions(out_root, excl_rows)
    sheet = write_contact_sheet(out_root, all_records, args.contact_sheet_n)
    nontab_sheet = write_nontab_contact_sheet(out_root, all_records, max(240, args.contact_sheet_n))
    stats = summarize_records(all_records)
    print(
        f"候选总数={stats['total_candidates']}（by_source_group={stats['by_source_group']}），"
        f"成功单元={len(unit_rows)}，失败单元={len(failed)}"
    )
    print(f"输出目录：{out_root}；manifest sha256={sha256_file(out_root / 'manifest.jsonl')[:16]}...")
    if sheet is not None:
        print(f"抽样 contact sheet：{sheet}")
    if nontab_sheet is not None:
        print(f"non_tab 抽样 contact sheet：{nontab_sheet}")
    print(f"拍号区域排除清单（不改 manifest）：{ts_path}（{len(excl_rows)} 个候选）")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
