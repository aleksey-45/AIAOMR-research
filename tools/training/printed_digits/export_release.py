"""Build the printed-digits release in the MNIST-style IDX layout.

The release has three views from the same first-pass snapshot:
  * original/: full candidate pool with native binary masks, contexts, manifest,
    first-pass labels and exclusions;
  * clean/: 11-class positive glyphs (0-9 + X) in IDX files, split by unit into
    train / test / external;
  * dedup/: one row per unique normalized 16x24 image. If an image appears in
    several sets, the earliest set (train, test, external) keeps the lowest
    candidate id; test therefore contains only test glyphs absent from train.
"""

from __future__ import annotations

import argparse
import csv
import gzip
import hashlib
import io
import json
import math
import shutil
import struct
import zipfile
from collections import Counter
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image

REPO_ROOT = Path(__file__).resolve().parents[3]
DEFAULT_DATA_ROOT = REPO_ROOT / "build/tmp/training/printed_digits"
DEFAULT_OUT = DEFAULT_DATA_ROOT / "release/printed-digits"
LICENSE_PATH = Path(__file__).resolve().parent / "LICENSE-DATA"

CLASS_ORDER = ["0", "1", "2", "3", "4", "5", "6", "7", "8", "9", "X"]
CLASS_INDEX = {label: index for index, label in enumerate(CLASS_ORDER)}
POSITIVE_LABELS = set(CLASS_ORDER)
CANVAS_WIDTH = 16
CANVAS_HEIGHT = 24
HOLD_OUT_UNITS = (
    "P/bass/black_shout",
    "P/bass/go_go_maniac",
    "P/bass/night_dancer",
)
ASIDE_UNITS = (
    "P/bass/gallery_without_tab",
    "P/bass/slur_tie_slide_stress",
    "P/piano/parade",
)
SPLIT_ORDER = ("train", "test", "external")
SPLIT_PRIORITY = {split: index for index, split in enumerate(SPLIT_ORDER)}
KERNEL = tuple(np.float32(value / 16.0) for value in (1, 4, 6, 4, 1))
_WEIGHT_CACHE: dict[tuple[int, int], np.ndarray] = {}


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def load_jsonl(path: Path) -> list[dict[str, Any]]:
    rows = []
    for lineno, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
        if not line.strip():
            continue
        try:
            rows.append(json.loads(line))
        except json.JSONDecodeError as exc:
            raise ValueError(f"{path}:{lineno}: invalid JSON: {exc}") from exc
    return rows


def assign_splits(units: list[str]) -> tuple[dict[str, list[str]], list[str]]:
    p_units = [unit for unit in units if unit.startswith("P/")]
    v_units = [unit for unit in units if unit.startswith("V/")]
    unknown = sorted(set(units) - set(p_units) - set(v_units))
    if unknown:
        raise ValueError(f"units must start with P/ or V/: {unknown[:5]}")
    missing = sorted((set(HOLD_OUT_UNITS) | set(ASIDE_UNITS)) - set(units))
    if missing:
        raise ValueError(f"configured units missing from manifest: {missing}")
    train = sorted(
        unit for unit in p_units if unit not in HOLD_OUT_UNITS and unit not in ASIDE_UNITS
    )
    splits = {
        "train": train,
        "test": sorted(HOLD_OUT_UNITS),
        "external": sorted(v_units),
    }
    return splits, sorted(ASIDE_UNITS)


def pixel_hash(image: np.ndarray) -> str:
    """Hash a normalized uint8 24x16 image; this is the deduplication key."""
    return hashlib.sha256(np.ascontiguousarray(image).tobytes(order="C")).hexdigest()


def assert_pixel_labels_consistent(items: list[tuple[str, str, str]]) -> None:
    """Fail loud when two identical normalized images carry different labels."""
    seen: dict[str, tuple[str, str]] = {}
    for digest, label, candidate_id in items:
        previous = seen.get(digest)
        if previous is None:
            seen[digest] = (label, candidate_id)
        elif previous[0] != label:
            raise ValueError(
                "identical normalized image has conflicting labels: "
                f"{previous[1]}={previous[0]!r}, {candidate_id}={label!r} "
                f"(pixel sha256 {digest})"
            )


def deduplicate_pixel_rows(
    rows: list[dict[str, Any]],
    pixel_hashes: list[str],
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Plan the dedup view from clean rows and their pixel hashes (IDX order).

    One representative per exact normalized image. If an image occurs in more
    than one set, the earliest set wins (train, then test, then external), and
    the lowest candidate_id within that set is the representative.
    """
    if len(rows) != len(pixel_hashes):
        raise ValueError("rows and pixel_hashes differ in length")
    groups: dict[str, list[tuple[int, dict[str, Any]]]] = {}
    for index, (row, digest) in enumerate(zip(rows, pixel_hashes, strict=True)):
        groups.setdefault(digest, []).append((index, row))

    kept: list[dict[str, Any]] = []
    rows_in_clean = {split: 0 for split in SPLIT_ORDER}
    kept_counts = {split: 0 for split in SPLIT_ORDER}
    for digest, members in groups.items():
        labels = {row["label"] for _, row in members}
        if len(labels) != 1:
            raise ValueError(
                "identical normalized image has conflicting labels: "
                + ", ".join(f"{row['candidate_id']}={row['label']!r}" for _, row in members)
                + f" (pixel sha256 {digest})"
            )
        sets = sorted({row["set"] for _, row in members}, key=SPLIT_PRIORITY.__getitem__)
        winner_set = sets[0]
        candidates = [(row, index) for index, row in members if row["set"] == winner_set]
        row, _candidate_index = min(candidates, key=lambda item: item[0]["candidate_id"])
        copy = dict(row)
        copy["_src_row"] = int(row["row"])
        copy["dedup_group_size"] = len(members)
        copy["dedup_group_sets"] = "+".join(sets)
        kept.append(copy)
        for split in sets:
            rows_in_clean[split] += sum(1 for _, member in members if member["set"] == split)
        kept_counts[winner_set] += 1

    def pair_overlap(first: str, second: str) -> dict[str, int]:
        hashes = [
            digest
            for digest, members in groups.items()
            if {first, second} <= {row["set"] for _, row in members}
        ]
        return {
            "groups": len(hashes),
            f"{first}_rows": sum(
                1
                for digest in hashes
                for _, row in groups[digest]
                if row["set"] == first
            ),
            f"{second}_rows": sum(
                1
                for digest in hashes
                for _, row in groups[digest]
                if row["set"] == second
            ),
        }

    stats = {
        "total_groups": len(groups),
        "rows_in_clean": rows_in_clean,
        "kept": kept_counts,
        "dropped": {split: rows_in_clean[split] - kept_counts[split] for split in SPLIT_ORDER},
        "pairs": {
            "train_test": pair_overlap("train", "test"),
            "train_external": pair_overlap("train", "external"),
            "test_external": pair_overlap("test", "external"),
        },
    }
    return kept, stats


def _area_weights(src: int, dst: int) -> np.ndarray:
    key = (src, dst)
    cached = _WEIGHT_CACHE.get(key)
    if cached is not None:
        return cached
    matrix = np.zeros((dst, src), dtype=np.float64)
    for out_index in range(dst):
        start = out_index * src / dst
        end = (out_index + 1) * src / dst
        first = int(math.floor(start))
        last = min(src, int(math.ceil(end)))
        for src_index in range(first, last):
            overlap = min(src_index + 1.0, end) - max(float(src_index), start)
            if overlap > 0.0:
                matrix[out_index, src_index] = overlap / (end - start)
    _WEIGHT_CACHE[key] = matrix
    return matrix


def _normalize_ink(ink: np.ndarray, source_desc: str) -> np.ndarray:
    """Area-average letterbox into 16x24 (ink bright 0..1), then 5-tap blur."""
    src_h, src_w = ink.shape
    if src_h <= 0 or src_w <= 0:
        raise ValueError(f"{source_desc}: empty glyph crop")
    scale = min(CANVAS_WIDTH / src_w, CANVAS_HEIGHT / src_h)
    resized_w = max(1, min(CANVAS_WIDTH, int(math.floor(src_w * scale + 0.5))))
    resized_h = max(1, min(CANVAS_HEIGHT, int(math.floor(src_h * scale + 0.5))))
    resized = _area_weights(src_h, resized_h) @ ink @ _area_weights(src_w, resized_w).T
    canvas = np.zeros((CANVAS_HEIGHT, CANVAS_WIDTH), dtype=np.float32)
    offset_x = (CANVAS_WIDTH - resized_w) // 2
    offset_y = (CANVAS_HEIGHT - resized_h) // 2
    canvas[
        offset_y : offset_y + resized_h, offset_x : offset_x + resized_w
    ] = resized.astype(np.float32)
    padded = np.pad(canvas, ((0, 0), (2, 2)), mode="edge")
    horizontal = np.zeros_like(canvas)
    for index, weight in enumerate(KERNEL):
        horizontal += weight * padded[:, index : index + CANVAS_WIDTH]
    padded = np.pad(horizontal, ((2, 2), (0, 0)), mode="edge")
    blurred = np.zeros_like(horizontal)
    for index, weight in enumerate(KERNEL):
        blurred += weight * padded[index : index + CANVAS_HEIGHT, :]
    quantized = np.floor(blurred * np.float32(255.0) + np.float32(0.5))
    return np.clip(quantized, 0, 255).astype(np.uint8)


def normalize_mask(mask_path: Path, expected_width: int, expected_height: int) -> np.ndarray:
    """Binary-mask fallback for v2 snapshots (ink=255, paper=0 -> ink bright)."""
    with Image.open(mask_path) as source:
        if source.size != (expected_width, expected_height):
            raise ValueError(
                f"{mask_path}: size {source.size} != manifest "
                f"({expected_width}, {expected_height})"
            )
        pixels = np.asarray(source.convert("L"), dtype=np.uint8)
    return _normalize_ink((pixels >= 128).astype(np.float64), str(mask_path))


def normalize_gray(gray_path: Path, expected_width: int, expected_height: int) -> np.ndarray:
    """Grayscale glyph crop (page polarity: ink dark, paper bright) -> ink-bright 16x24."""
    with Image.open(gray_path) as source:
        if source.size != (expected_width, expected_height):
            raise ValueError(
                f"{gray_path}: size {source.size} != manifest "
                f"({expected_width}, {expected_height})"
            )
        gray = np.asarray(source.convert("L"), dtype=np.float64)
    return _normalize_ink((255.0 - gray) / 255.0, str(gray_path))


def _write_gzip(path: Path, payload: bytes) -> None:
    buffer = io.BytesIO()
    with gzip.GzipFile(
        filename="", mode="wb", fileobj=buffer, compresslevel=9, mtime=0
    ) as handle:
        handle.write(payload)
    path.write_bytes(buffer.getvalue())


def write_idx_images(path: Path, images: np.ndarray) -> None:
    if images.dtype != np.uint8 or images.ndim != 3:
        raise ValueError(f"{path}: images must be uint8 (N, H, W)")
    count, height, width = images.shape
    header = struct.pack(">IIII", 2051, count, height, width)
    _write_gzip(path, header + images.tobytes(order="C"))


def write_idx_labels(path: Path, labels: np.ndarray) -> None:
    if labels.dtype != np.uint8 or labels.ndim != 1:
        raise ValueError(f"{path}: labels must be uint8 (N,)")
    header = struct.pack(">II", 2049, labels.shape[0])
    _write_gzip(path, header + labels.tobytes(order="C"))


def read_idx_images(path: Path) -> np.ndarray:
    data = gzip.decompress(path.read_bytes())
    magic, count, height, width = struct.unpack(">IIII", data[:16])
    if magic != 2051:
        raise ValueError(f"{path}: bad IDX image magic {magic}")
    expected = 16 + count * height * width
    if len(data) != expected:
        raise ValueError(f"{path}: expected {expected} bytes, got {len(data)}")
    return np.frombuffer(data, dtype=np.uint8, offset=16).reshape(count, height, width)


def read_idx_labels(path: Path) -> np.ndarray:
    data = gzip.decompress(path.read_bytes())
    magic, count = struct.unpack(">II", data[:8])
    if magic != 2049:
        raise ValueError(f"{path}: bad IDX label magic {magic}")
    if len(data) != 8 + count:
        raise ValueError(f"{path}: expected {8 + count} bytes, got {len(data)}")
    return np.frombuffer(data, dtype=np.uint8, offset=8)


def load_snapshot(data_root: Path):
    manifest_path = data_root / "manifest.jsonl"
    labels_path = data_root / "review/state/labels.jsonl"
    exclusions_path = data_root / "review/state/exclusions.jsonl"
    manifest_rows = load_jsonl(manifest_path)
    manifest_sha = sha256_file(manifest_path)
    labels = load_jsonl(labels_path)
    exclusions = load_jsonl(exclusions_path)
    ids = [row["candidate_id"] for row in manifest_rows]
    if len(ids) != len(set(ids)):
        raise ValueError("duplicate candidate_id in manifest")
    manifest_ids = set(ids)
    labels_by_id: dict[str, dict[str, Any]] = {}
    for record in labels:
        cid = record["candidate_id"]
        if cid in labels_by_id:
            raise ValueError(f"duplicate label for {cid}")
        bound_sha = record.get("manifest_sha256")
        if bound_sha and bound_sha != manifest_sha:
            raise ValueError(f"label {cid} bound to {bound_sha}, manifest is {manifest_sha}")
        labels_by_id[cid] = record
    exclusion_ids = set()
    for record in exclusions:
        cid = record["candidate_id"]
        if cid in exclusion_ids:
            raise ValueError(f"duplicate exclusion for {cid}")
        exclusion_ids.add(cid)
    if set(labels_by_id) & exclusion_ids:
        raise ValueError("candidate both labeled and excluded")
    extra_labels = set(labels_by_id) - manifest_ids
    extra_exclusions = exclusion_ids - manifest_ids
    if extra_labels or extra_exclusions:
        raise ValueError(
            f"records without manifest rows: labels={len(extra_labels)} "
            f"exclusions={len(extra_exclusions)}"
        )
    uncovered = manifest_ids - set(labels_by_id) - exclusion_ids
    if uncovered:
        raise ValueError(f"{len(uncovered)} candidates have neither label nor exclusion")
    first_label = labels[0] if labels else {}
    labels_sha = sha256_file(labels_path)
    meta = {
        "data_version": labels_sha[:12],
        "manifest_sha256": manifest_sha,
        "labels_sha256": labels_sha,
        "exclusions_sha256": sha256_file(exclusions_path),
        "manifest_rows": len(manifest_rows),
        "label_rows": len(labels),
        "exclusion_rows": len(exclusions),
        "product_commit": first_label.get("product_commit", ""),
        "product_exe_sha256": first_label.get("product_exe_sha256", ""),
    }
    return manifest_rows, labels_by_id, exclusions, meta


def copy_license(out_dir: Path) -> None:
    if LICENSE_PATH.is_file():
        shutil.copy2(LICENSE_PATH, out_dir / "LICENSE")


def build_clean(
    data_root: Path,
    out_dir: Path,
    manifest_rows: list[dict[str, Any]],
    labels_by_id: dict[str, dict[str, Any]],
    splits: dict[str, list[str]],
    excluded_units: list[str],
    meta: dict[str, Any],
):
    out_dir.mkdir(parents=True)
    rows_by_split: dict[str, list[dict[str, Any]]] = {}
    labels_by_split: dict[str, np.ndarray] = {}
    examples: list[dict[str, Any]] = []
    pixel_items: list[tuple[str, str, str]] = []
    hashes_by_split: dict[str, list[str]] = {}
    for split in SPLIT_ORDER:
        units = set(splits[split])
        chosen = [
            row
            for row in manifest_rows
            if row["unit_key"] in units
            and row["candidate_id"] in labels_by_id
            and labels_by_id[row["candidate_id"]]["label"] in POSITIVE_LABELS
        ]
        chosen.sort(key=lambda row: (row["unit_key"], row["candidate_id"]))
        if not chosen:
            raise ValueError(f"split {split} has no positive rows")
        images = np.empty((len(chosen), CANVAS_HEIGHT, CANVAS_WIDTH), dtype=np.uint8)
        labels = np.empty((len(chosen),), dtype=np.uint8)
        hashes_by_split[split] = []
        for index, row in enumerate(chosen):
            cid = row["candidate_id"]
            label = labels_by_id[cid]["label"]
            if row.get("gray_path"):
                images[index] = normalize_gray(
                    data_root / row["gray_path"], int(row["width"]), int(row["height"])
                )
            else:
                images[index] = normalize_mask(
                    data_root / row["mask_path"], int(row["width"]), int(row["height"])
                )
            labels[index] = CLASS_INDEX[label]
            digest = pixel_hash(images[index])
            hashes_by_split[split].append(digest)
            pixel_items.append((digest, label, cid))
            examples.append(
                {
                    "set": split,
                    "row": index,
                    "candidate_id": cid,
                    "label": label,
                    "class_index": CLASS_INDEX[label],
                    "unit_key": row["unit_key"],
                    "source": row["source"],
                    "source_group": row["source_group"],
                    "page": row["page"],
                    "width": row["width"],
                    "height": row["height"],
                    "mask_sha256": row["mask_sha256"],
                    "mask_path": row["mask_path"],
                    "gray_sha256": row.get("gray_sha256", ""),
                    "gray_path": row.get("gray_path", ""),
                }
            )
        write_idx_images(out_dir / f"{split}-images-idx3-ubyte.gz", images)
        write_idx_labels(out_dir / f"{split}-labels-idx1-ubyte.gz", labels)
        rows_by_split[split] = chosen
        labels_by_split[split] = labels
    assert_pixel_labels_consistent(pixel_items)
    for split in SPLIT_ORDER:
        images_back = read_idx_images(out_dir / f"{split}-images-idx3-ubyte.gz")
        labels_back = read_idx_labels(out_dir / f"{split}-labels-idx1-ubyte.gz")
        expected = len(rows_by_split[split])
        if images_back.shape != (expected, CANVAS_HEIGHT, CANVAS_WIDTH):
            raise ValueError(f"{split}: bad image shape {images_back.shape}")
        if labels_back.shape != (expected,):
            raise ValueError(f"{split}: bad label shape {labels_back.shape}")
        if not np.array_equal(labels_back, labels_by_split[split]):
            raise ValueError(f"{split}: labels changed after round-trip")
        if int(labels_back.max()) > 10:
            raise ValueError(f"{split}: labels exceed 10")
        if len(set(rows_by_split[split][i]["unit_key"] for i in range(expected))) == 0:
            raise ValueError(f"{split}: empty units")
    common_units = set(splits["train"]) & set(splits["test"]) | set(splits["train"]) & set(
        splits["external"]
    ) | set(splits["test"]) & set(splits["external"])
    if common_units:
        raise ValueError(f"units span splits: {sorted(common_units)}")
    (out_dir / "class-order.txt").write_text("\n".join(CLASS_ORDER) + "\n", encoding="utf-8")
    fieldnames = [
        "set",
        "row",
        "candidate_id",
        "label",
        "class_index",
        "unit_key",
        "source",
        "source_group",
        "page",
        "width",
        "height",
        "mask_sha256",
        "mask_path",
        "gray_sha256",
        "gray_path",
    ]
    with (out_dir / "examples.csv").open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames, lineterminator="\n")
        writer.writeheader()
        writer.writerows(examples)
    class_counts = {
        split: {
            label: int((labels_by_split[split] == CLASS_INDEX[label]).sum())
            for label in CLASS_ORDER
        }
        for split in SPLIT_ORDER
    }
    totals = {split: len(rows_by_split[split]) for split in SPLIT_ORDER}
    split_doc = {
        "data_version": meta.get("data_version", meta["labels_sha256"][:12]),
        "manifest_sha256": meta["manifest_sha256"],
        "labels_sha256": meta["labels_sha256"],
        "canvas": {"width": CANVAS_WIDTH, "height": CANVAS_HEIGHT, "dtype": "uint8"},
        "class_order": CLASS_ORDER,
        "sets": {
            split: {
                "units": splits[split],
                "images": totals[split],
                "class_counts": class_counts[split],
            }
            for split in SPLIT_ORDER
        },
        "excluded_units": excluded_units,
    }
    (out_dir / "split.json").write_text(
        json.dumps(split_doc, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    write_preview(out_dir / "preview.png", out_dir, labels_by_split["train"])
    copy_license(out_dir)
    train_hashes = set(hashes_by_split["train"])
    overlap = {
        "test_rows": sum(1 for digest in hashes_by_split["test"] if digest in train_hashes),
        "test_unique": len(set(hashes_by_split["test"]) & train_hashes),
        "external_rows": sum(
            1 for digest in hashes_by_split["external"] if digest in train_hashes
        ),
    }
    write_clean_readme(out_dir, splits, excluded_units, meta, totals, class_counts, overlap)
    return {"totals": totals, "class_counts": class_counts, "overlap": overlap}


def write_preview(path: Path, out_dir: Path, labels: np.ndarray) -> None:
    images = read_idx_images(out_dir / "train-images-idx3-ubyte.gz")
    chosen: list[int] = []
    for class_index in range(len(CLASS_ORDER)):
        indices = np.flatnonzero(labels == class_index)
        chosen.extend(indices[:12].tolist())
    if not chosen:
        return
    columns = 12
    rows = int(math.ceil(len(chosen) / columns))
    scale = 3
    gap = 2
    cell_w = CANVAS_WIDTH * scale + gap
    cell_h = CANVAS_HEIGHT * scale + gap
    sheet = np.zeros((rows * cell_h, columns * cell_w), dtype=np.uint8)
    for position, index in enumerate(chosen):
        image = images[index]
        row = position // columns
        column = position % columns
        scaled = np.kron(image, np.ones((scale, scale), dtype=np.uint8))
        top = row * cell_h
        left = column * cell_w
        sheet[top : top + CANVAS_HEIGHT * scale, left : left + CANVAS_WIDTH * scale] = scaled
    Image.fromarray(sheet, mode="L").save(path)


def class_table(class_counts: dict[str, dict[str, int]], totals: dict[str, int]) -> list[str]:
    lines = ["| label | train | test | external | total |", "|---|---:|---:|---:|---:|"]
    for label in CLASS_ORDER:
        row = [class_counts[split][label] for split in SPLIT_ORDER]
        lines.append(f"| `{label}` | {row[0]:,} | {row[1]:,} | {row[2]:,} | {sum(row):,} |")
    row = [totals[split] for split in SPLIT_ORDER]
    lines.append(f"| **all** | {row[0]:,} | {row[1]:,} | {row[2]:,} | {sum(row):,} |")
    return lines


def write_clean_readme(
    out_dir: Path,
    splits: dict[str, list[str]],
    excluded_units: list[str],
    meta: dict[str, Any],
    totals: dict[str, int],
    class_counts: dict[str, dict[str, int]],
    overlap: dict[str, int],
) -> None:
    total = sum(totals.values())
    lines = [
        "# Printed Digits — clean 11-class set",
        "",
        "This directory is the cleaned training view of the Printed Digits release: only",
        "positive glyphs (`0`–`9` and `X`) are included, split by unit. Images are normalized",
        "from the per-glyph native grayscale crops (`gray/*.png` in the raw export; the binary",
        "masks are kept alongside them). It follows the MNIST distribution style: one",
        "gzip-compressed IDX file for images and one for labels per set. MNIST carries no",
        "dataset version number, and neither does this release; it is identified by the",
        "manifest hash below.",
        "",
        f"- Manifest sha256: `{meta['manifest_sha256']}`",
        f"- Labels sha256: `{meta['labels_sha256']}`",
        f"- Total images: **{total:,}** (train {totals['train']:,}, test {totals['test']:,}, external {totals['external']:,})",
        "- Canvas: **24 × 16** grayscale (height 24, width 16), values 0–255, ink bright",
        "- Labels: `0`–`9` and `10` = `X`; class order is in `class-order.txt`",
        "",
        "## Files",
        "",
        "| file | rows | shape | bytes (gz) |",
        "|---|---:|---|---:|",
    ]
    for split in SPLIT_ORDER:
        rows = totals[split]
        image_size = (out_dir / f"{split}-images-idx3-ubyte.gz").stat().st_size
        label_size = (out_dir / f"{split}-labels-idx1-ubyte.gz").stat().st_size
        lines.append(
            f"| `{split}-images-idx3-ubyte.gz` | {rows:,} | ({rows:,}, 24, 16) | {image_size:,} |"
        )
        lines.append(
            f"| `{split}-labels-idx1-ubyte.gz` | {rows:,} | ({rows:,},) | {label_size:,} |"
        )
    lines += [
        f"| `examples.csv` | {total:,} | row-to-candidate mapping | — |",
        "| `split.json` | — | split units and class counts | — |",
        "| `class-order.txt` | 11 | label names | — |",
        "| `preview.png` | 132 | first 12 training images per class | — |",
        "",
        "The IDX files are big-endian and gzip-compressed. Images use magic `2051`",
        "(`0x00000803`), then count, rows, cols as uint32 and uint8 pixels row-major;",
        "labels use magic `2049` (`0x00000801`), then count and uint8 labels. `test` is the",
        "P holdout set; `external` is the V video-screenshot set. Do not merge them when",
        "reporting domain-shift results.",
        "",
        "## Class counts",
        "",
        *class_table(class_counts, totals),
        "",
        "## Splits (by unit, never by random glyph)",
        "",
        f"- `train` ({len(splits['train'])} units): " + ", ".join(f"`{u}`" for u in splits["train"]),
        f"- `test` ({len(splits['test'])} units): " + ", ".join(f"`{u}`" for u in splits["test"]),
        f"- `external` ({len(splits['external'])} units): "
        + ", ".join(f"`{u}`" for u in splits["external"]),
        "- Not in clean: " + ", ".join(f"`{u}`" for u in excluded_units),
        "",
        "`train`, `test` and `external` are unit-disjoint, but P holdout units can share exact",
        "glyph images with training P units; V has zero exact-image overlap with P. In this",
        f"snapshot {overlap['test_rows']:,} of {totals['test']:,} test rows ({overlap['test_unique']:,} unique images) have a pixel-identical copy in",
        "train. Keep `mask_sha256`/`gray_sha256` in `examples.csv` and report both instance-level and",
        "deduplicated results; the `dedup/` directory of the combined release provides one",
        "row per unique normalized image, with `test` restricted to images absent from train.",
        "The excluded units above are derived/stress/low-content units:",
        "`gallery_without_tab` is derived from `staff_gallery`; `slur_tie_slide_stress` is a",
        "synthetic stress fixture; `P/piano/parade` has no positive glyphs.",
        "",
        "## Preprocessing",
        "",
        "Each image starts from the per-glyph native grayscale crop (`gray/*.png`, page",
        "polarity: ink dark, paper bright); for older snapshots without `gray/` the binary",
        "mask is used as a fallback. The 16×24 canvas is built as:",
        "",
        "1. invert the page gray so ink is bright (`255 - gray`), keeping anti-aliasing and page texture;",
        "2. preserve aspect ratio, scale with area-average resampling into 16×24 (letterbox, centered);",
        "3. apply the 5-tap separable Gaussian blur `1/16, 4/16, 6/16, 4/16, 1/16` with edge replication;",
        "4. round to uint8 (0–255) and store row-major.",
        "",
        "This is a data-layer grayscale representation: it preserves page gray and anti-aliasing",
        "rather than using only the binarized mask. It is not guaranteed to equal the current",
        "product binary classifier input. Raw native-resolution gray crops, masks and contexts",
        "are in the `original/` archive of the combined release.",
        "",
        "## Provenance and status",
        "",
        "- Source snapshot: first-pass cleaned candidates, 2026-12-31 (+08:00);",
        f"  manifest {meta['manifest_rows']:,} candidates; labels {meta['label_rows']:,}; exclusions {meta['exclusion_rows']:,}.",
        f"- Product commit `{meta['product_commit']}`; exe sha256",
        f"  `{meta['product_exe_sha256']}`.",
        "- Labels are **first pass and have not been second-reviewed**; this is the",
        "  training-ready subset after filtering, not a final benchmark claim.",
        "- Correction: six first-pass train labels were fixed on 2026-12-31 after",
        "  pixel-identical images were found with conflicting labels; the labels sha256",
        "  above reflects the corrected snapshot (still first pass, not second-reviewed).",
        "- `other` (5,937), `digit_fragment` (97) and `excluded_nondigit` (587) are not",
        "  in `clean/`; they remain in `original/`.",
        "- Each row maps to `candidate_id`, unit, source, source size and `mask_sha256` in",
        "  `examples.csv`; `mask_path` is relative to the `original/` directory.",
        "",
        "## Loading",
        "",
        "```python",
        "import gzip, struct",
        "import numpy as np",
        "",
        "def read_images(path):",
        "    data = gzip.open(path, 'rb').read()",
        "    magic, n, rows, cols = struct.unpack('>IIII', data[:16])",
        "    assert magic == 2051",
        "    return np.frombuffer(data, dtype=np.uint8, offset=16).reshape(n, rows, cols)",
        "",
        "def read_labels(path):",
        "    data = gzip.open(path, 'rb').read()",
        "    magic, n = struct.unpack('>II', data[:8])",
        "    assert magic == 2049",
        "    return np.frombuffer(data, dtype=np.uint8, offset=8)",
        "```",
        "",
        "## License and citation",
        "",
        "The dataset is made available under the terms of the **Creative Commons",
        "Attribution-ShareAlike 3.0 Unported license (CC BY-SA 3.0)**, the same terms",
        "under which the MNIST dataset is distributed: <https://creativecommons.org/licenses/by-sa/3.0/>.",
        "See `LICENSE` for the full legal code.",
        "",
        "If you use this dataset, cite: AIAOMR contributors (2026), *Printed Digits:",
        "TAB fret numbers and printed measure numbers*, dataset, manifest sha256",
        f"`{meta['manifest_sha256']}`. The IDX layout follows the MNIST database of",
        "handwritten digits (LeCun, Cortes & Burges).",
    ]
    (out_dir / "README.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


def build_dedup(
    clean_dir: Path,
    out_dir: Path,
    meta: dict[str, Any],
    splits: dict[str, list[str]],
    excluded_units: list[str],
) -> dict[str, Any]:
    """Build one-row-per-unique-glyph train/test/external IDX files from clean/."""
    out_dir.mkdir(parents=True)
    examples_by_split: dict[str, list[dict[str, Any]]] = {}
    images_by_split: dict[str, np.ndarray] = {}
    labels_by_split: dict[str, np.ndarray] = {}
    with (clean_dir / "examples.csv").open(encoding="utf-8", newline="") as handle:
        clean_examples = list(csv.DictReader(handle))
    for split in SPLIT_ORDER:
        examples = [row for row in clean_examples if row["set"] == split]
        for row in examples:
            row["row"] = int(row["row"])
        images = read_idx_images(clean_dir / f"{split}-images-idx3-ubyte.gz")
        labels = read_idx_labels(clean_dir / f"{split}-labels-idx1-ubyte.gz")
        if len(examples) != images.shape[0] or len(examples) != labels.shape[0]:
            raise ValueError(f"{split}: examples/IDX row counts differ")
        for index, (row, label_index) in enumerate(zip(examples, labels, strict=True)):
            if CLASS_INDEX[row["label"]] != int(label_index):
                raise ValueError(f"{split}: row {index} label/index mismatch")
        examples_by_split[split] = examples
        images_by_split[split] = images
        labels_by_split[split] = labels

    rows: list[dict[str, Any]] = []
    hashes: list[str] = []
    for split in SPLIT_ORDER:
        for index, row in enumerate(examples_by_split[split]):
            rows.append(row)
            hashes.append(pixel_hash(images_by_split[split][index]))
    kept, stats = deduplicate_pixel_rows(rows, hashes)
    kept_by_split = {
        split: sorted(
            (row for row in kept if row["set"] == split),
            key=lambda row: (row["unit_key"], row["candidate_id"]),
        )
        for split in SPLIT_ORDER
    }

    fieldnames = [
        "set",
        "row",
        "candidate_id",
        "label",
        "class_index",
        "unit_key",
        "source",
        "source_group",
        "page",
        "width",
        "height",
        "mask_sha256",
        "mask_path",
        "gray_sha256",
        "gray_path",
        "dedup_group_size",
        "dedup_group_sets",
    ]
    examples: list[dict[str, Any]] = []
    output_hashes: dict[str, list[str]] = {}
    totals: dict[str, int] = {}
    class_counts: dict[str, dict[str, int]] = {}
    for split in SPLIT_ORDER:
        chosen = kept_by_split[split]
        if not chosen:
            raise ValueError(f"dedup split {split} has no rows")
        images = np.stack([images_by_split[split][row["_src_row"]] for row in chosen])
        labels = np.asarray([CLASS_INDEX[row["label"]] for row in chosen], dtype=np.uint8)
        write_idx_images(out_dir / f"{split}-images-idx3-ubyte.gz", images)
        write_idx_labels(out_dir / f"{split}-labels-idx1-ubyte.gz", labels)
        images_back = read_idx_images(out_dir / f"{split}-images-idx3-ubyte.gz")
        labels_back = read_idx_labels(out_dir / f"{split}-labels-idx1-ubyte.gz")
        if not np.array_equal(images_back, images) or not np.array_equal(labels_back, labels):
            raise ValueError(f"{split}: dedup IDX changed after round-trip")
        if int(labels_back.max()) > 10:
            raise ValueError(f"{split}: dedup labels exceed 10")
        output_hashes[split] = [pixel_hash(image) for image in images]
        totals[split] = len(chosen)
        class_counts[split] = {
            label: int((labels == CLASS_INDEX[label]).sum()) for label in CLASS_ORDER
        }
        for index, row in enumerate(chosen):
            examples.append(
                {
                    "set": split,
                    "row": index,
                    "candidate_id": row["candidate_id"],
                    "label": row["label"],
                    "class_index": CLASS_INDEX[row["label"]],
                    "unit_key": row["unit_key"],
                    "source": row["source"],
                    "source_group": row["source_group"],
                    "page": row["page"],
                    "width": row["width"],
                    "height": row["height"],
                    "mask_sha256": row["mask_sha256"],
                    "mask_path": row["mask_path"],
                    "gray_sha256": row.get("gray_sha256", ""),
                    "gray_path": row.get("gray_path", ""),
                    "dedup_group_size": row["dedup_group_size"],
                    "dedup_group_sets": row["dedup_group_sets"],
                }
            )
    selected = [digest for split in SPLIT_ORDER for digest in output_hashes[split]]
    if len(selected) != len(set(selected)):
        raise ValueError("dedup view still contains duplicate normalized images")
    for index, first in enumerate(SPLIT_ORDER):
        for second in SPLIT_ORDER[index + 1 :]:
            shared = set(output_hashes[first]) & set(output_hashes[second])
            if shared:
                raise ValueError(f"dedup view shares {len(shared)} images across {first}/{second}")
    if any(totals[split] != stats["kept"][split] for split in SPLIT_ORDER):
        raise ValueError("dedup totals disagree with plan")
    for split in SPLIT_ORDER:
        units = sorted({row["unit_key"] for row in kept_by_split[split]})
        if units != sorted(splits[split]):
            raise ValueError(f"dedup {split} units differ from the unit split")
    (out_dir / "class-order.txt").write_text("\n".join(CLASS_ORDER) + "\n", encoding="utf-8")
    with (out_dir / "examples.csv").open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames, lineterminator="\n")
        writer.writeheader()
        writer.writerows(examples)
    split_doc = {
        "view": "dedup",
        "data_version": meta.get("data_version", meta["labels_sha256"][:12]),
        "manifest_sha256": meta["manifest_sha256"],
        "labels_sha256": meta["labels_sha256"],
        "canvas": {"width": CANVAS_WIDTH, "height": CANVAS_HEIGHT, "dtype": "uint8"},
        "class_order": CLASS_ORDER,
        "dedup": {
            "key": "sha256 of normalized 16x24 grayscale image bytes",
            "rule": (
                "one row per unique normalized image; if an image appears in several sets, "
                "keep the lowest candidate_id in the earliest set (train, test, external)"
            ),
            "stats": stats,
        },
        "sets": {
            split: {
                "units": splits[split],
                "images": totals[split],
                "class_counts": class_counts[split],
            }
            for split in SPLIT_ORDER
        },
        "excluded_units": excluded_units,
    }
    (out_dir / "split.json").write_text(
        json.dumps(split_doc, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    write_preview(out_dir / "preview.png", out_dir, read_idx_labels(out_dir / "train-labels-idx1-ubyte.gz"))
    copy_license(out_dir)
    write_dedup_readme(out_dir, splits, excluded_units, meta, totals, class_counts, stats)
    return {"totals": totals, "class_counts": class_counts, "stats": stats}


def write_dedup_readme(
    out_dir: Path,
    splits: dict[str, list[str]],
    excluded_units: list[str],
    meta: dict[str, Any],
    totals: dict[str, int],
    class_counts: dict[str, dict[str, int]],
    stats: dict[str, Any],
) -> None:
    total = sum(totals.values())
    pairs = stats["pairs"]
    lines = [
        "# Printed Digits — deduplicated view",
        "",
        "This directory is a strict one-row-per-unique-image view derived from the",
        "`clean/` directory of the same Printed Digits snapshot. The deduplication key is",
        "the SHA-256 of the normalized 16×24 grayscale image bytes, so there is at most one",
        "row for every normalized glyph and no normalized image appears in more than one set.",
        "",
        "It is a secondary view for unseen-glyph evaluation and training ablations. The",
        "natural-distribution view remains `clean/`; report both rather than replacing",
        "`clean/` with this directory.",
        "",
        f"- Manifest sha256: `{meta['manifest_sha256']}`",
        f"- Labels sha256: `{meta['labels_sha256']}`",
        f"- Total images: **{total:,}** (train {totals['train']:,}, test {totals['test']:,}, external {totals['external']:,})",
        "- Canvas: **24 × 16** grayscale (height 24, width 16), values 0–255, ink bright",
        "- Labels: `0`–`9` and `10` = `X`; class order is in `class-order.txt`",
        "",
        "## Deduplication rule",
        "",
        "1. Group `clean/` rows by normalized-pixel SHA-256.",
        "2. If a group has rows in more than one set, keep the lowest `candidate_id` in the",
        "   earliest set (`train`, then `test`, then `external`); all other copies are dropped.",
        "3. Every remaining image appears exactly once across all three sets.",
        "",
        "Consequences: `train` keeps one copy of each unique training glyph; `test` contains",
        "only P-holdout glyphs whose normalized image has no copy in `train`; `external`",
        "contains the unique V glyphs (it already had no exact overlap with P).",
        "",
        "| set | rows in clean/ | kept | dropped |",
        "|---|---:|---:|---:|",
    ]
    for split in SPLIT_ORDER:
        lines.append(
            f"| `{split}` | {stats['rows_in_clean'][split]:,} | {totals[split]:,} | {stats['dropped'][split]:,} |"
        )
    lines += [
        f"| **total** | **{sum(stats['rows_in_clean'].values()):,}** | **{total:,}** | **{sum(stats['dropped'].values()):,}** |",
        "",
        f"- `test` rows whose image also occurs in `train`: **{pairs['train_test']['test_rows']:,}** "
        f"({pairs['train_test']['groups']:,} unique images); all are removed from `test`.",
        f"- `train` rows in those same groups: {pairs['train_test']['train_rows']:,} (collapsed to "
        f"{pairs['train_test']['groups']:,} representatives).",
        f"- `external` rows whose image also occurs in `train`: **{pairs['train_external']['external_rows']:,}**.",
        "",
        "## Files",
        "",
        "| file | rows | shape | bytes (gz) |",
        "|---|---:|---|---:|",
    ]
    for split in SPLIT_ORDER:
        rows = totals[split]
        image_size = (out_dir / f"{split}-images-idx3-ubyte.gz").stat().st_size
        label_size = (out_dir / f"{split}-labels-idx1-ubyte.gz").stat().st_size
        lines.append(
            f"| `{split}-images-idx3-ubyte.gz` | {rows:,} | ({rows:,}, 24, 16) | {image_size:,} |"
        )
        lines.append(
            f"| `{split}-labels-idx1-ubyte.gz` | {rows:,} | ({rows:,},) | {label_size:,} |"
        )
    lines += [
        f"| `examples.csv` | {total:,} | row-to-candidate mapping with dedup group fields | — |",
        "| `split.json` | — | split units, counts and dedup statistics | — |",
        "| `class-order.txt` | 11 | label names | — |",
        "| `preview.png` | 132 | first 12 training images per class | — |",
        "",
        "`examples.csv` has the same columns as `clean/examples.csv` (including `gray_path`/`gray_sha256`) plus",
        "`dedup_group_size` (rows across clean/ sharing this normalized image) and",
        "`dedup_group_sets` (which sets the group occurred in, e.g. `train+test`).",
        "",
        "## Class counts",
        "",
        *class_table(class_counts, totals),
        "",
        "## Splits (by unit, never by random glyph)",
        "",
        f"- `train` ({len(splits['train'])} units): " + ", ".join(f"`{u}`" for u in splits["train"]),
        f"- `test` ({len(splits['test'])} units): " + ", ".join(f"`{u}`" for u in splits["test"]),
        f"- `external` ({len(splits['external'])} units): "
        + ", ".join(f"`{u}`" for u in splits["external"]),
        "- Not in clean: " + ", ".join(f"`{u}`" for u in excluded_units),
        "",
        "## Preprocessing, loading and provenance",
        "",
        "Images use the same 16×24 preprocessing, IDX layout and `class-order.txt` as",
        "`../clean/`; see `../clean/README.md` for the loading example and the exact",
        "preprocessing steps. The labels are the same first-pass labels (`labels_sha256`",
        "above); they have not been second-reviewed. Six first-pass labels were corrected",
        "after exact-pixel conflicts were detected on 2026-12-31; the labels hash reflects",
        "the corrected snapshot.",
        "",
        "## License and citation",
        "",
        "The dataset is made available under the terms of the **Creative Commons",
        "Attribution-ShareAlike 3.0 Unported license (CC BY-SA 3.0)**, the same terms",
        "under which the MNIST dataset is distributed: <https://creativecommons.org/licenses/by-sa/3.0/>.",
        "See `LICENSE` for the full legal code.",
        "",
        "If you use this dataset, cite: AIAOMR contributors (2026), *Printed Digits:",
        "TAB fret numbers and printed measure numbers*, dataset, manifest sha256",
        f"`{meta['manifest_sha256']}`. The IDX layout follows the MNIST database of",
        "handwritten digits (LeCun, Cortes & Burges).",
    ]
    (out_dir / "README.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


def build_original(
    data_root: Path,
    out_dir: Path,
    manifest_rows: list[dict[str, Any]],
    labels_by_id: dict[str, dict[str, Any]],
    exclusions: list[dict[str, Any]],
    meta: dict[str, Any],
) -> None:
    out_dir.mkdir(parents=True)
    shutil.copy2(data_root / "manifest.jsonl", out_dir / "manifest.jsonl")
    shutil.copy2(data_root / "review/state/labels.jsonl", out_dir / "labels.jsonl")
    shutil.copy2(data_root / "review/state/exclusions.jsonl", out_dir / "exclusions.jsonl")
    timesig = data_root / "timesig_exclusions.json"
    if timesig.is_file():
        shutil.copy2(timesig, out_dir / "timesig_exclusions.json")
    copy_license(out_dir)
    units = sorted({row["unit_key"] for row in manifest_rows})
    for unit in units:
        src = data_root / "raw" / unit
        dst = out_dir / "raw" / unit
        if not (src / "export").is_dir():
            raise FileNotFoundError(f"missing raw export for {unit}: {src}")
        shutil.copytree(src / "export", dst / "export")
        run_info = src / "run_info.json"
        if run_info.is_file():
            dst.mkdir(parents=True, exist_ok=True)
            shutil.copy2(run_info, dst / "run_info.json")
    label_counts = Counter(record["label"] for record in labels_by_id.values())
    status_counts = Counter(record["status"] for record in exclusions)
    lines = [
        "# Printed Digits — original (first-pass) snapshot",
        "",
        "This directory is the complete first-pass candidate snapshot, published for",
        "auditing and re-processing. It contains all extracted candidates, their",
        "native-resolution binary masks and contexts, the first-pass labels and the",
        "exclusion list. It has no train/test split; the MNIST-style training view is in",
        "the `clean/` directory of the combined release.",
        "",
        f"- Candidates: **{meta['manifest_rows']:,}**",
        f"- Labeled: **{meta['label_rows']:,}**; excluded: **{meta['exclusion_rows']:,}**",
        f"- Manifest sha256: `{meta['manifest_sha256']}`",
        f"- Labels sha256: `{meta['labels_sha256']}`",
        f"- Units: {len(units)} (P 27, V 9)",
        "",
        "## Contents",
        "",
        "- `manifest.jsonl` — one row per candidate: candidate id, bbox, unit/page/source,",
        "  width/height, mask and context paths, hashes and provenance.",
        "- `labels.jsonl` — one row per labeled candidate: `candidate_id`, label, review",
        "  stage/status and provenance. Labels are first-pass and are **not** second-reviewed.",
        "  `other` and `digit_fragment` are non-target labels. Six first-pass train labels",
        "  were corrected on 2026-12-31 after pixel-identical images were found with",
        "  conflicting labels; this is the corrected snapshot.",
        f"- `exclusions.jsonl` — the {meta['exclusion_rows']} candidates with no training label "
        f"({status_counts.get('excluded_nondigit', 0):,} `excluded_nondigit`, "
        f"{status_counts.get('excluded_timesig', 0):,} `excluded_timesig`).",
        "- `timesig_exclusions.json` — optional time-signature exclusion list (empty in this release).",
        "- `raw/<unit>/export/` — product-exported glyph masks (`glyphs/`, `nontab_masks/`),",
        "  per-glyph grayscale crops (`gray/`), page context crops (`contexts/`), and",
        "  per-candidate export records (`cells/`, `nontab_items/`). `mask_path`, `gray_path`",
        "  and `context_path` in the manifest resolve from this directory.",
        "- `raw/<unit>/run_info.json` — extraction provenance for the unit.",
        "",
        "The product `dump/` output and run logs are not included. No truth files, V frames",
        "or full assessment pages are included; contexts are the exported red-box crops",
        "referenced by the manifest.",
        "",
        "## Label counts",
        "",
        "| label | count |",
        "|---|---:|",
    ]
    for label in CLASS_ORDER:
        lines.append(f"| `{label}` | {label_counts.get(label, 0):,} |")
    lines += [
        f"| `other` | {label_counts.get('other', 0):,} |",
        f"| `digit_fragment` | {label_counts.get('digit_fragment', 0):,} |",
        f"| `excluded_nondigit` | {status_counts.get('excluded_nondigit', 0):,} |",
        f"| **total** | **{meta['manifest_rows']:,}** |",
        "",
        "## How this differs from `clean/`",
        "",
        "`clean/` keeps only the 11 positive classes (`0`–`9`, `X`), normalizes the per-glyph",
        "grayscale crops to the fixed 16×24 canvas, and applies the fixed unit-level",
        "train/test/external split.",
        "`dedup/` is derived from `clean/`: one row per unique normalized 16×24 grayscale image,",
        "with shared images kept in the earliest set so `test` differs from `train`.",
        "`original/` keeps the untouched candidate pool, including `other`, `digit_fragment`",
        f"and all {meta['exclusion_rows']} exclusions; it has no split.",
        "",
        "## License and citation",
        "",
        "The dataset is made available under the terms of the **Creative Commons",
        "Attribution-ShareAlike 3.0 Unported license (CC BY-SA 3.0)**, the same terms",
        "under which the MNIST dataset is distributed: <https://creativecommons.org/licenses/by-sa/3.0/>.",
        "See `LICENSE` for the full legal code. The original musical scores remain the",
        "property of their respective rights holders.",
        "",
        "If you use this dataset, cite: AIAOMR contributors (2026), *Printed Digits: TAB",
        f"fret numbers and printed measure numbers*, dataset, manifest sha256 `{meta['manifest_sha256']}`.",
    ]
    (out_dir / "README.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


def write_top_readme(
    out: Path,
    meta: dict[str, Any],
    totals: dict[str, int],
    splits: dict[str, list[str]],
    excluded_units: list[str],
    dedup: dict[str, Any],
) -> None:
    total = sum(totals.values())
    dedup_totals = dedup["totals"]
    dedup_total = sum(dedup_totals.values())
    dedup_stats = dedup["stats"]
    pairs = dedup_stats["pairs"]
    lines = [
        "# Printed Digits",
        "",
        "A dataset of printed digits from guitar tablature and sheet-music images: TAB",
        "fret numbers (`0`–`9`), muted/ghost marks (`X`), printed measure numbers and",
        "related printed counts. This release contains three views of the same first-pass",
        "cleaning snapshot (2026-12-31 +08:00).",
        "",
        f"- `original/` — full first-pass candidate pool (**{meta['manifest_rows']:,}** candidates):",
        "  native-resolution binary masks, per-glyph grayscale crops, contexts, manifest,",
        "  first-pass labels and exclusions.",
        f"- `clean/` — 11-class natural-distribution set (**{total:,}** positive glyphs) in",
        "  MNIST-style IDX files, split by unit into train / test / external; normalized from",
        "  the per-glyph grayscale crops (`gray/`).",
        f"- `dedup/` — one row per unique normalized 16×24 image (**{dedup_total:,}** rows;",
        f"  train {dedup_totals['train']:,}, test {dedup_totals['test']:,}, external {dedup_totals['external']:,}):",
        "  a strict unseen-glyph view for evaluation and deduplicated-training ablations.",
        "",
        "This release has no version number, matching MNIST. It is identified by the",
        f"manifest sha256 `{meta['manifest_sha256']}` and the labels sha256",
        f"`{meta['labels_sha256']}`. The release date is 2026-12-31; the source product",
        f"commit is `{meta['product_commit']}`.",
        "",
        "Snapshot update (2026-12-31): per-glyph grayscale crops (`gray/`) are now part of",
        "the export; clean/ and dedup/ are normalized from these native gray crops, so their",
        "pixel hashes and duplicate statistics differ from the earlier binary-mask-derived",
        "snapshot. Six first-pass train labels fixed earlier after pixel-identical images",
        "were found with conflicting labels remain fixed; labels remain first pass and have",
        "not been second-reviewed.",
        "",
        "## Layout",
        "",
        "```text",
        "printed-digits/",
        "├── README.md",
        "├── LICENSE",
        "├── SHA256SUMS",
        "├── original/      # first-pass pool, raw masks/gray/contexts, labels, exclusions",
        "├── clean/         # 0-9 + X, IDX train/test/external, examples.csv, split.json",
        "└── dedup/         # one row per unique normalized image, IDX + split.json + README",
        "```",
        "",
        "Start with `original/README.md` for provenance and label definitions,",
        "`clean/README.md` for the natural split and loading instructions, and",
        "`dedup/README.md` for the deduplication rule and counts.",
        "",
        "## Views at a glance",
        "",
        "| set | clean images | clean units | dedup images | dedup dropped |",
        "|---|---:|---|---:|---:|",
        f"| `train` | {totals['train']:,} | {len(splits['train'])} P units | {dedup_totals['train']:,} | {dedup_stats['dropped']['train']:,} |",
        f"| `test` | {totals['test']:,} | {len(splits['test'])} P holdout units | {dedup_totals['test']:,} | {dedup_stats['dropped']['test']:,} |",
        f"| `external` | {totals['external']:,} | {len(splits['external'])} V video-screenshot units | {dedup_totals['external']:,} | {dedup_stats['dropped']['external']:,} |",
        f"| **total** | **{total:,}** | 11 classes | **{dedup_total:,}** | **{sum(dedup_stats['dropped'].values()):,}** |",
        "",
        "Class order: `0 1 2 3 4 5 6 7 8 9 X` (X = index 10). The clean and dedup sets",
        "exclude `other`, `digit_fragment`, `excluded_nondigit` and three",
        "derived/stress units; all remain visible in `original/`.",
        "",
        "## Natural vs deduplicated",
        "",
        f"In `clean/`, {pairs['train_test']['test_rows']:,} of {totals['test']:,} test rows ({pairs['train_test']['groups']:,} unique images) are pixel-identical",
        "to a training image, because the same glyph recurs across unit boundaries; external",
        f"has {pairs['train_external']['external_rows']:,} such rows. The `dedup/` view keeps one row per unique",
        "normalized image: if an image appears in several sets, the earliest set (train,",
        "then test, then external) keeps the lowest candidate id. Its test set therefore",
        "contains only P-holdout images absent from train, and no normalized image appears",
        "in more than one set. Use `clean/` for natural-distribution reporting and `dedup/`",
        "for unseen-glyph evaluation and the deduplicated-training ablation; do not replace",
        "one with the other.",
        "",
        "The release attaches `printed-digits-original.zip`, `printed-digits-clean.zip`,",
        "`printed-digits-dedup.zip` and the combined `printed-digits.zip`.",
        "",
        "## License and terms of use",
        "",
        "Like MNIST, this dataset is made available under the terms of the **Creative",
        "Commons Attribution-ShareAlike 3.0 Unported license (CC BY-SA 3.0)**:",
        "<https://creativecommons.org/licenses/by-sa/3.0/>. The dataset compilation and",
        "annotations are provided for research and education; attribution is required and",
        "derivative works must use the same terms. The original musical scores remain the",
        "property of their respective rights holders. See `LICENSE` for the full legal text.",
        "",
        "If you use this dataset, cite: AIAOMR contributors (2026), *Printed Digits: TAB",
        f"fret numbers and printed measure numbers*, manifest sha256 `{meta['manifest_sha256']}`.",
        "",
        "The IDX distribution style follows the MNIST database of handwritten digits",
        "(LeCun, Cortes & Burges): <http://yann.lecun.com/exdb/mnist/>. MNIST itself is",
        "distributed under CC BY-SA 3.0 and has no dataset version number.",
    ]
    (out / "README.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


def build_sha256sums(release_dir: Path) -> None:
    checksum_path = release_dir / "SHA256SUMS"
    targets: list[Path] = []
    for path in sorted(release_dir.rglob("*")):
        if not path.is_file() or path == checksum_path:
            continue
        rel = path.relative_to(release_dir)
        if rel.parts[0] == "original" and len(rel.parts) > 1 and rel.parts[1] == "raw":
            continue
        targets.append(path)
    lines = []
    for path in targets:
        lines.append(f"{sha256_file(path)}  {path.relative_to(release_dir).as_posix()}")
    checksum_path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def zip_tree(base_dir: Path, target_zip: Path, arc_root: str | None = None) -> None:
    target_zip.parent.mkdir(parents=True, exist_ok=True)
    base_dir = base_dir.resolve()
    with zipfile.ZipFile(
        target_zip, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=9
    ) as archive:
        for path in sorted(base_dir.rglob("*")):
            if not path.is_file():
                continue
            relative = path.relative_to(base_dir).as_posix()
            archive.write(path, f"{arc_root}/{relative}" if arc_root else relative)
    digest = sha256_file(target_zip)
    target_zip.with_suffix(target_zip.suffix + ".sha256").write_text(
        f"{digest}  {target_zip.name}\n", encoding="utf-8"
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-root", type=Path, default=DEFAULT_DATA_ROOT)
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT)
    parser.add_argument("--skip-original", action="store_true")
    args = parser.parse_args(argv)
    data_root = args.data_root.resolve()
    out = args.out.resolve()
    if out == REPO_ROOT or out == data_root:
        raise SystemExit("refusing to overwrite repository/data root")
    if out.exists():
        shutil.rmtree(out)
    out.mkdir(parents=True)
    copy_license(out)
    manifest_rows, labels_by_id, exclusions, meta = load_snapshot(data_root)
    units = sorted({row["unit_key"] for row in manifest_rows})
    splits, excluded_units = assign_splits(units)
    stats = build_clean(
        data_root, out / "clean", manifest_rows, labels_by_id, splits, excluded_units, meta
    )
    print("clean:", stats["totals"])
    dedup_stats = build_dedup(out / "clean", out / "dedup", meta, splits, excluded_units)
    print("dedup:", dedup_stats["totals"])
    if not args.skip_original:
        build_original(data_root, out / "original", manifest_rows, labels_by_id, exclusions, meta)
        print("original: copied", len(units), "units")
    write_top_readme(out, meta, stats["totals"], splits, excluded_units, dedup_stats)
    build_sha256sums(out)
    dist = out.parent / "dist"
    if dist.exists():
        shutil.rmtree(dist)
    dist.mkdir(parents=True)
    combined = dist / "printed-digits.zip"
    zip_tree(out, combined, arc_root="printed-digits")
    print("zip:", combined.name, f"{combined.stat().st_size / 1e6:.1f} MB")
    if not args.skip_original:
        original_zip = dist / "printed-digits-original.zip"
        zip_tree(out / "original", original_zip, arc_root="original")
        print("zip:", original_zip.name, f"{original_zip.stat().st_size / 1e6:.1f} MB")
    clean_zip = dist / "printed-digits-clean.zip"
    zip_tree(out / "clean", clean_zip, arc_root="clean")
    print("zip:", clean_zip.name, f"{clean_zip.stat().st_size / 1e6:.1f} MB")
    dedup_zip = dist / "printed-digits-dedup.zip"
    zip_tree(out / "dedup", dedup_zip, arc_root="dedup")
    print("zip:", dedup_zip.name, f"{dedup_zip.stat().st_size / 1e6:.1f} MB")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
