# 养蜂巢脾蜜检台 · cc-waxcomb-lab

蜂场摇蜜灌装抽检合规台（养蜂巢脾蜜检垂类）。

- 端口：**13600**
- 栈：Pyramid + Waitress；多 HTML 真翻页 + 底栏琥珀蜂蜡风
- 主链：蜂群册 → 采蜜班次 → 巢脾抽检 → 摇蜜落桶 → 水分折射 → 掺假筛查 → 灌装批 → 标签封存
- 登录：`dispatcher` / `waxcomb`（最高权限，登录页已预填）；`observer` / `waxcomb`（只读）

```powershell
cd claude-workspace/scripts
python _smoke_lab_access.py --dir ..\cc-waxcomb-lab --keep-up
```

## SH-班章-06 三联读立灌闸

巢脾抽检 / 水分折射 / 掺假筛查三项**聚合齐备**才准立灌装批，任一缺即拒（非单维掺假）。

- 对外只认一个齐备集合 `triad_ready_ledger`：各工序写口落账后 `sync_triad` 键捺进/拒回刷，
  灌装写口 `fill_svc` 只读该集合，未齐一律拒、拒因留灌装条，不另立影子账、无双轨。
- `fill_batch` 对 `fill_no`、`shift_no` 建唯一索引，配合 `BEGIN IMMEDIATE` 立即事务，
  同窗并发立灌只准一单成功（撞锁退避重试，改撞唯一约束即判重复），正式灌装零双落。
- 联读闸 `hive_gate` 的 triage 对三项未齐（含只缺巢脾/只缺水分）刷「三联读未齐」阻断，
  不再只扫掺假一维；`snapshot` 附 `triad` 判定，账实一致。

测试（先红后绿）：

```bash
.venv/bin/python -m pytest tests/test_wc_f15_q_a.py tests/test_wc_f15_q_b.py tests/test_wc_f15_q_c.py
```

并发勾连脚本（独立临时库，已登记）：

```bash
.venv/bin/python scripts/race_wc_triad_15.py
```

