"""Build the printed-digits release in the MNIST-style IDX layout.

The release has two parts from the same first-pass snapshot:
  * original/: full candidate pool with native binary masks, contexts, manifest,
    first-pass labels and exclusions;
  * clean/: 11-class positive glyphs (0-9 + X) in IDX files, split by unit into
    train / test / external.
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


def normalize_mask(mask_path: Path, expected_width: int, expected_height: int) -> np.ndarray:
    """Mirror the product 16x24 canvas: area-average letterbox, then 5-tap blur."""
    with Image.open(mask_path) as source:
        if source.size != (expected_width, expected_height):
            raise ValueError(
                f"{mask_path}: size {source.size} != manifest "
                f"({expected_width}, {expected_height})"
            )
        pixels = np.asarray(source.convert("L"), dtype=np.uint8)
    ink = (pixels >= 128).astype(np.float64)
    src_h, src_w = ink.shape
    if src_h <= 0 or src_w <= 0:
        raise ValueError(f"{mask_path}: empty mask")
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
        if record["manifest_sha256"] != manifest_sha:
            raise ValueError(
                f"label {cid} bound to {record['manifest_sha256']}, manifest is {manifest_sha}"
            )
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
    meta = {
        "manifest_sha256": manifest_sha,
        "labels_sha256": sha256_file(labels_path),
        "exclusions_sha256": sha256_file(exclusions_path),
        "manifest_rows": len(manifest_rows),
        "label_rows": len(labels),
        "exclusion_rows": len(exclusions),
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
        for index, row in enumerate(chosen):
            cid = row["candidate_id"]
            label = labels_by_id[cid]["label"]
            images[index] = normalize_mask(
                data_root / row["mask_path"], int(row["width"]), int(row["height"])
            )
            labels[index] = CLASS_INDEX[label]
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
                }
            )
        write_idx_images(out_dir / f"{split}-images-idx3-ubyte.gz", images)
        write_idx_labels(out_dir / f"{split}-labels-idx1-ubyte.gz", labels)
        rows_by_split[split] = chosen
        labels_by_split[split] = labels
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
    write_clean_readme(out_dir, splits, excluded_units, meta, totals, class_counts)
    return {"totals": totals, "class_counts": class_counts}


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
) -> None:
    total = sum(totals.values())
    lines = [
        "# Printed Digits — clean 11-class set",
        "",
        "This directory is the cleaned training view of the Printed Digits release: only",
        "positive glyphs (`0`–`9` and `X`) are included, split by unit. It follows the MNIST",
        "distribution style: one gzip-compressed IDX file for images and one for labels per",
        "set. MNIST carries no dataset version number, and neither does this release; it is",
        "identified by the manifest hash below.",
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
        "`train`, `test` and `external` are unit-disjoint. P holdout units can share exact",
        "glyph masks with training P units; V has zero exact-mask overlap with P. Keep",
        "`mask_sha256` in `examples.csv` and report both instance-level and mask-deduplicated",
        "results. The excluded units above are derived/stress/low-content units:",
        "`gallery_without_tab` is derived from `staff_gallery`; `slur_tie_slide_stress` is a",
        "synthetic stress fixture; `P/piano/parade` has no positive glyphs.",
        "",
        "## Preprocessing",
        "",
        "Each image starts from the product binary mask (ink = 255, paper = 0). The 16×24",
        "canvas mirrors the product classifier input:",
        "",
        "1. preserve aspect ratio, scale with area-average resampling into 16×24 (letterbox, centered);",
        "2. apply the 5-tap separable Gaussian blur `1/16, 4/16, 6/16, 4/16, 1/16` with edge replication;",
        "3. round to uint8 (0–255) and store row-major.",
        "",
        "The product then L2-normalizes the 384-vector. To reproduce its feature exactly,",
        "divide the stored image by 255 and L2-normalize; the C++ path uses float32 before",
        "the uint8 export, so small quantization differences remain. Raw native-resolution",
        "masks and contexts are in the `original/` archive of the combined release.",
        "",
        "## Provenance and status",
        "",
        "- Source snapshot: first-pass cleaned candidates, 2026-12-31 (+08:00);",
        f"  manifest {meta['manifest_rows']:,} candidates; labels {meta['label_rows']:,}; exclusions {meta['exclusion_rows']:,}.",
        "- Product commit `7f1b57a592abcb22983cfaffaed624f23d0386c4`; exe sha256",
        "  `42dbf6cf2d4d73951d5d941120127ac8e4a2c8f9cb951d20fe7da3c31761ffa7`.",
        "- Labels are **first pass and have not been second-reviewed**; this is the",
        "  training-ready subset after filtering, not a final benchmark claim.",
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
        "  `other` and `digit_fragment` are non-target labels.",
        f"- `exclusions.jsonl` — the {meta['exclusion_rows']} candidates with no training label "
        f"({status_counts.get('excluded_nondigit', 0):,} `excluded_nondigit`, "
        f"{status_counts.get('excluded_timesig', 0):,} `excluded_timesig`).",
        "- `timesig_exclusions.json` — optional time-signature exclusion list (empty in this release).",
        "- `raw/<unit>/export/` — product-exported glyph masks (`glyphs/`, `nontab_masks/`),",
        "  page context crops (`contexts/`), and per-candidate export records (`cells/`,",
        "  `nontab_items/`). `mask_path` and `context_path` in the manifest resolve from",
        "  this directory.",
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
        "`clean/` keeps only the 11 positive classes (`0`–`9`, `X`), normalizes masks to the",
        "product 16×24 canvas, and applies the fixed unit-level train/test/external split.",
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
) -> None:
    total = sum(totals.values())
    lines = [
        "# Printed Digits",
        "",
        "A dataset of printed digits from guitar tablature and sheet-music images: TAB",
        "fret numbers (`0`–`9`), muted/ghost marks (`X`), printed measure numbers and",
        "related printed counts. This release contains two views of the same first-pass",
        "cleaning snapshot (2026-12-31 +08:00).",
        "",
        f"- `original/` — full first-pass candidate pool (**{meta['manifest_rows']:,}** candidates):",
        "  native-resolution masks and contexts, manifest, first-pass labels and exclusions.",
        f"- `clean/` — 11-class training set (**{total:,}** positive glyphs) in MNIST-style",
        "  IDX files, split by unit into train / test / external.",
        "",
        "This release has no version number, matching MNIST. It is identified by the",
        f"manifest sha256 `{meta['manifest_sha256']}` and the labels sha256",
        f"`{meta['labels_sha256']}`. The release date is 2026-12-31; the source product",
        "commit is `7f1b57a592abcb22983cfaffaed624f23d0386c4`.",
        "",
        "## Layout",
        "",
        "```text",
        "printed-digits/",
        "├── README.md",
        "├── LICENSE",
        "├── SHA256SUMS",
        "├── original/      # first-pass pool, raw masks/contexts, labels, exclusions",
        "└── clean/         # 0-9 + X, IDX train/test/external, examples.csv, split.json",
        "```",
        "",
        "Start with `original/README.md` for provenance and label definitions, and",
        "`clean/README.md` for the exact split and loading instructions.",
        "",
        "## Clean set at a glance",
        "",
        "| set | images | units |",
        "|---|---:|---|",
        f"| `train` | {totals['train']:,} | {len(splits['train'])} P units |",
        f"| `test` | {totals['test']:,} | {len(splits['test'])} P holdout units |",
        f"| `external` | {totals['external']:,} | {len(splits['external'])} V video-screenshot units |",
        f"| **total** | **{total:,}** | 11 classes (`0`–`9`, `X`) |",
        "",
        "Class order: `0 1 2 3 4 5 6 7 8 9 X` (X = index 10). The clean set excludes",
        "`other`, `digit_fragment`, `excluded_nondigit` and three",
        "derived/stress units; all remain visible in `original/`.",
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
    if not args.skip_original:
        build_original(data_root, out / "original", manifest_rows, labels_by_id, exclusions, meta)
        print("original: copied", len(units), "units")
    write_top_readme(out, meta, stats["totals"], splits, excluded_units)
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
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
