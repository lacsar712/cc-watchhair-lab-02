# -*- coding: utf-8 -*-
"""钟表游丝校准台 · 摆轮装校（切向/粗磨/克拉/品位证/回测批/风控尺 禁同骨）。

watchhair-02 伯尔尼动平衡台账册：
  - 甲案 register_fit：装校主记录 balance_fit 与三片校正片 correction_piece
    在同一 BEGIN IMMEDIATE 事务内捆死写入；缺任一片 => PieceIncomplete 整笔回滚，两表零改；
    同一 hair_no（游丝点）以部分唯一索引 + 事务内 claim 双门闩，争用至多一路落成。
  - 乙案 submit_intent / supplement_voucher_piece / promote_voucher：
    落号意图先沉 audit_log 并物化独立凭证 balance_voucher(_piece)，正式侧先不落库；
    三片齐后原子升正（主记录+明细同事务），下游读集合由此切换。
  - list_groups / get_group_detail 为装校列表与详情的统一读模型，全链路同码缺片码 QP-<组>-P<n>。
"""
from __future__ import annotations

import json
import secrets
import sqlite3
from typing import Any

from db import audit, connect, now_iso
from services.policy import (
    STATE_FORMAL,
    STATE_SUPPLEMENTABLE,
    VOUCHER_PENDING,
    VOUCHER_PROMOTED,
    VOUCHER_READY,
    gap_codes_for,
    normalize_pieces,
    piece_gap,
)


class PieceIncomplete(ValueError):
    """三片校正片未齐：携带全链路统一缺片码；调用方必须整笔拒写/回滚。"""

    def __init__(self, message: str, gap_codes: list[str], group_code: str | None = None,
                 present_slots: list[int] | None = None):
        super().__init__(message)
        self.gap_codes = list(gap_codes)
        self.group_code = group_code
        self.present_slots = list(present_slots or [])


class RegistrationConflict(ValueError):
    """同一游丝点已有一路正式落号（争用败路）；HTTP 映射 409。"""

    def __init__(self, message: str, conflict: str = "hairspring_claimed", hair_no: str | None = None):
        super().__init__(message)
        self.conflict = conflict
        self.hair_no = hair_no


def list_items(limit: int = 200) -> list[dict[str, Any]]:
    with connect() as conn:
        rows = conn.execute("SELECT * FROM balance_fit ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
    return [dict(r) for r in rows]


def get_item(item_id: int) -> dict[str, Any] | None:
    with connect() as conn:
        r = conn.execute("SELECT * FROM balance_fit WHERE id=?", (item_id,)).fetchone()
    return dict(r) if r else None


def create_item(payload: dict[str, Any], actor: str) -> dict[str, Any]:
    data = dict(payload or {})
    # watchhair-02：凡携带校正片的落号写入，一律走「主记录+三片明细同事务」捆死写口
    if data.get("pieces") is not None or data.get("correction_pieces") is not None:
        return register_fit(data, actor)
    data.setdefault("status", '待校')
    data.setdefault("note", "")
    data.setdefault("actor", "system")
    if data.get("bal_no") in (None, ""):
        raise ValueError("bal_no不能为空")
    if data.get("hair_no") in (None, ""):
        raise ValueError("hair_no不能为空")
    if data.get("amp_deg") in (None, ""):
        raise ValueError("amp_deg不能为空")
    if data.get("status") in (None, ""):
        raise ValueError("status不能为空")
    data["amp_deg"] = float(data["amp_deg"])
    data["created_at"] = now_iso()
    data["updated_at"] = now_iso()
    data["actor"] = actor or data.get("actor") or "system"
    cols = ['bal_no', 'hair_no', 'amp_deg', 'status', 'note', 'actor', 'created_at', 'updated_at']
    values = [data.get(c) for c in cols]
    ph = ", ".join("?" for _ in cols)
    with connect() as conn:
        cur = conn.execute(
            "INSERT INTO balance_fit (" + ", ".join(cols) + ") VALUES (" + ph + ")",
            values,
        )
        conn.commit()
        item_id = int(cur.lastrowid)
    audit("balance_fit", item_id, "create", "摆轮装校写入", actor)
    item = get_item(item_id)
    if not item:
        raise ValueError("写入后读取失败")
    return item


def update_status(item_id: int, status: str, actor: str) -> dict[str, Any]:
    if not status:
        raise ValueError("状态不能为空")
    from services.policy import transition_note, validate_status
    validate_status("balance_fit", status)
    old = get_item(item_id)
    if not old:
        raise ValueError("记录不存在")
    with connect() as conn:
        conn.execute(
            "UPDATE balance_fit SET status=?, updated_at=? WHERE id=?",
            (status, now_iso(), item_id),
        )
        conn.commit()
    audit("balance_fit", item_id, "status", transition_note("balance_fit", str(old.get("status")), status), actor)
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
    return {"title": "摆轮装校", "total": len(rows), "by_status": by}


def page_bundle() -> dict[str, Any]:
    return {
        "service": "balances_svc.py",
        "title": "摆轮装校",
        "table": "balance_fit",
        "summary": summarize(),
        "note": "摆轮装校写口只服务本工序；下游可读须走 hair_gate 联读。",
        "key_field": "bal_no",
    }


def watchhair_check_01() -> str:
    """值班核对 1：摆轮装校与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '摆轮装校|核对1|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def watchhair_check_02() -> str:
    """值班核对 2：摆轮装校与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '摆轮装校|核对2|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def watchhair_check_03() -> str:
    """值班核对 3：摆轮装校与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '摆轮装校|核对3|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def watchhair_check_04() -> str:
    """值班核对 4：摆轮装校与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '摆轮装校|核对4|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def watchhair_check_05() -> str:
    """值班核对 5：摆轮装校与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '摆轮装校|核对5|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def watchhair_check_06() -> str:
    """值班核对 6：摆轮装校与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '摆轮装校|核对6|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def watchhair_check_07() -> str:
    """值班核对 7：摆轮装校与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '摆轮装校|核对7|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def watchhair_check_08() -> str:
    """值班核对 8：摆轮装校与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '摆轮装校|核对8|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def watchhair_check_09() -> str:
    """值班核对 9：摆轮装校与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '摆轮装校|核对9|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def watchhair_check_10() -> str:
    """值班核对 10：摆轮装校与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '摆轮装校|核对10|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def watchhair_check_11() -> str:
    """值班核对 11：摆轮装校与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '摆轮装校|核对11|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def watchhair_check_12() -> str:
    """值班核对 12：摆轮装校与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '摆轮装校|核对12|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def watchhair_check_13() -> str:
    """值班核对 13：摆轮装校与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '摆轮装校|核对13|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def watchhair_check_14() -> str:
    """值班核对 14：摆轮装校与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '摆轮装校|核对14|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def watchhair_check_15() -> str:
    """值班核对 15：摆轮装校与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '摆轮装校|核对15|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def watchhair_check_16() -> str:
    """值班核对 16：摆轮装校与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '摆轮装校|核对16|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def watchhair_check_17() -> str:
    """值班核对 17：摆轮装校与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '摆轮装校|核对17|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def watchhair_check_18() -> str:
    """值班核对 18：摆轮装校与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '摆轮装校|核对18|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def watchhair_check_19() -> str:
    """值班核对 19：摆轮装校与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '摆轮装校|核对19|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def watchhair_check_20() -> str:
    """值班核对 20：摆轮装校与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '摆轮装校|核对20|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def watchhair_check_21() -> str:
    """值班核对 21：摆轮装校与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '摆轮装校|核对21|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def watchhair_check_22() -> str:
    """值班核对 22：摆轮装校与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '摆轮装校|核对22|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def watchhair_check_23() -> str:
    """值班核对 23：摆轮装校与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '摆轮装校|核对23|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def watchhair_check_24() -> str:
    """值班核对 24：摆轮装校与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '摆轮装校|核对24|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def watchhair_check_25() -> str:
    """值班核对 25：摆轮装校与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '摆轮装校|核对25|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))


def watchhair_bundle() -> list[str]:
    return [fn() for fn in [watchhair_check_01, watchhair_check_02, watchhair_check_03, watchhair_check_04, watchhair_check_05, watchhair_check_06, watchhair_check_07, watchhair_check_08, watchhair_check_09, watchhair_check_10, watchhair_check_11, watchhair_check_12, watchhair_check_13, watchhair_check_14, watchhair_check_15, watchhair_check_16, watchhair_check_17, watchhair_check_18, watchhair_check_19, watchhair_check_20, watchhair_check_21, watchhair_check_22, watchhair_check_23, watchhair_check_24, watchhair_check_25]]


# ===========================================================================
# watchhair-02 · 伯尔尼动平衡台 · 三片校正片齐套账册
# ===========================================================================

def _group_key(data: dict[str, Any]) -> tuple[str, str, float, str]:
    group = str(data.get("bal_no") or data.get("group_code") or data.get("bal_group") or "").strip()
    hair = str(data.get("hair_no") or data.get("hair_point") or "").strip()
    if not group:
        raise ValueError("bal_no/装校组码不能为空")
    if not hair:
        raise ValueError("hair_no/游丝点不能为空")
    raw_amp = data.get("amp_deg")
    try:
        amp = float(raw_amp) if raw_amp not in (None, "") else 0.0
    except (TypeError, ValueError):
        raise ValueError("amp_deg 必须是数字")
    return group, hair, amp, str(data.get("note") or "")


def _pieces_from(data: dict[str, Any]) -> list[dict[str, Any]]:
    return normalize_pieces(data.get("pieces") if data.get("pieces") is not None
                            else data.get("correction_pieces"))


def _insert_audit(conn: sqlite3.Connection, table_name: str, row_id: int,
                  action: str, detail: str, actor: str) -> None:
    conn.execute(
        "INSERT INTO audit_log(table_name, row_id, action, detail, actor, created_at) "
        "VALUES (?,?,?,?,?,?)",
        (table_name, row_id, action, detail, actor or "system", now_iso()),
    )


def _conflict_from_integrity(exc: sqlite3.IntegrityError, hair: str) -> RegistrationConflict:
    msg = str(exc)
    return RegistrationConflict(f"游丝点 {hair} 争用落号冲突（唯一门闩）: {msg}", hair_no=hair)


def _fit_group(fit: sqlite3.Row | dict, piece_rows: list[sqlite3.Row | dict]) -> dict[str, Any]:
    f = dict(fit)
    pieces = [dict(r) for r in piece_rows]
    present = [int(p["slot_no"]) for p in pieces if p.get("piece_code")]
    missing, gaps = piece_gap(f["bal_no"], [{"slot_no": s} for s in present])
    complete = str(f.get("status")) == STATE_FORMAL and not gaps and len(pieces) == 3
    state = "正式齐片" if complete else STATE_SUPPLEMENTABLE
    return {
        "id": f["id"],
        "group_code": f["bal_no"],
        "bal_no": f["bal_no"],
        "hair_no": f["hair_no"],
        "kind": "formal",
        "record_kind": "formal",
        "status": f.get("status"),
        "amp_deg": f.get("amp_deg"),
        "note": f.get("note") or "",
        "actor": f.get("actor") or "",
        "created_at": f.get("created_at"),
        "updated_at": f.get("updated_at"),
        "piece_count": len(pieces),
        "slots": sorted(present),
        "pieces": pieces,
        "missing_slots": missing,
        "gap_codes": gaps,
        "missing_codes": gaps,
        "formal": complete,
        "badge": "正式装校" if complete else STATE_SUPPLEMENTABLE,
        "state": state,
    }


def _voucher_group(v: sqlite3.Row | dict, piece_rows: list[sqlite3.Row | dict]) -> dict[str, Any]:
    v = dict(v)
    pieces = [dict(r) for r in piece_rows]
    try:
        stored_gaps = json.loads(v.get("missing_codes") or "[]")
    except (ValueError, TypeError):
        stored_gaps = []
    present = [int(p["slot_no"]) for p in pieces]
    _missing, recomputed = gap_codes_for(v["group_code"], present), gap_codes_for(v["group_code"], present)
    gaps = list(stored_gaps) if stored_gaps else recomputed
    # 以实际明细为准纠偏（补片后即使状态未刷新也不漏报/不误报）
    gaps = recomputed or gaps
    has_gap = bool(recomputed)
    if v.get("status") == VOUCHER_PROMOTED:
        state = VOUCHER_PROMOTED
        badge = "正式装校"
        formal = True
    elif has_gap:
        state = STATE_SUPPLEMENTABLE
        badge = STATE_SUPPLEMENTABLE
        formal = False
    else:
        state = VOUCHER_READY
        badge = "齐片待升正"
        formal = False
    return {
        "id": v["id"],
        "voucher_id": v["id"],
        "voucher_no": v.get("voucher_no"),
        "group_code": v["group_code"],
        "bal_no": v.get("bal_no") or v["group_code"],
        "hair_no": v["hair_no"],
        "kind": "voucher",
        "record_kind": "voucher",
        "status": v.get("status"),
        "amp_deg": v.get("amp_deg"),
        "note": v.get("note") or "",
        "actor": v.get("actor") or "",
        "created_at": v.get("created_at"),
        "updated_at": v.get("updated_at"),
        "piece_count": len(pieces),
        "slots": sorted(present),
        "pieces": pieces,
        "missing_slots": [int(c.split("-P")[-1]) for c in gaps if "-P" in c],
        "gap_codes": gaps,
        "missing_codes": gaps,
        "formal": formal,
        "badge": badge,
        "state": state,
        "promoted_fit_id": v.get("promoted_fit_id"),
    }


# ---------------------------------------------------------------------------
# 甲案：严格原子落号写口（主记录 + 三片明细同一事务；缺片整笔回滚）
# ---------------------------------------------------------------------------

def register_fit(payload: dict[str, Any], actor: str = "system") -> dict[str, Any]:
    data = dict(payload or {})
    group, hair, amp, note = _group_key(data)
    pieces = _pieces_from(data)
    _missing, gaps = piece_gap(group, pieces)
    if gaps:
        raise PieceIncomplete(
            f"校正片不齐：装校组 {group} 缺片，缺片码 {','.join(gaps)}；"
            f"甲案整笔回滚，装校主记录与校正片明细皆不写入",
            gaps, group, [p["slot_no"] for p in pieces],
        )
    actor = actor or data.get("actor") or "system"
    ts = now_iso()
    conn = connect()
    try:
        conn.execute("BEGIN IMMEDIATE")
        claimed = conn.execute(
            "SELECT id, bal_no FROM balance_fit WHERE hair_no=? AND status='正式' LIMIT 1",
            (hair,),
        ).fetchone()
        if claimed:
            raise RegistrationConflict(
                f"游丝点 {hair} 已由装校组 {claimed['bal_no']} 正式落号，同一游丝最多一路落成",
                hair_no=hair,
            )
        cur = conn.execute(
            "INSERT INTO balance_fit(bal_no, hair_no, amp_deg, status, note, actor, "
            "created_at, updated_at) VALUES (?,?,?,?,?,?,?,?)",
            (group, hair, amp, STATE_FORMAL, note, actor, ts, ts),
        )
        fit_id = int(cur.lastrowid)
        for p in pieces:
            conn.execute(
                "INSERT INTO correction_piece(group_code, fit_id, voucher_id, slot_no, "
                "piece_code, spec, weight_mg, status, actor, created_at, updated_at) "
                "VALUES (?,?,NULL,?,?,?,?,?,?,?,?)",
                (group, fit_id, p["slot_no"], p["piece_code"], p.get("spec", ""),
                 p.get("weight_mg"), p.get("status", "在片"), actor, ts, ts),
            )
        _insert_audit(
            conn, "balance_fit", fit_id, "register_fit",
            f"伯尔尼落号·组{group}·游丝{hair}·三片齐·片码="
            + ",".join(p["piece_code"] for p in pieces),
            actor,
        )
        conn.commit()
    except sqlite3.IntegrityError as exc:
        conn.rollback()
        raise _conflict_from_integrity(exc, hair) from exc
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()
    return get_group_detail(group_code=group)


# ---------------------------------------------------------------------------
# 统一读模型：装校列表 / 详情（正式主记录 + 乙案凭证合并露出缺片码）
# ---------------------------------------------------------------------------

def list_groups(limit: int = 200) -> list[dict[str, Any]]:
    with connect() as conn:
        fits = conn.execute(
            "SELECT * FROM balance_fit ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
        fit_pieces = conn.execute(
            "SELECT * FROM correction_piece WHERE fit_id IS NOT NULL ORDER BY slot_no"
        ).fetchall()
        vouchers = conn.execute(
            "SELECT * FROM balance_voucher WHERE status<>? ORDER BY id DESC LIMIT ?",
            (VOUCHER_PROMOTED, limit),
        ).fetchall()
        v_pieces = conn.execute(
            "SELECT * FROM balance_voucher_piece ORDER BY slot_no").fetchall()
    fit_pmap: dict[int, list] = {}
    for p in fit_pieces:
        fit_pmap.setdefault(p["fit_id"], []).append(p)
    v_pmap: dict[int, list] = {}
    for p in v_pieces:
        v_pmap.setdefault(p["voucher_id"], []).append(p)

    groups = [_fit_group(f, fit_pmap.get(f["id"], [])) for f in fits]
    groups += [_voucher_group(v, v_pmap.get(v["id"], [])) for v in vouchers]
    groups.sort(key=lambda g: str(g.get("updated_at") or g.get("created_at") or ""), reverse=True)
    return groups


def formal_installed_count() -> int:
    """权威「正式装校计数」：status=正式 且 三片明细齐套的组才计数。"""
    return sum(1 for g in list_groups(500) if g.get("formal"))


def get_fit_detail(item_id: int) -> dict[str, Any]:
    with connect() as conn:
        fit = conn.execute("SELECT * FROM balance_fit WHERE id=?", (item_id,)).fetchone()
        if not fit:
            raise ValueError("装校主记录不存在")
        pieces = conn.execute(
            "SELECT * FROM correction_piece WHERE fit_id=? ORDER BY slot_no", (item_id,)
        ).fetchall()
    return _fit_group(fit, pieces)


def get_voucher_detail(voucher_id: int) -> dict[str, Any]:
    with connect() as conn:
        v = conn.execute("SELECT * FROM balance_voucher WHERE id=?", (voucher_id,)).fetchone()
        if not v:
            raise ValueError("落号凭证不存在")
        pieces = conn.execute(
            "SELECT * FROM balance_voucher_piece WHERE voucher_id=? ORDER BY slot_no",
            (voucher_id,),
        ).fetchall()
    return _voucher_group(v, pieces)


def get_group_detail(group_code: str | None = None, fit_id: int | None = None,
                     voucher_id: int | None = None) -> dict[str, Any]:
    if fit_id is not None:
        return get_fit_detail(int(fit_id))
    if voucher_id is not None:
        return get_voucher_detail(int(voucher_id))
    if group_code:
        with connect() as conn:
            fit = conn.execute(
                "SELECT * FROM balance_fit WHERE bal_no=? ORDER BY id DESC LIMIT 1",
                (group_code,),
            ).fetchone()
            if fit:
                pieces = conn.execute(
                    "SELECT * FROM correction_piece WHERE fit_id=? ORDER BY slot_no",
                    (fit["id"],),
                ).fetchall()
                return _fit_group(fit, pieces)
            v = conn.execute(
                "SELECT * FROM balance_voucher WHERE group_code=? ORDER BY id DESC LIMIT 1",
                (group_code,),
            ).fetchone()
            if v:
                pieces = conn.execute(
                    "SELECT * FROM balance_voucher_piece WHERE voucher_id=? ORDER BY slot_no",
                    (v["id"],),
                ).fetchall()
                return _voucher_group(v, pieces)
    raise ValueError("装校组/凭证不存在")


# ---------------------------------------------------------------------------
# 乙案：落号意图 -> 审计账册 + 独立凭证物化 -> 补片 -> 原子升正
# ---------------------------------------------------------------------------

def submit_intent(payload: dict[str, Any], actor: str = "system") -> dict[str, Any]:
    data = dict(payload or {})
    group, hair, amp, note = _group_key(data)
    pieces = _pieces_from(data)  # 意图允许缺片，但片位/片码本身必须合法
    _missing, gaps = piece_gap(group, pieces)
    actor = actor or data.get("actor") or "system"
    ts = now_iso()
    voucher_no = str(data.get("voucher_no") or f"VCH-{group}-{secrets.token_hex(3)}")
    conn = connect()
    try:
        conn.execute("BEGIN IMMEDIATE")
        cur = conn.execute(
            "INSERT INTO balance_voucher(voucher_no, group_code, bal_no, hair_no, amp_deg, "
            "intent, status, missing_codes, piece_count, actor, note, created_at, updated_at) "
            "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (voucher_no, group, group, hair, amp,
             json.dumps(data, ensure_ascii=False),
             VOUCHER_PENDING if gaps else VOUCHER_READY,
             json.dumps(gaps, ensure_ascii=False), len(pieces), actor, note, ts, ts),
        )
        vid = int(cur.lastrowid)
        for p in pieces:
            conn.execute(
                "INSERT INTO balance_voucher_piece(voucher_id, slot_no, piece_code, spec, "
                "weight_mg, status, created_at) VALUES (?,?,?,?,?,?,?)",
                (vid, p["slot_no"], p["piece_code"], p.get("spec", ""),
                 p.get("weight_mg"), "凭证片", ts),
            )
        _insert_audit(
            conn, "balance_voucher", vid, "intent_voucher",
            f"落号意图沉账·组{group}·游丝{hair}·已片{len(pieces)}/3·缺片码{gaps}",
            actor,
        )
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()
    return get_voucher_detail(vid)


def list_vouchers(limit: int = 200) -> list[dict[str, Any]]:
    with connect() as conn:
        vs = conn.execute("SELECT * FROM balance_voucher ORDER BY id DESC LIMIT ?",
                         (limit,)).fetchall()
        pmap: dict[int, list] = {}
        for p in conn.execute(
                "SELECT * FROM balance_voucher_piece ORDER BY slot_no").fetchall():
            pmap.setdefault(p["voucher_id"], []).append(p)
    return [_voucher_group(v, pmap.get(v["id"], [])) for v in vs]


def supplement_voucher_piece(voucher_id: int, piece: dict[str, Any],
                             actor: str = "system") -> dict[str, Any]:
    rows = normalize_pieces([piece])
    p = rows[0]
    actor = actor or "system"
    ts = now_iso()
    conn = connect()
    try:
        conn.execute("BEGIN IMMEDIATE")
        v = conn.execute("SELECT * FROM balance_voucher WHERE id=?", (voucher_id,)).fetchone()
        if not v:
            raise ValueError("落号凭证不存在")
        if v["status"] == VOUCHER_PROMOTED:
            raise ValueError("凭证已原子升正，不可再补片")
        conn.execute(
            "INSERT INTO balance_voucher_piece(voucher_id, slot_no, piece_code, spec, "
            "weight_mg, status, created_at) VALUES (?,?,?,?,?,?,?) "
            "ON CONFLICT(voucher_id, slot_no) DO UPDATE SET piece_code=excluded.piece_code, "
            "spec=excluded.spec, weight_mg=excluded.weight_mg, status='凭证补片'",
            (voucher_id, p["slot_no"], p["piece_code"], p.get("spec", ""),
             p.get("weight_mg"), "凭证补片", ts),
        )
        pieces = conn.execute(
            "SELECT * FROM balance_voucher_piece WHERE voucher_id=? ORDER BY slot_no",
            (voucher_id,),
        ).fetchall()
        gaps = gap_codes_for(v["group_code"], [r["slot_no"] for r in pieces])
        status = VOUCHER_PENDING if gaps else VOUCHER_READY
        conn.execute(
            "UPDATE balance_voucher SET missing_codes=?, piece_count=?, status=?, updated_at=? "
            "WHERE id=?",
            (json.dumps(gaps, ensure_ascii=False), len(pieces), status, ts, voucher_id),
        )
        _insert_audit(
            conn, "balance_voucher", voucher_id, "supplement_piece",
            f"凭证{v['voucher_no']}补第{p['slot_no']}片 {p['piece_code']}；剩余缺片码{gaps}",
            actor,
        )
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()
    return get_voucher_detail(voucher_id)


def promote_voucher(voucher_id: int, actor: str = "system") -> dict[str, Any]:
    actor = actor or "system"
    ts = now_iso()
    hair = ""
    conn = connect()
    try:
        conn.execute("BEGIN IMMEDIATE")
        v = conn.execute("SELECT * FROM balance_voucher WHERE id=?", (voucher_id,)).fetchone()
        if not v:
            raise ValueError("落号凭证不存在")
        hair = v["hair_no"]
        if v["status"] == VOUCHER_PROMOTED and v["promoted_fit_id"]:
            conn.commit()
            return get_fit_detail(int(v["promoted_fit_id"]))
        vp = conn.execute(
            "SELECT * FROM balance_voucher_piece WHERE voucher_id=? ORDER BY slot_no",
            (voucher_id,),
        ).fetchall()
        pieces = [dict(r) for r in vp]
        _missing, gaps = piece_gap(v["group_code"], pieces)
        if gaps:
            raise PieceIncomplete(
                f"凭证 {v['voucher_no']} 三片未齐，禁止升正；缺片码 {','.join(gaps)}",
                gaps, v["group_code"], [p["slot_no"] for p in pieces],
            )
        claimed = conn.execute(
            "SELECT id, bal_no FROM balance_fit WHERE hair_no=? AND status='正式' LIMIT 1",
            (v["hair_no"],),
        ).fetchone()
        if claimed:
            raise RegistrationConflict(
                f"游丝点 {v['hair_no']} 已由装校组 {claimed['bal_no']} 正式落号，凭证不可升正",
                hair_no=v["hair_no"],
            )
        cur = conn.execute(
            "INSERT INTO balance_fit(bal_no, hair_no, amp_deg, status, note, actor, "
            "created_at, updated_at) VALUES (?,?,?,?,?,?,?,?)",
            (v["group_code"], v["hair_no"], v["amp_deg"] or 0.0, STATE_FORMAL,
             v["note"] or f"凭证 {v['voucher_no']} 原子升正", actor, ts, ts),
        )
        fit_id = int(cur.lastrowid)
        for p in pieces:
            conn.execute(
                "INSERT INTO correction_piece(group_code, fit_id, voucher_id, slot_no, "
                "piece_code, spec, weight_mg, status, actor, created_at, updated_at) "
                "VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                (v["group_code"], fit_id, voucher_id, p["slot_no"], p["piece_code"],
                 p.get("spec") or "", p.get("weight_mg"), "在片", actor, ts, ts),
            )
        conn.execute(
            "UPDATE balance_voucher SET status=?, promoted_fit_id=?, missing_codes='[]', "
            "updated_at=? WHERE id=?",
            (VOUCHER_PROMOTED, fit_id, ts, voucher_id),
        )
        _insert_audit(
            conn, "balance_fit", fit_id, "promote_voucher",
            f"凭证{v['voucher_no']}原子升正·组{v['group_code']}·游丝{v['hair_no']}·"
            f"主记录id={fit_id}·校正片3片双写挂钩 voucher_id={voucher_id}",
            actor,
        )
        conn.commit()
    except sqlite3.IntegrityError as exc:
        conn.rollback()
        raise _conflict_from_integrity(exc, hair) from exc
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()
    return get_fit_detail(fit_id)


# ---------------------------------------------------------------------------
# 校正片凭证跨表双写联查：账实核对（脚本与测试共用）
# ---------------------------------------------------------------------------

def _reconcile_conn(db_path: str | None):
    if db_path:
        c = sqlite3.connect(str(db_path), timeout=15.0)
        c.row_factory = sqlite3.Row
        return c
    return connect()


def reconcile_ledger(db_path: str | None = None) -> dict[str, Any]:
    checks: list[dict[str, Any]] = []
    mismatches: list[str] = []

    def add(name: str, ok: bool, detail: str):
        checks.append({"name": name, "ok": bool(ok), "detail": detail})
        if not ok:
            mismatches.append(f"{name}: {detail}")

    conn = _reconcile_conn(db_path)
    try:
        tables = {r[0] for r in conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table'").fetchall()}
        for required in ("balance_fit", "correction_piece", "balance_voucher",
                         "balance_voucher_piece", "audit_log"):
            add(f"table:{required}", required in tables,
                "表存在" if required in tables else "缺表")
        if not {"correction_piece", "balance_voucher"} <= tables:
            return {"ok": False, "checks": checks, "mismatches": mismatches, "counts": {}}

        fits = conn.execute("SELECT * FROM balance_fit").fetchall()
        pieces = conn.execute("SELECT * FROM correction_piece").fetchall()
        vouchers = conn.execute("SELECT * FROM balance_voucher").fetchall()
        vpieces = conn.execute("SELECT * FROM balance_voucher_piece").fetchall()
        audits = conn.execute("SELECT action, COUNT(*) c FROM audit_log GROUP BY action").fetchall()
        audit_actions = {r["action"]: r["c"] for r in audits}

        p_by_fit: dict[int, list] = {}
        for p in pieces:
            if p["fit_id"] is not None:
                p_by_fit.setdefault(p["fit_id"], []).append(p)
        vp_by_v: dict[int, list] = {}
        for p in vpieces:
            vp_by_v.setdefault(p["voucher_id"], []).append(p)

        # 1) 正式装校必须三片齐（槽位 1/2/3、片码非空、组码一致）
        formal_complete = 0
        for f in fits:
            ps = p_by_fit.get(f["id"], [])
            slots = sorted(int(p["slot_no"]) for p in ps if p["piece_code"])
            if str(f["status"]) == STATE_FORMAL:
                ok = slots == [1, 2, 3] and all(p["group_code"] == f["bal_no"] for p in ps)
                add(f"formal-fit:{f['bal_no']}", ok,
                    f"正式主记录 id={f['id']} 校正片槽位={slots}")
                if ok:
                    formal_complete += 1

        # 2) 校正片外键挂钩完整（fit_id 存在且组码一致；voucher_id 若有也存在）
        fit_ids = {f["id"] for f in fits}
        v_ids = {v["id"] for v in vouchers}
        orphan = [p["id"] for p in pieces if p["fit_id"] is not None and p["fit_id"] not in fit_ids]
        add("correction_piece.fit_id 全部挂钩主记录", not orphan, f"孤儿明细 id={orphan}")
        bad_group = [p["id"] for p in pieces
                     if p["fit_id"] is not None and p["group_code"] !=
                     next((f["bal_no"] for f in fits if f["id"] == p["fit_id"]), None)]
        add("correction_piece.group_code 与主记录一致", not bad_group, f"组码错位明细 id={bad_group}")
        bad_vlink = [p["id"] for p in pieces if p["voucher_id"] is not None and p["voucher_id"] not in v_ids]
        add("correction_piece.voucher_id 全部挂钩凭证", not bad_vlink, f"断钩明细 id={bad_vlink}")

        # 3) 同一游丝点不得有两条正式主记录（争用门闩账实）
        dup_hairs = [r["hair_no"] for r in conn.execute(
            "SELECT hair_no FROM balance_fit WHERE status='正式' GROUP BY hair_no HAVING COUNT(*)>1"
        ).fetchall()]
        add("同一游丝点仅一路正式落号", not dup_hairs, f"重复游丝={dup_hairs}")

        # 4) 已升正凭证：promoted_fit_id 有效，且双写三片齐全
        promoted = [v for v in vouchers if v["status"] == VOUCHER_PROMOTED]
        for v in promoted:
            fit = conn.execute("SELECT * FROM balance_fit WHERE id=?",
                               (v["promoted_fit_id"],)).fetchone() if v["promoted_fit_id"] else None
            cps = [p for p in pieces if p["voucher_id"] == v["id"]]
            slots = sorted(int(p["slot_no"]) for p in cps)
            ok = bool(fit) and fit["status"] == STATE_FORMAL and slots == [1, 2, 3] \
                and all(p["fit_id"] == v["promoted_fit_id"] for p in cps)
            add(f"promoted-voucher:{v['voucher_no']}", ok,
                f"凭证 id={v['id']} -> fit={v['promoted_fit_id']}，双写槽位={slots}")

        # 5) 未升正凭证：missing_codes 与凭证明细实际片位一致
        for v in vouchers:
            if v["status"] == VOUCHER_PROMOTED:
                continue
            ps = vp_by_v.get(v["id"], [])
            _m, gaps = gap_codes_for(v["group_code"], [p["slot_no"] for p in ps])
            try:
                stored = json.loads(v.get("missing_codes") or "[]")
            except ValueError:
                stored = []
            ok = list(stored) == gaps and int(v["piece_count"]) == len(ps)
            add(f"pending-voucher:{v['voucher_no']}", ok,
                f"凭证 id={v['id']} 实有片位={sorted(int(p['slot_no']) for p in ps)} "
                f"缺码={gaps} 账面缺码={stored}")

        # 6) 审计账册覆盖每一笔正式落号（register_fit / promote_voucher 各留痕）
        audit_landing = audit_actions.get("register_fit", 0) + audit_actions.get("promote_voucher", 0)
        add("正式落号审计留痕数与齐套正式组数一致", audit_landing == formal_complete,
            f"齐套正式组={formal_complete}，落号审计={audit_landing}（"
            f"register={audit_actions.get('register_fit', 0)}，promote={audit_actions.get('promote_voucher', 0)}）")

        # 7) 残组扫描：任何主行/明细组片数不足三片（审计发现项，列出但区分严重度）
        residual = []
        for f in fits:
            ps = p_by_fit.get(f["id"], [])
            slots = {int(p["slot_no"]) for p in ps}
            if slots != {1, 2, 3}:
                residual.append({"group_code": f["bal_no"], "fit_id": f["id"],
                                 "status": f["status"], "slots": sorted(slots),
                                 "gap_codes": gap_codes_for(f["bal_no"], sorted(slots))})
        add("校正片明细无残组（所有装校主行三片齐）", not residual,
            f"残组={[r['group_code'] for r in residual]}")

        counts = {
            "balance_fits": len(fits),
            "formal_fits": sum(1 for f in fits if str(f["status"]) == STATE_FORMAL),
            "formal_complete_groups": formal_complete,
            "correction_pieces": len(pieces),
            "vouchers": len(vouchers),
            "vouchers_promoted": len(promoted),
            "voucher_pieces": len(vpieces),
            "residual_groups": len(residual),
            "residual": residual,
            "audit_actions": audit_actions,
        }
        return {"ok": not mismatches, "checks": checks, "mismatches": mismatches,
                "counts": counts}
    finally:
        if db_path:
            conn.close()
