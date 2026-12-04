# -*- coding: utf-8 -*-
"""失败测乙 · hive_gate / comb_svc / moisture_svc / adulteration_svc：
齐套灯把三项未齐涂成可立绿。

收口要求：
- 任一项缺，联读 fill 灯必须红（ok=False），三项齐备才绿。
- triage 阻断队列必须把三项未齐（含只缺巢脾/只缺水分）刷出来，不能只剩掺假一维。
- 三联读跨表账实对账：各工序写口的状态与 gate 快照/齐备集合一致，无影子双轨。
- 沿 SH-班章-06 逐页：巢脾抽检→水分折射→掺假筛查→标签封存链路一致。
"""
from __future__ import annotations

import pytest

from tests._wc_f15_fixture import (  # noqa: E402
    BARE,
    FULL,
    MISS_ADUL,
    MISS_COMB,
    MISS_MOIST,
    fill_lamp,
    triad_db,
)
from db import connect  # noqa: E402
from services import adulteration_svc, comb_svc, fill_svc, hive_gate, moisture_svc  # noqa: E402
from services.triad_ledger import is_triad_ready  # noqa: E402


UNREADY = [MISS_COMB, MISS_MOIST, MISS_ADUL, BARE]


@pytest.mark.usefixtures("triad_db")
@pytest.mark.parametrize("shift", UNREADY)
def test_fill_lamp_red_when_any_triad_missing(shift):
    lamp = fill_lamp(shift)
    assert lamp["ok"] is False
    # 齐备集合不得把未齐班次收录
    assert is_triad_ready(shift) is False


@pytest.mark.usefixtures("triad_db")
def test_fill_lamp_green_only_when_all_three_present():
    lamp = fill_lamp(FULL)
    assert lamp["ok"] is True
    assert is_triad_ready(FULL) is True


@pytest.mark.usefixtures("triad_db")
@pytest.mark.parametrize("shift", [MISS_COMB, MISS_MOIST, MISS_ADUL, BARE])
def test_triage_flags_each_unready_shift_not_just_adulteration(shift):
    refs = {item["ref"] for item in hive_gate.triage()["items"]}
    assert shift in refs, "三联读阻断队列漏报未齐班次：%s" % shift


@pytest.mark.usefixtures("triad_db")
def test_cross_table_reconciliation_matches_gate():
    """各工序正式表状态 ↔ gate 快照 ↔ 齐备集合，三方账实一致。"""
    snap = hive_gate.snapshot(FULL)
    assert snap["comb"]["status"] == "已抽"
    assert snap["moisture"]["status"] == "已测"
    assert snap["adulteration"]["status"] == "已清"
    assert is_triad_ready(FULL) is True

    snap_bare = hive_gate.snapshot(BARE)
    assert snap_bare["comb"] is None
    assert snap_bare["moisture"] is None
    assert snap_bare["adulteration"] is None
    assert is_triad_ready(BARE) is False


@pytest.mark.usefixtures("triad_db")
def test_page_chain_comb_moisture_adulteration_then_fill_then_label():
    """逐页主链：裸班次补齐三项后，灯由红转绿、齐备集合才收录，随后可立灌可封存。"""
    from db import now_iso
    ts = now_iso()
    assert fill_lamp(BARE)["ok"] is False

    with connect() as c:
        c.execute(
            "INSERT INTO comb_sample(sample_no, shift_no, cells_pct, status, note, actor, created_at, updated_at)"
            " VALUES(?,?,?,?,?,?,?,?)",
            ("CB-BARE", BARE, 80.0, "已抽", "f15", "t", ts, ts),
        )
        c.commit()
    comb_svc.sync_triad(BARE)
    assert fill_lamp(BARE)["ok"] is False  # 仍缺水分/掺假

    with connect() as c:
        c.execute(
            "INSERT INTO moisture_refract(refract_no, shift_no, brix, status, note, actor, created_at, updated_at)"
            " VALUES(?,?,?,?,?,?,?,?)",
            ("MR-BARE", BARE, 18.0, "已测", "f15", "t", ts, ts),
        )
        c.commit()
    moisture_svc.sync_triad(BARE)
    assert fill_lamp(BARE)["ok"] is False  # 仍缺掺假

    with connect() as c:
        c.execute(
            "INSERT INTO adulteration_screen(screen_no, shift_no, flag, status, note, actor, created_at, updated_at)"
            " VALUES(?,?,?,?,?,?,?,?)",
            ("AD-BARE", BARE, "无异常", "已清", "f15", "t", ts, ts),
        )
        c.commit()
    adulteration_svc.sync_triad(BARE)
    # 三项补齐：灯转绿、齐备集合收录
    assert fill_lamp(BARE)["ok"] is True
    assert is_triad_ready(BARE) is True

    fill = fill_svc.create_item(
        {"fill_no": "FL-BARE", "shift_no": BARE, "liters": 60.0, "status": "待灌"},
        "dispatcher",
    )
    fill_svc.update_status(fill["id"], "灌装中", "dispatcher")
    from services import label_svc
    label = label_svc.create_item(
        {"label_no": "LB-BARE", "fill_no": "FL-BARE", "batch_code": "WX-BARE", "status": "草稿"},
        "dispatcher",
    )
    sealed = label_svc.update_status(label["id"], "已封存", "dispatcher")
    assert sealed["status"] == "已封存"


@pytest.mark.usefixtures("triad_db")
def test_no_shadow_dual_track_unready_not_in_ready_set():
    """未齐班次即便有人尝试立灌，也不得沉出影子齐备记录。"""
    with pytest.raises(ValueError):
        fill_svc.create_item(
            {"fill_no": "FL-X", "shift_no": MISS_COMB, "liters": 10.0, "status": "待灌"},
            "dispatcher",
        )
    assert is_triad_ready(MISS_COMB) is False
    with connect() as c:
        assert c.execute(
            "SELECT COUNT(*) c FROM fill_batch WHERE shift_no=?", (MISS_COMB,)
        ).fetchone()["c"] == 0
