# -*- coding: utf-8 -*-
"""联读门闩 · 钟表游丝校准台。

watchhair-02：平衡灯（balance_gate）不再用「balance_fit 有无记录」这种假绿判据，
而是联读三套账：balances 统一组读模型（正式主行 + 乙案凭证）、
isochrons 齐片集合（bal_no 键）、hairs 已平衡集合（hair_no 键）。
任何缺片码 QP-<组>-P<n> 存在 => 平衡灯红，缺片凭证绝不能刷成可测等时绿。
"""
from __future__ import annotations
from typing import Any
from db import connect


def balance_gate(ref: str = "") -> dict[str, Any]:
    """伯尔尼动平衡台平衡灯：齐套才绿；缺片/残组一律红并列出全链路同码。"""
    from services import balances_svc, isochrons_svc, hairs_svc

    groups = balances_svc.list_groups(500)
    iso_ready = isochrons_svc.complete_balance_groups()
    hair_balanced = hairs_svc.balanced_set()

    gap_items: list[dict[str, Any]] = []
    for g in groups:
        for code in g.get("gap_codes", []):
            item = {
                "code": code,
                "group_code": g.get("group_code"),
                "bal_no": g.get("bal_no"),
                "hair_no": g.get("hair_no"),
                "state": g.get("state"),
                "source": g.get("record_kind") or g.get("kind"),
                "voucher_id": g.get("voucher_id"),
            }
            if ref:
                # 只在真实字段里匹配引用键；切勿把 ref 自身拼进 haystack，
                # 否则 `ref in hay` 恒真，收窄过滤会退化成全量。
                hay = f"{code} {g.get('group_code','')} {g.get('bal_no','')} {g.get('hair_no','')}"
                if ref not in hay:
                    continue
            gap_items.append(item)

    gap_codes: list[str] = []
    for it in gap_items:
        if it["code"] not in gap_codes:
            gap_codes.append(it["code"])

    lamp = "green" if not gap_items else "red"
    return {
        "lamp": lamp,
        "ok": lamp == "green",
        "title": "伯尔尼平衡灯·三片齐套门闩",
        "summary_zh": (
            "三片校正片齐套，正式装校可放行等时" if lamp == "green"
            else f"发现 {len(gap_items)} 条缺片记录（{len(gap_codes)} 个缺片码），"
                 "缺片组不得进入等时待测、游丝不得记已平衡"
        ),
        "gap_items": gap_items,
        "gap_codes": gap_codes,
        "iso_complete_set": [g["bal_no"] for g in iso_ready],
        "hair_balanced_set": [h["hair_no"] for h in hair_balanced],
        "iso_set_key": "bal_no",
        "hair_set_key": "hair_no",
    }


def snapshot(ref: str = "") -> dict[str, Any]:
    with connect() as conn:
        packs = {
        "movements": conn.execute("SELECT * FROM movement_in ORDER BY id DESC LIMIT 8").fetchall(),
        "hairs": conn.execute("SELECT * FROM hairspring_pick ORDER BY id DESC LIMIT 8").fetchall(),
        "balances": conn.execute("SELECT * FROM balance_fit ORDER BY id DESC LIMIT 8").fetchall(),
        "isochrons": conn.execute("SELECT * FROM isochron_test ORDER BY id DESC LIMIT 8").fetchall(),
        "positions": conn.execute("SELECT * FROM position_test ORDER BY id DESC LIMIT 8").fetchall(),
        "temps": conn.execute("SELECT * FROM temp_comp ORDER BY id DESC LIMIT 8").fetchall(),
        "rates": conn.execute("SELECT * FROM rate_run ORDER BY id DESC LIMIT 8").fetchall(),
        "certs": conn.execute("SELECT * FROM final_cert ORDER BY id DESC LIMIT 8").fetchall(),
        }
    out = {k: [dict(r) for r in rows] for k, rows in packs.items()}
    checks = []
    for k, rows in out.items():
        ok = bool(rows)
        checks.append({
            "title": k,
            "ok": ok,
            "detail": ("已有记录" if ok else "尚无记录") + (f" · 引用={ref}" if ref else ""),
        })
    gate = balance_gate(ref)
    checks.append({
        "title": "balances_齐片门闩",
        "ok": gate["ok"],
        "detail": gate["summary_zh"] + (f" · 缺片码={','.join(gate['gap_codes'])}" if gate["gap_codes"] else ""),
    })
    from services.rules import rules_bundle
    return {
        "ref": ref,
        "pages": out,
        "rules": rules_bundle(),
        "balance_gate": gate,
        "readiness": {
            "summary_zh": "联读齐套概览：伯尔尼三片校正片齐套门闩（缺片即红，不得假绿）",
            "checks": checks,
        },
    }


def triage() -> dict[str, Any]:
    items = []
    snap = snapshot()
    for c in snap["readiness"]["checks"]:
        if not c["ok"] and c["title"] != "balances_齐片门闩":
            items.append({"kind": "缺册", "ref": c["title"], "text": c["detail"]})
    # watchhair-02：缺片码进入阻断队列，五页共用的 triage 面板同码露出
    for it in snap["balance_gate"]["gap_items"]:
        items.append({
            "kind": "缺片码",
            "ref": it["code"],
            "text": f"装校组 {it['group_code']}（游丝点 {it['hair_no']}）状态={it['state']}，"
                    f"缺第三片/明细不齐，停在可补片，不得刷正式装校徽、不得进等时待测",
        })
    from services.rules import all_rule_entries
    for e in all_rule_entries():
        if e.get("status") in {"草稿", "试焙", "试煮", "试凝", "试拆", "试配", "失败"}:
            items.append({"kind": "规则提示", "ref": e["slug"], "text": e["hint"]})
    return {"count": len(items), "items": items}


def board() -> dict[str, Any]:
    t = triage()
    from services.rules import rules_bundle
    return {"title": '钟表游丝校准台', "triage": t, "chain": '机芯入台 → 游丝选配 → 摆轮装校 → 等时性测 → 位差测 → 温度补偿 → 走时走字 → 出厂检定签', "rules": rules_bundle()}
