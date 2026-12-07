#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
校正片凭证跨表双写联查 · 账实核对 CLI（watchhair-02）

直接调用 backend/services/balances_svc.reconcile_ledger()，跨表联查：
  balance_fit（装校主记录） × correction_piece（三片校正片明细，含 fit_id/voucher_id 双挂钩）
  × balance_voucher / balance_voucher_piece（乙案独立凭证与凭证明细）
  × audit_log（落号/补片/升正留痕）

核对项包括：
  1. 五张账表是否齐全；
  2. 每条正式主记录是否恰有 P1/P2/P3 且组码一致；
  3. 校正片外键挂钩完整、组码不错位、凭证挂钩不断钩；
  4. 同一游丝点不得有两条正式主记录（并发门闩账实）；
  5. 已升正凭证 -> promoted_fit_id 有效且三片双写齐全；
  6. 未升正凭证的 missing_codes 与实有片位一致；
  7. 正式落号审计留痕数 == 齐套正式组数；
  8. 残组扫描（任何主行片位 != {1,2,3}，含种子历史残组 BAL_-03 的曝光）。

用法：
  python3 scripts/wh_piece_voucher_reconcile.py [--db /path/watchhair.sqlite3] [--json]
环境：
  WATCHHAIR_DATA=/data 时默认查 $WATCHHAIR_DATA/watchhair.sqlite3；
  否则依次尝试 /data/watchhair.sqlite3、backend/data/watchhair.sqlite3。
退出码：全部核对项 ok => 0；存在 mismatch => 1；数据库/导入错误 => 2。
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[1] / "backend"
sys.path.insert(0, str(BACKEND_DIR))


def default_db_path() -> str:
    env_data = os.environ.get("WATCHHAIR_DATA")
    candidates = []
    if env_data:
        candidates.append(Path(env_data) / "watchhair.sqlite3")
    candidates += [
        Path("/data/watchhair.sqlite3"),
        BACKEND_DIR / "data" / "watchhair.sqlite3",
        Path.cwd() / "data" / "watchhair.sqlite3",
    ]
    for p in candidates:
        if p.is_file():
            return str(p)
    # 都不存在时返回首选路径（reconcile 会报表缺失/打不开）
    return str(candidates[0])


def human_print(result: dict, db_path: str) -> None:
    counts = result.get("counts") or {}
    print("=" * 78)
    print("校正片凭证跨表双写联查 · 账实核对")
    print(f"  数据库 : {db_path}")
    print(f"  总账态 : {'OK（账实相符）' if result.get('ok') else 'MISMATCH（存在不符/残组曝光）'}")
    print("-" * 78)
    print("计数：")
    labels = [
        ("balance_fits", "装校主记录"),
        ("formal_fits", "正式主记录"),
        ("formal_complete_groups", "齐套正式组"),
        ("correction_pieces", "校正片明细总行"),
        ("vouchers", "落号凭证"),
        ("vouchers_promoted", "已升正凭证"),
        ("voucher_pieces", "凭证明细行"),
        ("residual_groups", "残组数（片位不足三片）"),
    ]
    for key, label in labels:
        print(f"    {label:<18s} {key:26s} = {counts.get(key, '—')}")
    if counts.get("audit_actions"):
        print("    审计动作分布      audit_actions              = "
              + json.dumps(counts["audit_actions"], ensure_ascii=False))
    print("-" * 78)
    print("逐项核对：")
    for c in result.get("checks", []):
        mark = "✓" if c.get("ok") else "✗"
        print(f"  [{mark}] {c.get('name')} :: {c.get('detail')}")
    if result.get("mismatches"):
        print("-" * 78)
        print(f"不符项 {len(result['mismatches'])} 条：")
        for m in result["mismatches"]:
            print(f"  ✗ {m}")
    residual = counts.get("residual") or []
    if residual:
        print("-" * 78)
        print("残组明细（缺片码即全链路同码 QP-<组>-P<n>）：")
        for r in residual:
            print(f"  ! group={r.get('group_code')} fit_id={r.get('fit_id')} "
                  f"status={r.get('status')} slots={r.get('slots')} "
                  f"gap_codes={r.get('gap_codes')}")
    print("=" * 78)


def main() -> int:
    ap = argparse.ArgumentParser(description="校正片凭证跨表双写联查账实核对")
    ap.add_argument("--db", default=None, help="watchhair.sqlite3 路径（默认按 WATCHHAIR_DATA/常见位置探测）")
    ap.add_argument("--json", action="store_true", help="输出原始 JSON")
    args = ap.parse_args()

    db_path = args.db or default_db_path()

    try:
        from services.balances_svc import reconcile_ledger
    except Exception as exc:  # noqa: BLE001 - CLI 需把导入失败转成明确退出码
        print(f"[FATAL] 无法导入 services.balances_svc：{exc}", file=sys.stderr)
        print(f"        期望 backend 目录存在：{BACKEND_DIR}", file=sys.stderr)
        return 2

    if not Path(db_path).is_file():
        print(f"[FATAL] 数据库文件不存在：{db_path}", file=sys.stderr)
        print("        可先用 WATCHHAIR_DATA=<数据目录> 启动服务，或用 --db 指定路径。", file=sys.stderr)
        return 2

    result = reconcile_ledger(db_path)

    if args.json:
        print(json.dumps({"db": db_path, **result}, ensure_ascii=False, indent=2))
    else:
        human_print(result, db_path)

    return 0 if result.get("ok") else 1


if __name__ == "__main__":
    sys.exit(main())
