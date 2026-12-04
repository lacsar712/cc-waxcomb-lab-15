# -*- coding: utf-8 -*-
"""三联读齐备集合（巢脾/水分折射/掺假）账册。

唯一对外"可立灌装"集合的事实源，单轨：
- 各工序写口在状态落成后调 sync_triad 重算（键捺进/剔出）；
- fill_svc 立灌只读本集合 is_triad_ready，未齐一律拒，不另立影子账；
- 拒回（未清/退蜜等）不写入齐备，只读归档于各工序正式表。
"""
from __future__ import annotations

from typing import Any

from db import connect, now_iso

COMB_READY_STATUS = "已抽"
MOISTURE_READY_STATUS = "已测"
ADUL_READY_STATUS = ("已清", "退蜜")  # 退蜜属已出结论；标签另有退蜜封存闸

LEDGER_TABLE = "triad_ready_ledger"


def evaluate_shift(shift_no: str) -> dict[str, Any]:
    """读三张正式表，重算三项齐备布尔与指纹（不写任何账）。"""
    with connect() as conn:
        comb = conn.execute(
            "SELECT status FROM comb_sample WHERE shift_no=? ORDER BY id DESC LIMIT 1",
            (shift_no,),
        ).fetchone()
        moist = conn.execute(
            "SELECT status FROM moisture_refract WHERE shift_no=? ORDER BY id DESC LIMIT 1",
            (shift_no,),
        ).fetchone()
        adul = conn.execute(
            "SELECT status FROM adulteration_screen WHERE shift_no=? ORDER BY id DESC LIMIT 1",
            (shift_no,),
        ).fetchone()

    comb_ready = bool(comb and comb["status"] == COMB_READY_STATUS)
    moisture_ready = bool(moist and moist["status"] == MOISTURE_READY_STATUS)
    adul_ready = bool(adul and adul["status"] in ADUL_READY_STATUS)
    ready = comb_ready and moisture_ready and adul_ready
    fingerprint = "%s|%s|%s" % (
        (comb["status"] if comb else "-"),
        (moist["status"] if moist else "-"),
        (adul["status"] if adul else "-"),
    )
    return {
        "shift_no": shift_no,
        "comb_ready": comb_ready,
        "moisture_ready": moisture_ready,
        "adulteration_ready": adul_ready,
        "ready": ready,
        "fingerprint": fingerprint,
    }


def sync_triad(shift_no: str, actor: str = "system") -> dict[str, Any]:
    """按三张正式表现状重算并 upsert 齐备账册，返回最新判定。"""
    verdict = evaluate_shift(shift_no)
    ts = now_iso()
    with connect() as conn:
        conn.execute(
            "INSERT INTO " + LEDGER_TABLE +
            "(shift_no, comb_ready, moisture_ready, adulteration_ready, fingerprint, actor, created_at, updated_at)"
            " VALUES(?,?,?,?,?,?,?,?)"
            " ON CONFLICT(shift_no) DO UPDATE SET"
            " comb_ready=excluded.comb_ready, moisture_ready=excluded.moisture_ready,"
            " adulteration_ready=excluded.adulteration_ready, fingerprint=excluded.fingerprint,"
            " actor=excluded.actor, updated_at=excluded.updated_at",
            (
                shift_no,
                int(verdict["comb_ready"]),
                int(verdict["moisture_ready"]),
                int(verdict["adulteration_ready"]),
                verdict["fingerprint"],
                actor,
                ts,
                ts,
            ),
        )
        conn.commit()
    return verdict


def is_triad_ready(shift_no: str) -> bool:
    """立灌唯一准入：齐备账册中该班次三项全绿。账册无记录即未齐。"""
    with connect() as conn:
        row = conn.execute(
            "SELECT comb_ready, moisture_ready, adulteration_ready FROM " + LEDGER_TABLE
            + " WHERE shift_no=?",
            (shift_no,),
        ).fetchone()
    if not row:
        return False
    return bool(row["comb_ready"] and row["moisture_ready"] and row["adulteration_ready"])


def missing_dims(shift_no: str) -> list[str]:
    """返回缺失项中文名，供拒因落灌装条/联读条。"""
    verdict = evaluate_shift(shift_no)
    missing: list[str] = []
    if not verdict["comb_ready"]:
        missing.append("巢脾")
    if not verdict["moisture_ready"]:
        missing.append("水分折射")
    if not verdict["adulteration_ready"]:
        missing.append("掺假")
    return missing


def ready_shifts() -> list[str]:
    with connect() as conn:
        rows = conn.execute(
            "SELECT shift_no FROM " + LEDGER_TABLE
            + " WHERE comb_ready=1 AND moisture_ready=1 AND adulteration_ready=1 ORDER BY id"
        ).fetchall()
    return [r["shift_no"] for r in rows]
