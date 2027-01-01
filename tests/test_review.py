from __future__ import annotations

import json
import shutil
import threading
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any

import pytest
from PIL import Image

from tools.training.printed_digits import merge_units, review


def _mask(path: Path, w: int, h: int) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    img = Image.new("L", (w, h), 0)
    # 画一个不对称的墨迹，保证可放大并便于辨认
    for y in range(1, h - 1):
        for x in range(1, w - 1):
            if (x + y) % 3 != 0:
                img.putpixel((x, y), 255)
    img.save(path)


def _make_dataset(root: Path) -> tuple[Path, Path, dict[str, dict[str, Any]]]:
    data_root = root / "data"
    data_root.mkdir(parents=True)
    unit_key = "P/bass/u1"
    specs = [
        ("P/bass/u1:c1:g0", "tab", "c1_g0", 6, 10, 1, 1),
        ("P/bass/u1:c1:g1", "tab", "c1_g1", 7, 11, 1, 1),
        ("P/bass/u1:pm_p1_x5_y6_w6_h10", "printed_measure", "pm_p1_x5_y6_w6_h10", 6, 10, 0, 1),
        ("P/bass/u1:pm_p1_x20_y6_w6_h10", "printed_measure", "pm_p1_x20_y6_w6_h10", 6, 10, 0, 1),
        ("P/bass/u1:pm_p1_x40_y6_w6_h10", "printed_measure", "pm_p1_x40_y6_w6_h10", 6, 10, 0, 1),
        ("P/bass/u1:mr_p1_x5_y6_w8_h12", "multi_rest_count", "mr_p1_x5_y6_w8_h12", 8, 12, 0, 1),
    ]
    records: list[dict[str, Any]] = []
    by_id: dict[str, dict[str, Any]] = {}
    for cid, source, export_id, w, h, page, system in specs:
        rel_mask = f"raw/{unit_key}/export/masks/{export_id}.png"
        _mask(data_root / rel_mask, w, h)
        cbox = [0, 0, 5 + w + 8, 6 + h + 8]
        rel_context = f"raw/{unit_key}/export/contexts/{export_id}.png"
        ctx_path = data_root / rel_context
        ctx_path.parent.mkdir(parents=True, exist_ok=True)
        ctx_img = Image.new("L", (cbox[2] - cbox[0], cbox[3] - cbox[1]), 240)
        for yy in range(6, 6 + h):
            for xx in range(5, 5 + w):
                ctx_img.putpixel((xx, yy), 40)
        ctx_img.save(ctx_path)
        rec = {
            "candidate_id": cid,
            "export_id": export_id,
            "unit": "u1",
            "unit_key": unit_key,
            "cls": "P",
            "instrument": "bass",
            "source": source,
            "source_group": "tab" if source == "tab" else "non_tab",
            "page": page,
            "system": system,
            "cell_index": 1,
            "bbox": [5, 6, 5 + w, 6 + h],
            "width": w,
            "height": h,
            "coord_space": "tab_input" if source == "tab" else "skeleton_virtual_page",
            "mask_path": rel_mask,
            "context_path": rel_context,
            "context_bbox": cbox,
            "context_width": cbox[2] - cbox[0],
            "context_height": cbox[3] - cbox[1],
        }
        records.append(rec)
        by_id[cid] = rec
    manifest = data_root / "manifest.jsonl"
    manifest.write_text(
        "".join(json.dumps(r, ensure_ascii=False, sort_keys=True) + "\n" for r in records),
        encoding="utf-8",
        newline="\n",
    )
    excluded_cid = "P/bass/u1:pm_p1_x20_y6_w6_h10"
    exclusions = data_root / "timesig_exclusions.json"
    exclusions.write_text(
        json.dumps(
            {
                "schema_version": 1,
                "excluded": [
                    {
                        "candidate_id": excluded_cid,
                        "unit_key": unit_key,
                        "source": "printed_measure",
                        "source_group": "non_tab",
                        "reason": "sg_time",
                    }
                ],
            }
        ),
        encoding="utf-8",
    )
    return manifest, exclusions, by_id


def _prepare(tmp_path: Path) -> tuple[Path, dict[str, dict[str, Any]], Path, Path]:
    manifest, exclusions, by_id = _make_dataset(tmp_path)
    root = tmp_path / "review"
    summary = review.prepare_workspace(
        manifest_path=manifest,
        review_root=root,
        exclusions_path=exclusions,
        sources=["tab", "printed_measure", "multi_rest_count"],
    )
    assert summary["total"] == 6
    assert summary["created"] == 6
    assert summary["excluded_timesig"] == 1
    return root, by_id, manifest, exclusions


def _fname(rec: dict[str, Any]) -> str:
    return review.candidate_filename(rec)


def test_prepare_creates_enlarged_previews_in_source_inboxes_and_excludes_timesig(
    tmp_path: Path,
) -> None:
    root, by_id, manifest, exclusions = _prepare(tmp_path)
    tab_rec = by_id["P/bass/u1:c1:g0"]
    pm_rec = by_id["P/bass/u1:pm_p1_x5_y6_w6_h10"]
    exc_rec = by_id["P/bass/u1:pm_p1_x20_y6_w6_h10"]
    mr_rec = by_id["P/bass/u1:mr_p1_x5_y6_w8_h12"]

    tab_path = root / "inbox" / "tab" / _fname(tab_rec)
    pm_path = root / "inbox" / "printed_measure" / _fname(pm_rec)
    mr_path = root / "inbox" / "multi_rest_count" / _fname(mr_rec)
    exc_path = root / "excluded_timesig" / _fname(exc_rec)
    for path in (tab_path, pm_path, mr_path, exc_path):
        assert path.is_file(), path
    for label in review.LABEL_DIRS:
        assert (root / label).is_dir()
        assert not any((root / label).iterdir())

    with Image.open(tab_path) as im:
        assert im.size[0] > tab_rec["width"]
        assert im.size[1] > tab_rec["height"]
        assert im.mode == "L"
        assert im.info["candidate_id"] == tab_rec["candidate_id"]
        assert im.info["source"] == "tab"
        # 白底黑墨：边框外是浅灰，留白处是纸，内部应有墨
        assert im.getpixel((0, 0)) == 225
        assert im.getpixel((5, 5)) == 255
        lo, hi = im.getextrema()
        assert lo == 0 and hi == 255

    meta = json.loads((root / "workspace.json").read_text(encoding="utf-8"))
    assert meta["manifest_sha256"] == review._sha256_file(manifest)
    assert meta["counts"]["total"] == 6
    assert meta["counts"]["excluded_timesig"] == 1
    assert meta["sources"] == ["tab", "printed_measure", "multi_rest_count"]
    assert (root / "README.md").is_file()

    # 上下文预览：白底黑墨 mask 之外的灰度上下文，红框标候选；放在只读 contexts/ 下
    context_path = root / "contexts" / _fname(tab_rec)
    assert context_path.is_file()
    with Image.open(context_path) as cim:
        assert cim.mode == "RGB"
        assert cim.width > tab_rec["context_width"]
        assert cim.height > tab_rec["context_height"]
        assert cim.info["candidate_id"] == tab_rec["candidate_id"]
        # 候选区域应含红色框线（至少能找到红色像素）
        raw = cim.tobytes()
        assert any(
            raw[i] > 150 and raw[i + 1] < 100 and raw[i + 2] < 100
            for i in range(0, len(raw), 3)
        )

    # 幂等：已存在的文件不重建、不重置已移动的标签
    tab_path.rename(root / "7" / tab_path.name)
    summary2 = review.prepare_workspace(
        manifest_path=manifest,
        review_root=root,
        exclusions_path=exclusions,
        sources=["tab", "printed_measure", "multi_rest_count"],
    )
    assert summary2["created"] == 0
    assert summary2["already_present"] == 6
    assert (root / "7" / tab_path.name).is_file()
    assert not tab_path.exists()

    # 同一工作区换参数应拒绝，避免悄悄改选集
    with pytest.raises(review.ReviewError):
        review.prepare_workspace(
            manifest_path=manifest,
            review_root=root,
            exclusions_path=exclusions,
            sources=["tab"],
        )


def test_move_images_between_folders_becomes_labels_and_progress(tmp_path: Path) -> None:
    root, by_id, _manifest, _exclusions = _prepare(tmp_path)
    tab1 = by_id["P/bass/u1:c1:g0"]
    tab2 = by_id["P/bass/u1:c1:g1"]
    pm1 = by_id["P/bass/u1:pm_p1_x5_y6_w6_h10"]
    pm3 = by_id["P/bass/u1:pm_p1_x40_y6_w6_h10"]
    mr1 = by_id["P/bass/u1:mr_p1_x5_y6_w8_h12"]
    exc = by_id["P/bass/u1:pm_p1_x20_y6_w6_h10"]

    def inbox_path(rec: dict[str, Any]) -> Path:
        return root / "inbox" / rec["source"] / _fname(rec)

    # 拖拽 = 重命名移动
    inbox_path(tab1).rename(root / "7" / _fname(tab1))
    inbox_path(tab2).rename(root / "X" / _fname(tab2))
    inbox_path(pm1).rename(root / "0" / _fname(pm1))
    inbox_path(mr1).rename(root / "other" / _fname(mr1))
    inbox_path(pm3).rename(root / "deferred" / _fname(pm3))

    summary = review.sync_workspace(root)
    assert summary["ok"] is True
    assert summary["reviewed"] == 4
    assert summary["positive"] == 3
    assert summary["label_counts"]["7"] == 1
    assert summary["label_counts"]["X"] == 1
    assert summary["label_counts"]["0"] == 1
    assert summary["label_counts"]["other"] == 1
    assert summary["deferred"] == 1
    assert summary["excluded_timesig"] == 1
    assert summary["unlabeled"] == 0
    assert summary["remaining_total"] == 1
    assert summary["by_source"]["tab"]["positive"] == 1
    assert summary["by_source"]["tab"]["X"] == 1
    assert summary["by_source"]["multi_rest_count"]["other"] == 1

    labels_path = root / "state" / "labels.jsonl"
    rows = [json.loads(line) for line in labels_path.read_text(encoding="utf-8").splitlines()]
    labels = {row["candidate_id"]: row["label"] for row in rows}
    assert labels == {
        tab1["candidate_id"]: "7",
        tab2["candidate_id"]: "X",
        pm1["candidate_id"]: "0",
        mr1["candidate_id"]: "other",
    }
    assert rows == sorted(rows, key=lambda r: r["candidate_id"])
    for row in rows:
        assert row["review_stage"] == "first_pass"
        assert row["review_status"] == "unverified_second_review"
        assert row["review_method"] == "folder_location"
        assert row["source"] == by_id[row["candidate_id"]]["source"]
        assert row["unit_key"] == "P/bass/u1"
        assert row["manifest_sha256"] == review.load_manifest(root.parent / "data" / "manifest.jsonl")[1]
        assert "mask_sha256" in row and "export_schema_version" in row
    assert "label" in rows[0]

    exclusions_rows = [
        json.loads(line)
        for line in (root / "state" / "exclusions.jsonl").read_text(encoding="utf-8").splitlines()
    ]
    assert [r["candidate_id"] for r in exclusions_rows] == [exc["candidate_id"]]
    assert exclusions_rows[0]["reason"] == "sg_time"
    deferred_rows = [
        json.loads(line)
        for line in (root / "state" / "deferred.jsonl").read_text(encoding="utf-8").splitlines()
    ]
    assert [r["candidate_id"] for r in deferred_rows] == [pm3["candidate_id"]]
    assert (root / "state" / "summary.md").is_file()

    # 改标：7 -> 1；历史记录 from/to
    (root / "7" / _fname(tab1)).rename(root / "1" / _fname(tab1))
    summary2 = review.sync_workspace(root)
    assert summary2["ok"] is True
    rows2 = [
        json.loads(line)
        for line in labels_path.read_text(encoding="utf-8").splitlines()
    ]
    labels2 = {row["candidate_id"]: row["label"] for row in rows2}
    assert labels2[tab1["candidate_id"]] == "1"
    assert labels2[tab2["candidate_id"]] == "X"
    history = [
        json.loads(line)
        for line in (root / "state" / "sync_history.jsonl")
        .read_text(encoding="utf-8")
        .splitlines()
    ]
    assert any(
        e["candidate_id"] == tab1["candidate_id"] and e["from"] == "7" and e["to"] == "1"
        for e in history
    )

    # status / dry-run 不写快照
    summary_dry = review.sync_workspace(root, dry_run=True)
    assert summary_dry["ok"] is True and summary_dry["dry_run"] is True
    assert labels_path.read_text(encoding="utf-8") == "".join(
        json.dumps(r, ensure_ascii=False, sort_keys=True) + "\n" for r in rows2
    )


def test_conflicts_unknown_missing_and_timesig_policy_fail_loud(tmp_path: Path) -> None:
    root, by_id, _manifest, _exclusions = _prepare(tmp_path)
    tab1 = by_id["P/bass/u1:c1:g0"]
    tab2 = by_id["P/bass/u1:c1:g1"]
    exc = by_id["P/bass/u1:pm_p1_x20_y6_w6_h10"]
    src = root / "inbox" / "tab" / _fname(tab1)
    labels_path = root / "state" / "labels.jsonl"

    # 复制产生重复候选
    shutil.copy2(src, root / "0" / src.name)
    res = review.sync_workspace(root)
    assert res["ok"] is False
    assert any("同一候选出现多份" in e for e in res["errors"])
    assert not labels_path.exists()
    (root / "0" / src.name).unlink()

    # 未知图片
    unknown = root / "0" / "mystery.png"
    Image.new("L", (8, 8), 0).save(unknown)
    res = review.sync_workspace(root)
    assert res["ok"] is False
    assert any("未知图片" in e for e in res["errors"])
    unknown.unlink()

    # 删除候选文件
    tmp_backup = tmp_path / "backup.png"
    shutil.move(src, tmp_backup)
    res = review.sync_workspace(root)
    assert res["ok"] is False
    assert any("候选图片缺失" in e for e in res["errors"])
    shutil.move(tmp_backup, src)

    # 拍号候选被移出 excluded_timesig
    exc_src = root / "excluded_timesig" / _fname(exc)
    exc_backup = root / "3" / exc_src.name
    exc_src.rename(exc_backup)
    res = review.sync_workspace(root)
    assert res["ok"] is False
    assert any("拍号排除候选必须留在 excluded_timesig" in e for e in res["errors"])
    exc_backup.rename(exc_src)

    # 普通候选被放进 excluded_timesig
    tab2_src = root / "inbox" / "tab" / _fname(tab2)
    tab2_src.rename(root / "excluded_timesig" / tab2_src.name)
    res = review.sync_workspace(root)
    assert res["ok"] is False
    assert any("非拍号候选不应放入 excluded_timesig" in e for e in res["errors"])
    (root / "excluded_timesig" / tab2_src.name).rename(tab2_src)

    # 恢复后应通过
    assert review.sync_workspace(root)["ok"] is True


def test_renamed_file_is_recovered_from_embedded_png_metadata(tmp_path: Path) -> None:
    root, by_id, _manifest, _exclusions = _prepare(tmp_path)
    tab1 = by_id["P/bass/u1:c1:g0"]
    src = root / "inbox" / "tab" / _fname(tab1)
    renamed = src.with_name("renamed_by_user.png")
    src.rename(renamed)

    summary = review.sync_workspace(root)
    assert summary["ok"] is True
    assert summary["renamed_files"] == [
        {"candidate_id": tab1["candidate_id"], "path": "inbox/tab/renamed_by_user.png"}
    ]
    renamed.rename(root / "5" / renamed.name)
    summary2 = review.sync_workspace(root)
    assert summary2["ok"] is True
    rows = [
        json.loads(line)
        for line in (root / "state" / "labels.jsonl").read_text(encoding="utf-8").splitlines()
    ]
    assert {r["candidate_id"]: r["label"] for r in rows} == {tab1["candidate_id"]: "5"}


def test_review_state_queue_move_undo_and_http_api(tmp_path: Path) -> None:
    root, by_id, _manifest, _exclusions = _prepare(tmp_path)
    tab1 = by_id["P/bass/u1:c1:g0"]
    tab2 = by_id["P/bass/u1:c1:g1"]
    exc = by_id["P/bass/u1:pm_p1_x20_y6_w6_h10"]

    state = review.ReviewState(root)
    assert set(state.queue("tab")) == {tab1["candidate_id"], tab2["candidate_id"]}
    assert set(state.queue("printed_measure")) == {
        by_id["P/bass/u1:pm_p1_x5_y6_w6_h10"]["candidate_id"],
        by_id["P/bass/u1:pm_p1_x40_y6_w6_h10"]["candidate_id"],
    }
    with pytest.raises(review.ReviewError, match="拍号排除"):
        state.move(exc["candidate_id"], "3")

    res = state.move(tab1["candidate_id"], "9")
    assert res["ok"] is True and res["changed"] is True
    assert res["overview"]["label_counts"]["9"] == 1
    assert tab1["candidate_id"] not in state.queue("tab")
    assert (root / "9" / _fname(tab1)).is_file()
    undo = state.undo()
    assert undo["item"]["zone"] == "inbox/tab"
    assert set(state.queue("tab")) == {tab1["candidate_id"], tab2["candidate_id"]}

    server, _state = review.create_review_server(root, port=0)
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    base = f"http://127.0.0.1:{port}"
    try:
        with urllib.request.urlopen(base + "/api/overview") as resp:
            overview = json.loads(resp.read().decode("utf-8"))
        assert overview["total"] == 6
        assert overview["label_counts"]["9"] == 0
        with urllib.request.urlopen(base + "/api/queue?source=tab") as resp:
            queue = json.loads(resp.read().decode("utf-8"))["queue"]
        assert len(queue) == 2
        with urllib.request.urlopen(
            base + "/api/item?cid=" + urllib.parse.quote(tab1["candidate_id"], safe="")
        ) as resp:
            item = json.loads(resp.read().decode("utf-8"))
        assert item["source"] == "tab" and item["zone"] == "inbox/tab"
        with urllib.request.urlopen(
            base + "/api/image?cid=" + urllib.parse.quote(tab1["candidate_id"], safe="")
        ) as resp:
            assert resp.headers["Content-Type"] == "image/png"
            assert resp.read()[:8] == b"\x89PNG\r\n\x1a\n"
        assert item["context_url"] == "/api/context?cid=" + urllib.parse.quote(
            tab1["candidate_id"], safe=""
        )
        with urllib.request.urlopen(
            base + "/api/context?cid=" + urllib.parse.quote(tab1["candidate_id"], safe="")
        ) as resp:
            assert resp.headers["Content-Type"] == "image/png"
            assert resp.read()[:8] == b"\x89PNG\r\n\x1a\n"
        with urllib.request.urlopen(base + "/") as resp:
            assert "矩阵复核" in resp.read().decode("utf-8")
        with urllib.request.urlopen(base + "/classic") as resp:
            assert "清洗审阅" in resp.read().decode("utf-8")
        req = urllib.request.Request(
            base + "/api/move",
            data=json.dumps({"cid": tab1["candidate_id"], "target": "4"}).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req) as resp:
            moved = json.loads(resp.read().decode("utf-8"))
        assert moved["ok"] is True
        assert (root / "4" / _fname(tab1)).is_file()
        assert not (root / "inbox" / "tab" / _fname(tab1)).exists()
        undo_req = urllib.request.Request(
            base + "/api/undo",
            data=b"{}",
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(undo_req) as resp:
            undone = json.loads(resp.read().decode("utf-8"))
        assert undone["item"]["zone"] == "inbox/tab"
        sync_req = urllib.request.Request(
            base + "/api/sync",
            data=b"{}",
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(sync_req) as resp:
            synced = json.loads(resp.read().decode("utf-8"))
        assert synced["ok"] is True and synced["summary"]["reviewed"] == 0
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)


def test_prepare_limit_per_source_is_deterministic_and_spans_units(tmp_path: Path) -> None:
    manifest, exclusions, _by_id = _make_dataset(tmp_path)
    # 构造更多单元以验证均匀抽样覆盖多个 unit
    records = [json.loads(line) for line in manifest.read_text(encoding="utf-8").splitlines()]
    data_root = manifest.parent
    for u in range(2, 7):
        for k in range(3):
            unit_key = f"P/bass/u{u}"
            eid = f"c{u}_{k}"
            cid = f"{unit_key}:{eid}"
            rel = f"raw/{unit_key}/export/masks/{eid}.png"
            _mask(data_root / rel, 5, 9)
            cbox = [0, 0, 13, 17]
            rel_context = f"raw/{unit_key}/export/contexts/{eid}.png"
            ctx_path = data_root / rel_context
            ctx_path.parent.mkdir(parents=True, exist_ok=True)
            Image.new("L", (13, 17), 240).save(ctx_path)
            records.append(
                {
                    "candidate_id": cid,
                    "export_id": eid,
                    "unit_key": unit_key,
                    "source": "tab",
                    "source_group": "tab",
                    "unit": f"u{u}",
                    "mask_path": rel,
                    "context_path": rel_context,
                    "context_bbox": cbox,
                    "context_width": 13,
                    "context_height": 17,
                    "width": 5,
                    "height": 9,
                    "page": 0,
                    "system": 1,
                    "cell_index": 1,
                    "bbox": [0, 0, 5, 9],
                    "coord_space": "tab_input",
                }
            )
    manifest.write_text(
        "".join(json.dumps(r, ensure_ascii=False, sort_keys=True) + "\n" for r in records),
        encoding="utf-8",
        newline="\n",
    )
    root = tmp_path / "review_limited"
    summary = review.prepare_workspace(
        manifest_path=manifest,
        review_root=root,
        exclusions_path=exclusions,
        sources=["tab"],
        limit_per_source=5,
    )
    assert summary["created"] == 5
    meta = json.loads((root / "workspace.json").read_text(encoding="utf-8"))
    units = {
        cid.split(":")[0] for cid in meta["candidate_ids"]
    }
    assert len(units) >= 4
    # 同样参数重复 prepare 幂等
    summary2 = review.prepare_workspace(
        manifest_path=manifest,
        review_root=root,
        exclusions_path=exclusions,
        sources=["tab"],
        limit_per_source=5,
    )
    assert summary2["created"] == 0 and summary2["already_present"] == 5


def test_prefill_matrix_batch_accept_relabel_and_http(tmp_path: Path) -> None:
    root, by_id, _manifest, _exclusions = _prepare(tmp_path)
    tab1 = by_id["P/bass/u1:c1:g0"]
    # 一条已确认种子 -> 其余 inbox 候选获得 kNN 初始标签建议（但仍不是标签）
    (root / "inbox" / "tab" / _fname(tab1)).rename(root / "7" / _fname(tab1))
    summary = review.prefill_suggestions(root, batch_size=2)
    assert summary["seeds"] == 1
    assert summary["suggested"] == 4
    assert summary["by_label"]["7"] == 4
    assert summary["batches"] == 2

    sync = review.sync_workspace(root)
    assert sync["ok"] is True and sync["reviewed"] == 1
    assert sync["pending_suggestions"] == 4
    assert sync["pending_by_label"]["7"] == 4
    labels = [
        json.loads(line)
        for line in (root / "state" / "labels.jsonl").read_text(encoding="utf-8").splitlines()
    ]
    assert len(labels) == 1  # 建议绝不进 labels

    state = review.ReviewState(root)
    m = state.matrix("pending", "7")
    assert m["batch_count"] == 2 and m["batch_total"] == 2
    assert [i["initial_label"] for i in m["items"]] == ["7", "7"]
    second = state.matrix("pending", "7", "7-b02")
    assert second["batch_total"] == 2
    first_cid = m["items"][0]["candidate_id"]
    second_cid = second["items"][0]["candidate_id"]
    # 矩阵改标：pending 项改到数字残片（digit_fragment）直接成为已确认标签
    res = state.matrix_relabel(first_cid, "digit_fragment")
    assert res["changed"] is True
    accepted = state.matrix_accept("7", "7-b01")
    assert accepted["accepted"] == 1  # 同批另一项（若仍是 inbox）通过
    assert state.overview()["pending_suggestions"] == 2
    # 确认某项后同步，labels 增加
    sync2 = review.sync_workspace(root)
    assert sync2["ok"] is True
    assert sync2["reviewed"] == 3
    labels2 = {
        json.loads(line)["candidate_id"]: json.loads(line)["label"]
        for line in (root / "state" / "labels.jsonl").read_text(encoding="utf-8").splitlines()
    }
    assert labels2[first_cid] == "digit_fragment"
    assert second_cid not in labels2  # 仍在第二批待复核
    # 已确认标签矩阵
    confirmed = state.matrix("confirmed", "digit_fragment")
    assert [i["candidate_id"] for i in confirmed["items"]] == [first_cid]

    server, _state = review.create_review_server(root, port=0)
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    base = f"http://127.0.0.1:{port}"
    try:
        with urllib.request.urlopen(
            base + "/api/matrix?kind=pending&label=7&batch_id=7-b02"
        ) as resp:
            payload = json.loads(resp.read().decode("utf-8"))
        assert payload["batch_id"] == "7-b02" and payload["batch_total"] == 2
        with urllib.request.urlopen(base + "/api/overview") as resp:
            overview = json.loads(resp.read().decode("utf-8"))
        assert overview["pending_suggestions"] == 2
        # 通过第二批（HTTP）
        req = urllib.request.Request(
            base + "/api/matrix/accept",
            data=json.dumps({"label": "7", "batch_id": "7-b02"}).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req) as resp:
            accepted_http = json.loads(resp.read().decode("utf-8"))
        assert accepted_http["ok"] is True and accepted_http["accepted"] == 2
        assert accepted_http["overview"]["pending_suggestions"] == 0
        assert accepted_http["overview"]["label_counts"]["7"] == 4
        # 已确认项通过 HTTP 改标
        req2 = urllib.request.Request(
            base + "/api/matrix/relabel",
            data=json.dumps({"cid": second_cid, "target": "other"}).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req2) as resp:
            relabel_http = json.loads(resp.read().decode("utf-8"))
        assert relabel_http["ok"] is True
        assert (root / "other" / _fname(by_id[second_cid])).is_file()
        assert relabel_http["overview"]["label_counts"]["other"] == 1
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)

def _write_merge_side(
    root: Path, records: list[dict[str, Any]], *, commit: str, exe: str, config: str
) -> None:
    root.mkdir(parents=True, exist_ok=True)
    manifest = root / "manifest.jsonl"
    manifest.write_text(
        "".join(json.dumps(r, ensure_ascii=False, sort_keys=True) + "\n" for r in records),
        encoding="utf-8",
        newline="\n",
    )
    meta = {
        "manifest_sha256": review._sha256_file(manifest),
        "provenance": {
            "product_commit": commit,
            "product_exe_sha256": exe,
            "config_sha256": config,
        },
    }
    (root / "dataset_meta.json").write_text(json.dumps(meta), encoding="utf-8")


def test_merge_units_fails_loud_on_provenance_or_unit_conflict(tmp_path: Path) -> None:
    main_out = tmp_path / "main"
    new_out = tmp_path / "new"
    review_root = tmp_path / "review"
    old = [{"candidate_id": "P/bass/u1:c1:g0", "unit_key": "P/bass/u1", "mask_sha256": "a"}]
    fresh = [{"candidate_id": "V/bass/u2:c1:g0", "unit_key": "V/bass/u2", "mask_sha256": "b"}]
    _write_merge_side(main_out, old, commit="base", exe="exe1", config="cfg1")
    _write_merge_side(new_out, fresh, commit="new", exe="exe2", config="cfg1")
    with pytest.raises(RuntimeError, match="product_exe_sha256"):
        merge_units.merge(main_out, new_out, review_root, prefill=False)

    dup_id = [{"candidate_id": "P/bass/u1:c1:g0", "unit_key": "V/bass/u3", "mask_sha256": "c"}]
    _write_merge_side(new_out, dup_id, commit="new", exe="exe1", config="cfg2")
    with pytest.raises(RuntimeError, match="config_sha256"):
        merge_units.merge(main_out, new_out, review_root, prefill=False)

    _write_merge_side(new_out, dup_id, commit="new", exe="exe1", config="cfg1")
    with pytest.raises(RuntimeError, match="重叠"):
        merge_units.merge(main_out, new_out, review_root, prefill=False)

    same_unit = [{"candidate_id": "P/bass/u1:c1:g9", "unit_key": "P/bass/u1", "mask_sha256": "d"}]
    _write_merge_side(new_out, same_unit, commit="new", exe="exe1", config="cfg1")
    with pytest.raises(RuntimeError, match="单元已存在"):
        merge_units.merge(main_out, new_out, review_root, prefill=False)
    assert not (main_out / "raw").exists()

def test_overview_cache_and_fast_snapshot_match_full_rescan(tmp_path: Path) -> None:
    root, by_id, _manifest, _exclusions = _prepare(tmp_path)
    tab1 = by_id["P/bass/u1:c1:g0"]
    (root / "inbox" / "tab" / _fname(tab1)).rename(root / "7" / _fname(tab1))
    review.prefill_suggestions(root, batch_size=2)
    review.sync_workspace(root)
    state = review.ReviewState(root)

    def fresh() -> dict[str, Any]:
        s = review._summarize_scan(
            state.meta, state.records_by_id, state.selected_ids, state.scan.placements
        )
        s.update(review._suggestions_summary(state.suggestions, state.scan.placements))
        return s

    assert state.overview() == fresh()
    pending = state.matrix("pending", "7")
    cid = pending["items"][0]["candidate_id"]
    state.matrix_relabel(cid, "digit_fragment")
    assert state.overview() == fresh()
    state.matrix_accept("7", pending["batch_id"])
    assert state.overview() == fresh()

    snap = state.snapshot()
    assert snap["reviewed"] == fresh()["reviewed"]
    labels = [
        json.loads(line)
        for line in (root / "state" / "labels.jsonl").read_text(encoding="utf-8").splitlines()
    ]
    assert len(labels) == snap["reviewed"]
    assert {r["candidate_id"]: r["label"] for r in labels}[cid] == "digit_fragment"
    sug_ids = {
        json.loads(line)["candidate_id"]
        for line in (root / "state" / "suggestions.jsonl").read_text(encoding="utf-8").splitlines()
    }
    assert cid not in sug_ids
    assert state.overview() == fresh()
    full = review.sync_workspace(root)
    assert full["ok"] is True and full["reviewed"] == snap["reviewed"]

def test_excluded_nondigit_is_not_a_label_or_negative_sample(tmp_path: Path) -> None:
    root, by_id, _manifest, _exclusions = _prepare(tmp_path)
    nd = by_id["P/bass/u1:c1:g0"]
    exc = by_id["P/bass/u1:pm_p1_x20_y6_w6_h10"]
    pending = by_id["P/bass/u1:c1:g1"]

    # 拍号候选必须留在 excluded_timesig，不能借 excluded_nondigit 绕过
    exc_src = root / "excluded_timesig" / _fname(exc)
    exc_src.rename(root / "excluded_nondigit" / exc_src.name)
    res = review.sync_workspace(root)
    assert res["ok"] is False
    assert any("拍号排除候选必须留在 excluded_timesig" in e for e in res["errors"])
    (root / "excluded_nondigit" / exc_src.name).rename(exc_src)

    # 任意普通候选可移入 excluded_nondigit：不计标签、不计 other、不算未审阅
    nd_path = root / "inbox" / "tab" / _fname(nd)
    nd_path.rename(root / "excluded_nondigit" / nd_path.name)
    summary = review.sync_workspace(root)
    assert summary["ok"] is True
    assert summary["excluded_nondigit"] == 1
    assert summary["excluded_timesig"] == 1
    assert summary["reviewed"] == 0
    assert summary["label_counts"]["other"] == 0
    assert summary["unlabeled"] == 4
    assert summary["by_source"]["tab"]["excluded_nondigit"] == 1
    assert summary["by_source"]["tab"]["unlabeled"] == 1
    assert summary["per_unit"]["P/bass/u1"]["excluded_nondigit"] == 1

    labels = [
        json.loads(line)
        for line in (root / "state" / "labels.jsonl").read_text(encoding="utf-8").splitlines()
    ]
    assert nd["candidate_id"] not in {r["candidate_id"] for r in labels}
    excluded = [
        json.loads(line)
        for line in (root / "state" / "exclusions.jsonl").read_text(encoding="utf-8").splitlines()
    ]
    row = next(r for r in excluded if r["candidate_id"] == nd["candidate_id"])
    assert row["status"] == "excluded_nondigit"
    assert row["reason"] == "nondigit_exclusion"
    md = (root / "state" / "summary.md").read_text(encoding="utf-8")
    assert "非数字剔除：**1**" in md

    # overview 缓存（增量路径）与全量扫描一致
    state = review.ReviewState(root)

    def fresh() -> dict[str, Any]:
        s = review._summarize_scan(
            state.meta, state.records_by_id, state.selected_ids, state.scan.placements
        )
        s.update(review._suggestions_summary(state.suggestions, state.scan.placements))
        return s

    assert state.overview() == fresh()
    state.matrix_relabel(pending["candidate_id"], "other")
    assert state.overview() == fresh()
    rec = state.records_by_id[nd["candidate_id"]]
    state._apply_placement_change_to_cache(rec, "excluded_nondigit", "other")
    state._apply_placement_change_to_cache(rec, "other", "excluded_nondigit")
    assert state.overview() == fresh()
    assert state.snapshot()["excluded_nondigit"] == 1
    assert review.sync_workspace(root)["ok"] is True

def test_triage_scores_drive_other_and_pending_order(tmp_path: Path) -> None:
    root, by_id, _manifest, _exclusions = _prepare(tmp_path)
    other_ids = [
        "P/bass/u1:c1:g0",
        "P/bass/u1:pm_p1_x5_y6_w6_h10",
        "P/bass/u1:mr_p1_x5_y6_w8_h12",
    ]
    for cid in other_ids:
        rec = by_id[cid]
        fname = review.candidate_filename(rec)
        (root / "inbox" / rec["source"] / fname).rename(root / "other" / fname)
    pending = ["P/bass/u1:c1:g1", "P/bass/u1:pm_p1_x40_y6_w6_h10"]
    review._write_jsonl(
        root / "state" / "suggestions.jsonl",
        [
            {"candidate_id": c, "suggested_label": "7", "batch_id": "7-b01", "batch_index": 1}
            for c in pending
        ],
    )
    review._write_jsonl(
        root / "state" / "triage.jsonl",
        [
            {"candidate_id": other_ids[0], "d_pos": 10, "d_other": 20, "margin": 10, "pred": "1"},
            {"candidate_id": other_ids[1], "d_pos": 20, "d_other": 50, "margin": 30, "pred": "4"},
            {"candidate_id": other_ids[2], "d_pos": 5, "d_other": 0, "margin": -5, "pred": "7"},
            {"candidate_id": pending[0], "d_pos": 20, "d_other": 30, "margin": 10, "pred": "1"},
            {"candidate_id": pending[1], "d_pos": 5, "d_other": 25, "margin": 20, "pred": "4"},
        ],
    )
    state = review.ReviewState(root)
    other = state.matrix("confirmed", "other")
    assert [i["candidate_id"] for i in other["items"]] == [
        other_ids[1],
        other_ids[0],
        other_ids[2],
    ]
    assert other["items"][0]["triage"]["pred"] == "4"
    pend = state.matrix("pending", "7")
    assert [i["candidate_id"] for i in pend["items"]] == [pending[1], pending[0]]
    assert pend["items"][0]["triage"]["d_pos"] == 5

def test_matrix_move_and_browse_excluded_nondigit_roundtrip(tmp_path: Path) -> None:
    root, by_id, _manifest, _exclusions = _prepare(tmp_path)
    rec = by_id["P/bass/u1:pm_p1_x5_y6_w6_h10"]
    cid = rec["candidate_id"]
    state = review.ReviewState(root)

    res = state.matrix_relabel(cid, "excluded_nondigit")
    assert res["ok"] is True and res["changed"] is True
    assert (root / "excluded_nondigit" / _fname(rec)).is_file()
    assert state.overview()["excluded_nondigit"] == 1

    m = state.matrix("confirmed", "excluded_nondigit")
    assert m["total"] == 1 and m["items"][0]["candidate_id"] == cid
    assert m["items"][0]["zone"] == "excluded_nondigit"

    back = state.matrix_relabel(cid, "0")
    assert back["changed"] is True
    assert state.matrix("confirmed", "excluded_nondigit")["total"] == 0
    assert state.matrix("confirmed", "0")["total"] == 1
    undone = state.undo()
    assert undone["item"]["zone"] == "excluded_nondigit"
    assert state.matrix("confirmed", "excluded_nondigit")["total"] == 1

    with pytest.raises(review.ReviewError, match="非法目标"):
        state.matrix_relabel(cid, "excluded_timesig")


def test_find_candidate_api_and_http(tmp_path: Path) -> None:
    root, by_id, _manifest, _exclusions = _prepare(tmp_path)
    state = review.ReviewState(root)
    cid = by_id["P/bass/u1:pm_p1_x5_y6_w6_h10"]["candidate_id"]

    exact = state.find(cid)
    assert exact["total"] == 1 and exact["items"][0]["candidate_id"] == cid
    assert exact["items"][0]["image_url"] and exact["items"][0]["context_url"]

    partial = state.find("pm_p1_x5")
    assert partial["total"] == 1 and partial["items"][0]["candidate_id"] == cid

    with pytest.raises(review.ReviewError):
        state.find("   ")
    with pytest.raises(review.ReviewError):
        state.find("pm_p1", limit=0)

    server, _state = review.create_review_server(root, port=0)
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    base = f"http://127.0.0.1:{port}"
    try:
        q = urllib.parse.quote("pm_p1_x5", safe="")
        with urllib.request.urlopen(base + "/api/find?q=" + q) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        assert data["total"] == 1 and data["items"][0]["candidate_id"] == cid

        with urllib.request.urlopen(
            base + "/api/matrix?kind=confirmed&label=excluded_nondigit"
        ) as resp:
            m = json.loads(resp.read().decode("utf-8"))
        assert m["kind"] == "confirmed" and m["total"] == 0
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)
