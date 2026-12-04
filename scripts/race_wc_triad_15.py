# -*- coding: utf-8 -*-
"""race_wc_triad_15 · SH-班章-06 三联读立灌并发勾连脚本（已登记）。

用途：双会话对同一班次并发点立灌装批，验证三联读闸 + 单班唯一约束下只准一单成功。
- 齐套班次：两会话并点，恰一单成功，另一单被闸（撞锁重试后撞唯一约束），正式灌装零双落。
- 未齐班次：两会话并点，双双被三联读闸拒，正式灌装零增。

运行（仓库根目录）：
    .venv/bin/python scripts/race_wc_triad_15.py
脚本使用独立临时库，不触碰 /data 正式账册；退出码 0 表示单轨守住，非 0 表示双落。
"""
from __future__ import annotations

import os
import sqlite3
import sys
import tempfile
import threading
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))


def main() -> int:
    tmp = tempfile.mkdtemp(prefix="race_wc_triad_15_")
    import db

    db.DATA = Path(tmp)
    db.DB_PATH = Path(tmp) / "w.sqlite3"
    db.ensure_db()

    from db import connect, now_iso
    from services import fill_svc, triad_ledger

    ts = now_iso()
    with connect() as c:
        c.execute(
            "INSERT INTO hive_registry(hive_no,yard,frames,status,note,actor,created_at,updated_at)"
            " VALUES(?,?,?,?,?,?,?,?)",
            ("HV-RACE", "班章场", 24.0, "正式", "race", "t", ts, ts),
        )
        for shift in ("SH-RACE-READY", "SH-RACE-BARE"):
            c.execute(
                "INSERT INTO harvest_shift(shift_no,hive_no,target_baum,status,note,actor,created_at,updated_at)"
                " VALUES(?,?,?,?,?,?,?,?)",
                (shift, "HV-RACE", 42.0, "已收工", "race", "t", ts, ts),
            )
        # 齐套班次三项齐备
        c.execute(
            "INSERT INTO comb_sample(sample_no,shift_no,cells_pct,status,note,actor,created_at,updated_at)"
            " VALUES(?,?,?,?,?,?,?,?)",
            ("CB-R", "SH-RACE-READY", 80.0, "已抽", "race", "t", ts, ts),
        )
        c.execute(
            "INSERT INTO moisture_refract(refract_no,shift_no,brix,status,note,actor,created_at,updated_at)"
            " VALUES(?,?,?,?,?,?,?,?)",
            ("MR-R", "SH-RACE-READY", 18.0, "已测", "race", "t", ts, ts),
        )
        c.execute(
            "INSERT INTO adulteration_screen(screen_no,shift_no,flag,status,note,actor,created_at,updated_at)"
            " VALUES(?,?,?,?,?,?,?,?)",
            ("AD-R", "SH-RACE-READY", "无异常", "已清", "race", "t", ts, ts),
        )
        c.commit()
    triad_ledger.sync_triad("SH-RACE-READY")
    triad_ledger.sync_triad("SH-RACE-BARE")

    failures: list[str] = []

    def race(shift: str, expect_winners: int) -> None:
        barrier = threading.Barrier(2)
        results: list[tuple] = []

        def fire(idx: int) -> None:
            barrier.wait()
            try:
                item = fill_svc.create_item(
                    {"fill_no": "FL-RACE-%s-%d" % (shift, idx), "shift_no": shift,
                     "liters": 10.0, "status": "待灌"},
                    "race-%d" % idx,
                )
                results.append(("ok", item["fill_no"]))
            except Exception as exc:  # noqa: BLE001
                results.append(("err", str(exc)))

        threads = [threading.Thread(target=fire, args=(i,)) for i in range(2)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()

        winners = [r for r in results if r[0] == "ok"]
        with connect() as c:
            rows = c.execute(
                "SELECT COUNT(*) c FROM fill_batch WHERE shift_no=?", (shift,)
            ).fetchone()["c"]
        print("[%s] 结果=%s 立批成功数=%d 正式行数=%d（期望成功=%d）"
              % (shift, results, len(winners), rows, expect_winners))
        if len(winners) != expect_winners or rows != expect_winners:
            failures.append(shift)

    race("SH-RACE-READY", expect_winners=1)  # 齐套：单轨一单
    race("SH-RACE-BARE", expect_winners=0)   # 未齐：双双被拒、零增

    if failures:
        print("FAIL 双落/误立班次：%s" % failures)
        return 1
    print("PASS 三联读单轨守住：齐套一单、未齐零增、正式零双落。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
