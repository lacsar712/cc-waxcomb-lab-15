# -*- coding: utf-8 -*-
"""失败测甲 · fill_svc：三项未齐仍写出灌装批，且正式灌装计数上涨。

收口要求：
- 任一未齐班次点立灌装批，写口必须拒（ValueError，拒因落联读/灌装条语义）。
- 灌装正式表 fill_batch 零增；三项状态保持原样、未被偷立。
- 齐套班次可正常立批；立批后不得再为同一班次双立。
"""
from __future__ import annotations

import pytest

from tests._wc_f15_fixture import (  # noqa: E402
    BARE,
    FULL,
    MISS_ADUL,
    MISS_COMB,
    MISS_MOIST,
    fill_total,
    triad_db,
)
from db import connect  # noqa: E402
from services import fill_svc  # noqa: E402


UNREADY = [MISS_COMB, MISS_MOIST, MISS_ADUL, BARE]


def _open_fill(shift: str, no: str):
    return fill_svc.create_item(
        {"fill_no": no, "shift_no": shift, "liters": 100.0, "status": "待灌"},
        "dispatcher",
    )


@pytest.mark.usefixtures("triad_db")
@pytest.mark.parametrize("shift", UNREADY)
def test_unready_shift_cannot_open_fill_and_zero_growth(shift):
    before = fill_total()
    with pytest.raises(ValueError):
        _open_fill(shift, "FL-" + shift)
    # 灌装正式零增
    assert fill_total() == before
    # 三项原状态未被偷改（仅核对该班次实际存在的工序记录）
    with connect() as c:
        comb_row = c.execute(
            "SELECT status FROM comb_sample WHERE shift_no=?", (shift,)
        ).fetchone()
        if comb_row:
            assert comb_row["status"] == "已抽"
        moist_row = c.execute(
            "SELECT status FROM moisture_refract WHERE shift_no=?", (shift,)
        ).fetchone()
        if moist_row:
            assert moist_row["status"] == "已测"
        adul_row = c.execute(
            "SELECT status FROM adulteration_screen WHERE shift_no=?", (shift,)
        ).fetchone()
        if adul_row:
            assert adul_row["status"] in ("已清", "未清")


@pytest.mark.usefixtures("triad_db")
def test_ready_shift_can_open_fill_once():
    before = fill_total()
    item = _open_fill(FULL, "FL-FULL-1")
    assert item["shift_no"] == FULL
    assert fill_total() == before + 1
    # 同一齐套班次已立批后，再立必须拒，禁止同窗双轨/双落
    with pytest.raises(ValueError):
        _open_fill(FULL, "FL-FULL-2")
    assert fill_total() == before + 1


@pytest.mark.usefixtures("triad_db")
def test_reject_reason_surfaces_triad_block():
    # 拒因须点明三联读缺项，而非只盯掺假一维
    with pytest.raises(ValueError) as ei:
        _open_fill(MISS_COMB, "FL-NOCOMB")
    msg = str(ei.value)
    assert "巢脾" in msg or "三项" in msg
