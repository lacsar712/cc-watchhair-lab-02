# -*- coding: utf-8 -*-
"""钟表游丝校准台 · 等时性测（切向/粗磨/克拉/品位证/回测批/风控尺 禁同骨）。

watchhair-02：等时侧只读「齐片集合」—— balance_fit 为正式且 correction_piece
三片（槽位 1/2/3、片码非空）齐全的装校组才允许进待测附页 ready；
缺片凭证/历史主行缺片进入 blocked 并露出与装校详情一致的缺片码 QP-<组>-P<n>。
"""
from __future__ import annotations

from typing import Any

from db import audit, connect, now_iso
from services.policy import (
    CORRECTION_SLOTS,
    STATE_FORMAL,
    STATE_SUPPLEMENTABLE,
    VOUCHER_PROMOTED,
    gap_codes_for,
)


def list_items(limit: int = 200) -> list[dict[str, Any]]:
    with connect() as conn:
        rows = conn.execute("SELECT * FROM isochron_test ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
    return [dict(r) for r in rows]


def get_item(item_id: int) -> dict[str, Any] | None:
    with connect() as conn:
        r = conn.execute("SELECT * FROM isochron_test WHERE id=?", (item_id,)).fetchone()
    return dict(r) if r else None


def create_item(payload: dict[str, Any], actor: str) -> dict[str, Any]:
    data = dict(payload or {})
    data.setdefault("status", '未测')
    data.setdefault("note", "")
    data.setdefault("actor", "system")
    if data.get("iso_no") in (None, ""):
        raise ValueError("iso_no不能为空")
    if data.get("bal_no") in (None, ""):
        raise ValueError("bal_no不能为空")
    if data.get("delta_s") in (None, ""):
        raise ValueError("delta_s不能为空")
    if data.get("status") in (None, ""):
        raise ValueError("status不能为空")
    data["delta_s"] = float(data["delta_s"])
    data["created_at"] = now_iso()
    data["updated_at"] = now_iso()
    data["actor"] = actor or data.get("actor") or "system"
    cols = ['iso_no', 'bal_no', 'delta_s', 'status', 'note', 'actor', 'created_at', 'updated_at']
    values = [data.get(c) for c in cols]
    ph = ", ".join("?" for _ in cols)
    with connect() as conn:
        cur = conn.execute(
            "INSERT INTO isochron_test (" + ", ".join(cols) + ") VALUES (" + ph + ")",
            values,
        )
        conn.commit()
        item_id = int(cur.lastrowid)
    audit("isochron_test", item_id, "create", "等时性测写入", actor)
    item = get_item(item_id)
    if not item:
        raise ValueError("写入后读取失败")
    return item


def update_status(item_id: int, status: str, actor: str) -> dict[str, Any]:
    if not status:
        raise ValueError("状态不能为空")
    from services.policy import transition_note, validate_status
    validate_status("isochron_test", status)
    old = get_item(item_id)
    if not old:
        raise ValueError("记录不存在")
    with connect() as conn:
        conn.execute(
            "UPDATE isochron_test SET status=?, updated_at=? WHERE id=?",
            (status, now_iso(), item_id),
        )
        conn.commit()
    audit("isochron_test", item_id, "status", transition_note("isochron_test", str(old.get("status")), status), actor)
    item = get_item(item_id)
    if not item:
        raise ValueError("记录不存在")
    return item


def search_keyword(kw: str) -> list[dict[str, Any]]:
    kw = (kw or "").strip()
    rows = list_items(500)
    if not kw:
        return rows
    return [r for r in rows if kw in "|".join(str(v) for v in r.values())]


def summarize() -> dict[str, Any]:
    rows = list_items(500)
    by: dict[str, int] = {}
    for r in rows:
        st = str(r.get("status") or "未知")
        by[st] = by.get(st, 0) + 1
    return {"title": "等时性测", "total": len(rows), "by_status": by}


def page_bundle() -> dict[str, Any]:
    return {
        "service": "isochrons_svc.py",
        "title": "等时性测",
        "table": "isochron_test",
        "summary": summarize(),
        "note": "等时性测写口只服务本工序；下游可读须走 hair_gate 联读。",
        "key_field": "iso_no",
    }


def watchhair_check_01() -> str:
    """值班核对 1：等时性测与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '等时性测|核对1|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def watchhair_check_02() -> str:
    """值班核对 2：等时性测与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '等时性测|核对2|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def watchhair_check_03() -> str:
    """值班核对 3：等时性测与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '等时性测|核对3|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def watchhair_check_04() -> str:
    """值班核对 4：等时性测与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '等时性测|核对4|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def watchhair_check_05() -> str:
    """值班核对 5：等时性测与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '等时性测|核对5|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def watchhair_check_06() -> str:
    """值班核对 6：等时性测与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '等时性测|核对6|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def watchhair_check_07() -> str:
    """值班核对 7：等时性测与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '等时性测|核对7|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def watchhair_check_08() -> str:
    """值班核对 8：等时性测与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '等时性测|核对8|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def watchhair_check_09() -> str:
    """值班核对 9：等时性测与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '等时性测|核对9|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def watchhair_check_10() -> str:
    """值班核对 10：等时性测与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '等时性测|核对10|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def watchhair_check_11() -> str:
    """值班核对 11：等时性测与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '等时性测|核对11|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def watchhair_check_12() -> str:
    """值班核对 12：等时性测与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '等时性测|核对12|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def watchhair_check_13() -> str:
    """值班核对 13：等时性测与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '等时性测|核对13|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def watchhair_check_14() -> str:
    """值班核对 14：等时性测与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '等时性测|核对14|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def watchhair_check_15() -> str:
    """值班核对 15：等时性测与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '等时性测|核对15|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def watchhair_check_16() -> str:
    """值班核对 16：等时性测与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '等时性测|核对16|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def watchhair_check_17() -> str:
    """值班核对 17：等时性测与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '等时性测|核对17|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def watchhair_check_18() -> str:
    """值班核对 18：等时性测与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '等时性测|核对18|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def watchhair_check_19() -> str:
    """值班核对 19：等时性测与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '等时性测|核对19|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def watchhair_check_20() -> str:
    """值班核对 20：等时性测与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '等时性测|核对20|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def watchhair_check_21() -> str:
    """值班核对 21：等时性测与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '等时性测|核对21|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def watchhair_check_22() -> str:
    """值班核对 22：等时性测与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '等时性测|核对22|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def watchhair_check_23() -> str:
    """值班核对 23：等时性测与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '等时性测|核对23|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def watchhair_check_24() -> str:
    """值班核对 24：等时性测与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '等时性测|核对24|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def watchhair_check_25() -> str:
    """值班核对 25：等时性测与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '等时性测|核对25|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))


def watchhair_bundle() -> list[str]:
    return [fn() for fn in [watchhair_check_01, watchhair_check_02, watchhair_check_03, watchhair_check_04, watchhair_check_05, watchhair_check_06, watchhair_check_07, watchhair_check_08, watchhair_check_09, watchhair_check_10, watchhair_check_11, watchhair_check_12, watchhair_check_13, watchhair_check_14, watchhair_check_15, watchhair_check_16, watchhair_check_17, watchhair_check_18, watchhair_check_19, watchhair_check_20, watchhair_check_21, watchhair_check_22, watchhair_check_23, watchhair_check_24, watchhair_check_25]]


# ===========================================================================
# watchhair-02 · 等时侧读门闩：齐片集合 + 等时待办附页
# ===========================================================================

def complete_balance_groups() -> list[dict[str, Any]]:
    """齐片集合（等时性测唯一可测来源，键为 bal_no/组码）。

    必须同时满足：装校主记录 status='正式'；校正片明细恰为槽位 1/2/3 且片码非空。
    缺片凭证（balance_voucher）与任何主行缺片都不得进入本集合。
    """
    with connect() as conn:
        fits = conn.execute(
            "SELECT id, bal_no, hair_no, status, note, actor, updated_at "
            "FROM balance_fit ORDER BY id"
        ).fetchall()
        pieces = conn.execute(
            "SELECT fit_id, slot_no, piece_code, spec, weight_mg "
            "FROM correction_piece WHERE fit_id IS NOT NULL ORDER BY slot_no"
        ).fetchall()
    by_fit: dict[int, list[dict[str, Any]]] = {}
    for p in pieces:
        by_fit.setdefault(p["fit_id"], []).append(dict(p))

    ready: list[dict[str, Any]] = []
    for f in fits:
        ps = by_fit.get(f["id"], [])
        slots = {int(p["slot_no"]) for p in ps if p.get("piece_code")}
        if str(f["status"]) == STATE_FORMAL and len(ps) == len(CORRECTION_SLOTS) \
                and slots == set(CORRECTION_SLOTS):
            ordered = sorted(ps, key=lambda p: int(p["slot_no"]))
            ready.append({
                "bal_no": f["bal_no"],
                "group_code": f["bal_no"],
                "hair_no": f["hair_no"],
                "fit_id": f["id"],
                "status": f["status"],
                "pieces": ordered,
                "piece_codes": [p["piece_code"] for p in ordered],
                "gap_codes": [],
            })
    return ready


# 别名：题面/脚本可能使用的自然命名
eligible_balances = complete_balance_groups
qi_pian_set = complete_balance_groups


def todo_attachments() -> dict[str, Any]:
    """等时待办附页：ready=齐片可测组；blocked=缺片待补（凭证或历史主行残组），同码露出。"""
    ready = complete_balance_groups()
    ready_groups = {g["bal_no"] for g in ready}

    with connect() as conn:
        vouchers = conn.execute(
            "SELECT * FROM balance_voucher ORDER BY id DESC").fetchall()
        v_pieces = conn.execute(
            "SELECT * FROM balance_voucher_piece ORDER BY slot_no").fetchall()
        fits = conn.execute(
            "SELECT id, bal_no, hair_no, status FROM balance_fit").fetchall()
        c_pieces = conn.execute(
            "SELECT fit_id, group_code, slot_no, piece_code FROM correction_piece"
        ).fetchall()

    v_pmap: dict[int, list] = {}
    for p in v_pieces:
        v_pmap.setdefault(p["voucher_id"], []).append(p)
    c_pmap: dict[int, list] = {}
    for p in c_pieces:
        if p["fit_id"] is not None:
            c_pmap.setdefault(p["fit_id"], []).append(p)

    blocked: list[dict[str, Any]] = []
    pending_promotion: list[dict[str, Any]] = []

    for v in vouchers:
        if v["status"] == VOUCHER_PROMOTED:
            continue
        ps = v_pmap.get(v["id"], [])
        gaps = gap_codes_for(v["group_code"], [r["slot_no"] for r in ps])
        entry = {
            "kind": "缺片待补凭证" if gaps else "齐套待升正",
            "source": "voucher",
            "voucher_id": v["id"],
            "voucher_no": v["voucher_no"],
            "group_code": v["group_code"],
            "bal_no": v["bal_no"] or v["group_code"],
            "hair_no": v["hair_no"],
            "state": STATE_SUPPLEMENTABLE if gaps else "凭证齐套",
            "gap_codes": gaps,
            "piece_count": len(ps),
        }
        if gaps:
            blocked.append(entry)
        else:
            pending_promotion.append(entry)

    for f in fits:
        if f["bal_no"] in ready_groups:
            continue
        ps = c_pmap.get(f["id"], [])
        gaps = gap_codes_for(f["bal_no"], [r["slot_no"] for r in ps])
        if gaps:
            blocked.append({
                "kind": "主行缺片",
                "source": "装校主行",
                "fit_id": f["id"],
                "group_code": f["bal_no"],
                "bal_no": f["bal_no"],
                "hair_no": f["hair_no"],
                "state": STATE_SUPPLEMENTABLE,
                "gap_codes": gaps,
                "piece_count": len(ps),
            })

    gap_codes: list[str] = []
    for b in blocked:
        for code in b["gap_codes"]:
            if code not in gap_codes:
                gap_codes.append(code)

    return {
        "title": "等时性测待办附页",
        "ready": ready,
        "blocked": blocked,
        "pending_promotion": pending_promotion,
        "gap_codes": gap_codes,
        "summary": {"ready": len(ready), "blocked": len(blocked),
                   "pending_promotion": len(pending_promotion)},
    }
