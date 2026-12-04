# -*- coding: utf-8 -*-
"""SH-班章-06 三联读夹具：在独立临时库里搭出主链三套场景。

场景：
- 齐套班次 SH-FULL：巢脾已抽 + 水分已测 + 掺假已清，可立灌装。
- 三个单缺班次 SH-MISS-COMB / SH-MISS-MOIST / SH-MISS-ADUL：各缺一项。
- 全缺班次 SH-BARE：只有班次，三项全无。
"""
from __future__ import annotations

import os
import sys
import sqlite3
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

import pytest  # noqa: E402

import db  # noqa: E402
from pathlib import Path  # noqa: E402
from db import connect, ensure_db, now_iso  # noqa: E402
from services import hive_gate, triad_ledger  # noqa: E402


FULL = "SH-FULL"
MISS_COMB = "SH-MISS-COMB"
MISS_MOIST = "SH-MISS-MOIST"
MISS_ADUL = "SH-MISS-ADUL"
BARE = "SH-BARE"

# 全局自增，保证每个测试的内存库 URI 绝不复用（id() 地址可能被回收重用）
_LEDGER_SEQ = 0


@pytest.fixture()
def triad_db(monkeypatch):
    global _LEDGER_SEQ
    _LEDGER_SEQ += 1
    # 共享内存库：单调序号保证每测试独立库；holder 保活整库不被回收
    uri = "file:waxcomb_f15_%d_%d?mode=memory&cache=shared" % (os.getpid(), _LEDGER_SEQ)
    monkeypatch.setenv("WAXCOMB_DATA", uri)
    monkeypatch.setattr(db, "DATA", Path(uri))
    monkeypatch.setattr(db, "DB_PATH", Path(uri))
    holder = sqlite3.connect(uri, uri=True, check_same_thread=False)
    holder.row_factory = sqlite3.Row

    class _KeepOpen(sqlite3.Connection):
        """with 退出只结束事务、不关闭连接，保证共享内存库不被回收。"""

        def __exit__(self, exc_type, exc, tb):
            if exc_type is None:
                self.commit()
            else:
                self.rollback()
            return False

    def _connect():
        conn = sqlite3.connect(uri, uri=True, check_same_thread=False, factory=_KeepOpen)
        conn.row_factory = sqlite3.Row
        return conn

    # 每次调用给独立连接（同内存库共享缓存），并发写口才真正争锁；holder 保活整库
    monkeypatch.setattr(db, "connect", _connect)
    ensure_db()
    ts = now_iso()
    with _connect() as c:
        # 正式蜂群，保证班次/折射前置不被蜂群状态拦
        c.execute(
            "INSERT INTO hive_registry(hive_no, yard, frames, status, note, actor, created_at, updated_at)"
            " VALUES(?,?,?,?,?,?,?,?)",
            ("HV-F15", "班章场", 24.0, "正式", "f15", "t", ts, ts),
        )
        for shift in (FULL, MISS_COMB, MISS_MOIST, MISS_ADUL, BARE):
            c.execute(
                "INSERT INTO harvest_shift(shift_no, hive_no, target_baum, status, note, actor, created_at, updated_at)"
                " VALUES(?,?,?,?,?,?,?,?)",
                (shift, "HV-F15", 42.0, "已收工", "f15", "t", ts, ts),
            )

        def comb(shift):
            c.execute(
                "INSERT INTO comb_sample(sample_no, shift_no, cells_pct, status, note, actor, created_at, updated_at)"
                " VALUES(?,?,?,?,?,?,?,?)",
                ("CB-" + shift, shift, 85.0, "已抽", "f15", "t", ts, ts),
            )

        def moist(shift):
            c.execute(
                "INSERT INTO moisture_refract(refract_no, shift_no, brix, status, note, actor, created_at, updated_at)"
                " VALUES(?,?,?,?,?,?,?,?)",
                ("MR-" + shift, shift, 18.2, "已测", "f15", "t", ts, ts),
            )

        def adul(shift, status="已清"):
            c.execute(
                "INSERT INTO adulteration_screen(screen_no, shift_no, flag, status, note, actor, created_at, updated_at)"
                " VALUES(?,?,?,?,?,?,?,?)",
                ("AD-" + shift, shift, "无异常", status, "f15", "t", ts, ts),
            )

        # 齐套：三项全有
        comb(FULL); moist(FULL); adul(FULL)
        # 只缺巢脾：水分 + 掺假
        moist(MISS_COMB); adul(MISS_COMB)
        # 只缺水分：巢脾 + 掺假
        comb(MISS_MOIST); adul(MISS_MOIST)
        # 只缺掺假：巢脾 + 水分（掺假记录处于未清）
        comb(MISS_ADUL); moist(MISS_ADUL)
        c.execute(
            "INSERT INTO adulteration_screen(screen_no, shift_no, flag, status, note, actor, created_at, updated_at)"
            " VALUES(?,?,?,?,?,?,?,?)",
            ("AD-" + MISS_ADUL, MISS_ADUL, "待查", "未清", "f15", "t", ts, ts),
        )
        c.commit()
    # 裸 SQL 造数后回填齐备账册，模拟历史账实对齐
    for shift in (FULL, MISS_COMB, MISS_MOIST, MISS_ADUL, BARE):
        triad_ledger.sync_triad(shift, "fixture")
    yield uri
    holder.close()


def fill_lamp(shift: str) -> dict:
    snap = hive_gate.snapshot(shift)
    return next(chk for chk in snap["readiness"]["checks"] if chk["code"] == "fill")


def fill_total() -> int:
    with connect() as c:
        return c.execute("SELECT COUNT(*) c FROM fill_batch").fetchone()["c"]
