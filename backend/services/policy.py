# -*- coding: utf-8 -*-
from __future__ import annotations

ALLOWED = {
    'movement_in': ['失败', '已完成', '已封', '已签发', '待上架', '待入', '待压', '待开', '待成', '待捻', '待校', '待测', '待记', '待走', '未判', '未检', '未测', '未清', '未满', '未稳', '未记', '未评', '未齐', '正式', '草稿', '试凝', '试拆', '试焙', '试煮', '试配', '进行中', '降温中'],
    'hairspring_pick': ['失败', '已完成', '已封', '已签发', '待上架', '待入', '待压', '待开', '待成', '待捻', '待校', '待测', '待记', '待走', '未判', '未检', '未测', '未清', '未满', '未稳', '未记', '未评', '未齐', '正式', '草稿', '试凝', '试拆', '试焙', '试煮', '试配', '进行中', '降温中'],
    'balance_fit': ['失败', '已完成', '已封', '已签发', '待上架', '待入', '待压', '待开', '待成', '待捻', '待校', '待测', '待记', '待走', '未判', '未检', '未测', '未清', '未满', '未稳', '未记', '未评', '未齐', '正式', '草稿', '试凝', '试拆', '试焙', '试煮', '试配', '进行中', '降温中', '可补片'],
    'isochron_test': ['失败', '已完成', '已封', '已签发', '待上架', '待入', '待压', '待开', '待成', '待捻', '待校', '待测', '待记', '待走', '未判', '未检', '未测', '未清', '未满', '未稳', '未记', '未评', '未齐', '正式', '草稿', '试凝', '试拆', '试焙', '试煮', '试配', '进行中', '降温中'],
    'position_test': ['失败', '已完成', '已封', '已签发', '待上架', '待入', '待压', '待开', '待成', '待捻', '待校', '待测', '待记', '待走', '未判', '未检', '未测', '未清', '未满', '未稳', '未记', '未评', '未齐', '正式', '草稿', '试凝', '试拆', '试焙', '试煮', '试配', '进行中', '降温中'],
    'temp_comp': ['失败', '已完成', '已封', '已签发', '待上架', '待入', '待压', '待开', '待成', '待捻', '待校', '待测', '待记', '待走', '未判', '未检', '未测', '未清', '未满', '未稳', '未记', '未评', '未齐', '正式', '草稿', '试凝', '试拆', '试焙', '试煮', '试配', '进行中', '降温中'],
    'rate_run': ['失败', '已完成', '已封', '已签发', '待上架', '待入', '待压', '待开', '待成', '待捻', '待校', '待测', '待记', '待走', '未判', '未检', '未测', '未清', '未满', '未稳', '未记', '未评', '未齐', '正式', '草稿', '试凝', '试拆', '试焙', '试煮', '试配', '进行中', '降温中'],
    'final_cert': ['失败', '已完成', '已封', '已签发', '待上架', '待入', '待压', '待开', '待成', '待捻', '待校', '待测', '待记', '待走', '未判', '未检', '未测', '未清', '未满', '未稳', '未记', '未评', '未齐', '正式', '草稿', '试凝', '试拆', '试焙', '试煮', '试配', '进行中', '降温中'],
}


def validate_status(table: str, status: str) -> None:
    allowed = ALLOWED.get(table)
    if allowed is None:
        return
    if status not in allowed:
        raise ValueError(f"状态不允许: {status}")


def transition_note(table: str, old: str, new: str) -> str:
    return f"{table} {old} -> {new}"


def policy_bundle() -> dict:
    return {
        "product": 'cc-watchhair-lab',
        "title": '钟表游丝校准台',
        "chain": '机芯入台 → 游丝选配 → 摆轮装校 → 等时性测 → 位差测 → 温度补偿 → 走时走字 → 出厂检定签',
        "forbid": '切向/粗磨/克拉/品位证/回测批/风控尺',
        "tables": list(ALLOWED.keys()),
        "correction_pieces_required": CORRECTION_PIECE_COUNT,
        "correction_slots": list(CORRECTION_SLOTS),
    }


# ---------------------------------------------------------------------------
# watchhair-02 伯尔尼动平衡台 · 三片校正片齐套政策（全链路同一套缺片码）
# ---------------------------------------------------------------------------
CORRECTION_PIECE_COUNT = 3
CORRECTION_SLOTS = (1, 2, 3)

STATE_FORMAL = '正式'            # 正式装校（主记录 + 三片明细齐套且同事务落库）
STATE_SUPPLEMENTABLE = '可补片'  # 明细未齐，详情停在可补片，不得刷正式徽
VOUCHER_PENDING = '凭证待齐'     # 乙案：意图凭证物化但缺片
VOUCHER_READY = '凭证齐套'       # 乙案：三片已补，待原子升正
VOUCHER_PROMOTED = '已升正'      # 乙案：已原子升正为正式装校


def gap_code(group_code: str, slot_no: int) -> str:
    """缺片码：装校列表 / 校正片明细 / 等时待办附页 / hair_gate 平衡灯共用同码。"""
    return f"QP-{group_code}-P{int(slot_no)}"


def missing_slots(present_slots) -> list[int]:
    present = {int(s) for s in (present_slots or []) if s is not None}
    return [s for s in CORRECTION_SLOTS if s not in present]


def gap_codes_for(group_code: str, present_slots) -> list[str]:
    return [gap_code(group_code, s) for s in missing_slots(present_slots)]


def piece_gap(group_code: str, pieces) -> tuple[list[int], list[str]]:
    present = [p.get("slot_no") for p in (pieces or []) if isinstance(p, dict)]
    miss = missing_slots(present)
    return miss, [gap_code(group_code, s) for s in miss]


def normalize_pieces(raw) -> list[dict[str, Any]]:
    """归一校正片载荷：按片位排序；非法片位 / 重复片位 / 空片码一律拒绝。

    允许传入 list[dict]（slot_no/piece_code）或 list[str]（按序对应 P1..Pn）。
    """
    if raw is None:
        raw = []
    if isinstance(raw, dict):
        raw = raw.get("pieces") or raw.get("correction_pieces") or []
    if not isinstance(raw, (list, tuple)):
        raise ValueError("校正片明细必须是列表")
    out: list[dict[str, Any]] = []
    seen: set[int] = set()
    for idx, item in enumerate(raw):
        extra: dict[str, Any] = {}
        if isinstance(item, str):
            slot, code = idx + 1, item
        elif isinstance(item, dict):
            slot = item.get("slot_no", item.get("slot", item.get("position", idx + 1)))
            code = item.get("piece_code", item.get("code", item.get("piece_no")))
            extra = item
        else:
            raise ValueError("校正片明细格式错误")
        try:
            slot = int(slot)
        except (TypeError, ValueError):
            raise ValueError(f"校正片片位非法: {slot!r}")
        if slot not in CORRECTION_SLOTS:
            raise ValueError(f"校正片片位只允许 1/2/3，收到片位 {slot}")
        code = str(code or "").strip()
        if not code:
            raise ValueError(f"第 {slot} 片校正片码不能为空")
        if slot in seen:
            raise ValueError(f"校正片第 {slot} 片重复落位")
        seen.add(slot)
        row: dict[str, Any] = {"slot_no": slot, "piece_code": code}
        for key in ("spec", "status"):
            if extra.get(key) is not None:
                row[key] = str(extra[key])
        if extra.get("weight_mg") is not None:
            try:
                row["weight_mg"] = float(extra["weight_mg"])
            except (TypeError, ValueError):
                pass
        out.append(row)
    out.sort(key=lambda r: r["slot_no"])
    return out
