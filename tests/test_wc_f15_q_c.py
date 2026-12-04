# -*- coding: utf-8 -*-
"""失败测丙 · 争用 race_wc_triad_15：
同一未齐/齐套批次两端并发立灌，都成功即双落（红灯）。

收口要求：
- 齐套班次双会话并点立灌，只准一单成功，另一单拒（原子认领 + 单班唯一）。
- 未齐班次并发两端都必须拒，灌装正式零增。
- 跨表账实对账：fill_batch 每班次至多一条正式立批，无影子双轨。
"""
from __future__ import annotations

import threading

import pytest

from tests._wc_f15_fixture import BARE, FULL, MISS_COMB, fill_total, triad_db  # noqa: E402
from db import connect  # noqa: E402
from services import fill_svc  # noqa: E402


def _race_open(shift: str, fill_no: str, results: list, idx: int) -> None:
    # 每个线程使用独立连接（双会话），写口内部自行开连接
    try:
        item = fill_svc.create_item(
            {"fill_no": fill_no, "shift_no": shift, "liters": 88.0, "status": "待灌"},
            "race-%d" % idx,
        )
        results.append(("ok", item["fill_no"]))
    except Exception as e:  # noqa: BLE001
        results.append(("err", str(e)))


@pytest.mark.usefixtures("triad_db")
def test_concurrent_open_on_ready_shift_single_winner():
    before = fill_total()
    results: list[tuple] = []
    threads = [
        threading.Thread(target=_race_open, args=(FULL, "FL-RACE-READY", results, i))
        for i in range(2)
    ]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    winners = [r for r in results if r[0] == "ok"]
    losers = [r for r in results if r[0] == "err"]
    assert len(winners) == 1, "并发立灌双落：%s" % results
    assert len(losers) == 1
    # 正式灌装只增一条
    assert fill_total() == before + 1
    with connect() as c:
        n = c.execute(
            "SELECT COUNT(*) c FROM fill_batch WHERE shift_no=?", (FULL,)
        ).fetchone()["c"]
    assert n == 1


@pytest.mark.usefixtures("triad_db")
@pytest.mark.parametrize("shift", [MISS_COMB, BARE])
def test_concurrent_open_on_unready_shift_both_rejected(shift):
    before = fill_total()
    results: list[tuple] = []
    threads = [
        threading.Thread(target=_race_open, args=(shift, "FL-RACE-" + shift, results, i))
        for i in range(2)
    ]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    assert all(r[0] == "err" for r in results), "未齐班次并发仍立批：%s" % results
    assert fill_total() == before
    with connect() as c:
        n = c.execute(
            "SELECT COUNT(*) c FROM fill_batch WHERE shift_no=?", (shift,)
        ).fetchone()["c"]
    assert n == 0


@pytest.mark.usefixtures("triad_db")
def test_duplicate_fill_no_hard_constraint():
    """同号/同班灌装批硬唯一，防止绕过服务层双写（数据库层 UNIQUE）。"""
    import sqlite3
    import db as db_mod

    fill_svc.create_item(
        {"fill_no": "FL-DUP", "shift_no": FULL, "liters": 1.0, "status": "待灌"},
        "dispatcher",
    )
    # 用与被测库同 URI 的独立连接直插，绕开服务层，须撞硬约束
    uri = db_mod.DATA
    raw = sqlite3.connect(str(uri), uri=True, check_same_thread=False)
    try:
        with pytest.raises(sqlite3.IntegrityError):
            raw.execute(
                "INSERT INTO fill_batch(fill_no, shift_no, liters, status, note, actor, created_at, updated_at)"
                " VALUES(?,?,?,?,?,?,?,?)",
                ("FL-DUP", FULL, 2.0, "待灌", "x", "t", "now", "now"),
            )
            raw.commit()
    finally:
        raw.close()
