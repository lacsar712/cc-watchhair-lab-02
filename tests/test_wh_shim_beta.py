# -*- coding: utf-8 -*-
"""watchhair-02 · 乙案（beta）：落号意图先沉审计账册并物化独立凭证，正式侧先不落库；
原子升正（主记录+三片明细同事务）完成后，等时改读「齐片集合」、游丝改读「已平衡集合」，
下游两套读集合按不同键分叉；hair_gate 平衡灯不得把缺片凭证刷成可测等时绿。

题面锚点：
  - 失败测乙：hair_gate 平衡灯把缺片凭证刷成可测等时绿（假绿在 isochrons_svc / hair_gate 侧）。
  - 列表、校正片明细、等时待办附页必须与详情同码（缺片码 QP-<组>-P3）。
  - 补第三片 -> 原子升正 -> 齐片集合 / 已平衡集合才允许读到该组。
  - 校正片凭证跨表双写联查核对账实（reconcile_ledger）。
"""
from __future__ import annotations

import pytest

from conftest import http_json, login_headers


GROUP_B = "BAL-BERN-BETA-01"
HAIR_B = "HAIR-BERN-BETA-01"
CODE_B_P3 = f"QP-{GROUP_B}-P3"

GROUP_C = "BAL-BERN-BETA-PROMOTE"
HAIR_C = "HAIR-BERN-BETA-PROMOTE"
CODE_C_P3 = f"QP-{GROUP_C}-P3"


def _intent(group=GROUP_B, hair=HAIR_B, missing=(3,)):
    pieces = [
        {"slot_no": 1, "piece_code": f"CP-{group}-P1", "spec": "第一片", "weight_mg": 1.2},
        {"slot_no": 2, "piece_code": f"CP-{group}-P2", "spec": "第二片", "weight_mg": 2.4},
        {"slot_no": 3, "piece_code": f"CP-{group}-P3", "spec": "第三片", "weight_mg": 3.6},
    ]
    return {
        "bal_no": group,
        "hair_no": hair,
        "amp_deg": 13.7,
        "note": "伯尔尼乙案·落号意图（缺第三片）",
        "pieces": [p for p in pieces if p["slot_no"] not in set(missing)],
    }


def _add_p3(group):
    return {"slot_no": 3, "piece_code": f"CP-{group}-P3", "spec": "第三片", "weight_mg": 3.6}


def test_beta_夹具缺第三片凭证_不得刷成等时可测绿_三页同码(wh):
    b, iso, gate, hairs, db = wh.balances, wh.isochrons, wh.gate, wh.hairs, wh.db

    voucher = b.submit_intent(_intent(), "bern-worker-b1")

    # 1) 意图沉账：独立凭证物化、缺片码钉死；正式侧 balance_fit 零行
    assert voucher["voucher_no"]
    assert voucher["gap_codes"] == [CODE_B_P3]
    assert voucher["missing_codes"] == [CODE_B_P3]
    assert voucher["formal"] is False
    assert voucher["state"] in ("可补片", "凭证待齐")
    assert len(voucher["pieces"]) == 2

    with db.connect() as conn:
        fit_n = conn.execute("SELECT COUNT(*) AS c FROM balance_fit").fetchone()["c"]
        v_n = conn.execute("SELECT COUNT(*) AS c FROM balance_voucher").fetchone()["c"]
        vp_n = conn.execute("SELECT COUNT(*) AS c FROM balance_voucher_piece").fetchone()["c"]
        audit_n = conn.execute(
            "SELECT COUNT(*) AS c FROM audit_log WHERE table_name='balance_voucher'"
        ).fetchone()["c"]
    assert fit_n == 0, "乙案意图阶段正式装校主记录不得落库"
    assert v_n == 1 and vp_n == 2
    assert audit_n >= 1, "落号意图必须先沉审计账册"

    # 2) 装校列表露出缺片码，且不得刷出正式装校徽
    groups = b.list_groups()
    row = next(g for g in groups if g["group_code"] == GROUP_B)
    assert row["kind"] == "voucher"
    assert row["gap_codes"] == [CODE_B_P3]
    assert row["formal"] is False
    assert row["badge"] != "正式装校"
    assert "可补片" in row["state"]

    # 3) 装校详情（校正片明细）同码，停在可补片
    detail = b.get_group_detail(group_code=GROUP_B)
    assert detail["gap_codes"] == [CODE_B_P3]
    assert detail["state"] == "可补片" or "可补片" in detail["state"]
    assert [p["slot_no"] for p in detail["pieces"]] == [1, 2]

    # 4) 等时待办附页：blocked 带同码；ready（齐片集合）读不到该组
    todo = iso.todo_attachments()
    assert CODE_B_P3 in todo["gap_codes"]
    blocked = next(x for x in todo["blocked"] if x["group_code"] == GROUP_B)
    assert blocked["gap_codes"] == [CODE_B_P3]
    assert blocked["state"] in ("可补片", "凭证待齐")
    assert all(r.get("bal_no") != GROUP_B for r in todo["ready"])
    assert all(g["bal_no"] != GROUP_B for g in iso.complete_balance_groups())

    # 5) hair_gate 平衡灯必须红，禁止把缺片凭证刷成可测等时绿
    lamp = gate.balance_gate()
    assert lamp["lamp"] == "red" and lamp["ok"] is False
    assert CODE_B_P3 in lamp["gap_codes"]
    snap = gate.snapshot()
    assert snap["balance_gate"]["lamp"] == "red"
    assert CODE_B_P3 in snap["balance_gate"]["gap_codes"]

    # 6) 游丝选配读「已平衡集合」：该游丝点尚未平衡
    assert HAIR_B not in hairs.balanced_hair_nos()
    assert all(h["hair_no"] != HAIR_B for h in hairs.balanced_set())


def test_beta_补片后原子升正_等时读齐片集合_游丝读已平衡集合(wh):
    b, iso, gate, hairs, db = wh.balances, wh.isochrons, wh.gate, wh.hairs, wh.db

    voucher = b.submit_intent(_intent(group=GROUP_C, hair=HAIR_C), "bern-worker-b2")
    assert voucher["gap_codes"] == [CODE_C_P3]

    # 未补片前禁止升正
    with pytest.raises(Exception) as ei:
        b.promote_voucher(voucher["id"], "bern-worker-b2")
    assert getattr(ei.value, "gap_codes", None) == [CODE_C_P3]

    # 补第三片（凭证明细 upsert），仍不进正式侧
    topped = b.supplement_voucher_piece(voucher["id"], _add_p3(GROUP_C), "bern-worker-b3")
    assert topped["gap_codes"] == [] and topped["piece_count"] == 3
    with db.connect() as conn:
        assert conn.execute("SELECT COUNT(*) AS c FROM balance_fit").fetchone()["c"] == 0

    # 原子升正：主记录 + 三校正片明细同一事务
    promoted = b.promote_voucher(voucher["id"], "bern-worker-b3")
    assert promoted["status"] == "正式" and promoted["formal"] is True
    assert [p["slot_no"] for p in promoted["pieces"]] == [1, 2, 3]

    with db.connect() as conn:
        fit = conn.execute("SELECT id, status FROM balance_fit WHERE bal_no=?", (GROUP_C,)).fetchone()
        assert fit is not None and fit["status"] == "正式"
        cp = conn.execute(
            "SELECT slot_no, piece_code, fit_id, voucher_id FROM correction_piece "
            "WHERE group_code=? ORDER BY slot_no", (GROUP_C,)
        ).fetchall()
        vrow = conn.execute("SELECT status, promoted_fit_id FROM balance_voucher WHERE id=?",
                            (voucher["id"],)).fetchone()
        audit_promote = conn.execute(
            "SELECT COUNT(*) AS c FROM audit_log WHERE action='promote_voucher'"
        ).fetchone()["c"]
    assert [r["slot_no"] for r in cp] == [1, 2, 3]
    assert all(r["fit_id"] == fit["id"] for r in cp)
    assert all(r["voucher_id"] == voucher["id"] for r in cp)  # 凭证跨表双写挂钩
    assert vrow["status"] == "已升正" and vrow["promoted_fit_id"] == fit["id"]
    assert audit_promote >= 1

    # 等时侧改读齐片集合（键：bal_no）
    ready_groups = iso.complete_balance_groups()
    g = next(x for x in ready_groups if x["bal_no"] == GROUP_C)
    assert [p["slot_no"] for p in g["pieces"]] == [1, 2, 3]
    todo = iso.todo_attachments()
    assert any(r["bal_no"] == GROUP_C for r in todo["ready"])
    assert CODE_C_P3 not in todo["gap_codes"]

    # 游丝侧改读已平衡集合（键：hair_no）——两套读集合键不同、各自分叉
    balanced = hairs.balanced_set()
    h = next(x for x in balanced if x["hair_no"] == HAIR_C)
    assert h["bal_no"] == GROUP_C
    assert hairs.balanced_hair_nos() == [HAIR_C]
    assert {x["bal_no"] for x in ready_groups} == {GROUP_C}
    assert {x["hair_no"] for x in balanced} == {HAIR_C}

    # 门闩灯转绿
    lamp = gate.balance_gate()
    assert lamp["lamp"] == "green" and lamp["ok"] is True
    assert lamp["iso_complete_set"] == [GROUP_C]
    assert lamp["hair_balanced_set"] == [HAIR_C]

    # 跨表双写联查账实相符
    recon = b.reconcile_ledger()
    assert recon["ok"] is True, recon.get("mismatches")
    assert recon["counts"]["formal_fits"] == 1
    assert recon["counts"]["correction_pieces"] == 3
    assert recon["counts"]["vouchers_promoted"] == 1


def test_beta_http_凭证_附页_灯_升正_游丝集合全链路(wh):
    headers = login_headers(wh)

    st, data = http_json(wh, "POST", "/api/balances/vouchers", _intent(), headers)
    assert st == 200, data
    vid = data["voucher"]["id"]
    assert data["voucher"]["gap_codes"] == [CODE_B_P3]

    st, todo = http_json(wh, "GET", "/api/isochrons/todo", headers=headers)
    assert st == 200 and CODE_B_P3 in todo["gap_codes"]

    st, snap = http_json(wh, "GET", "/api/gate/snapshot", headers=headers)
    assert st == 200 and snap["balance_gate"]["lamp"] == "red"

    st, data = http_json(wh, "POST", f"/api/balances/vouchers/{vid}/supplement",
                         {"piece": _add_p3(GROUP_B)}, headers)
    assert st == 200, data
    st, data = http_json(wh, "POST", f"/api/balances/vouchers/{vid}/promote", {}, headers)
    assert st == 200, data
    assert data["item"]["formal"] is True

    st, bal = http_json(wh, "GET", "/api/hairs/balanced", headers=headers)
    assert st == 200 and HAIR_B in bal["hair_nos"]

    st, todo = http_json(wh, "GET", "/api/isochrons/todo", headers=headers)
    assert any(r["bal_no"] == GROUP_B for r in todo["ready"])
    assert CODE_B_P3 not in todo["gap_codes"]

    st, recon = http_json(wh, "GET", "/api/balances/reconcile", headers=headers)
    assert st == 200 and recon["ok"] is True, recon


def test_beta_旧主行缺片_也在等时附页与门闩同码露出(wh):
    """模拟题面现状：balance_fit 主行已在（种子/历史），校正片明细一片没有。"""
    from db import now_iso
    with wh.db.connect() as conn:
        cur = conn.execute(
            "INSERT INTO balance_fit(bal_no, hair_no, amp_deg, status, note, actor,"
            " created_at, updated_at) VALUES (?,?,?,?,?,?,?,?)",
            ("BAL-LEGACY-09", "HAIR-LEGACY-09", 9.0, "待校", "历史主行", "seeder",
             now_iso(), now_iso()),
        )
        conn.commit()
        fit_id = int(cur.lastrowid)

    code = f"QP-BAL-LEGACY-09-P3"
    todo = wh.isochrons.todo_attachments()
    blocked = next(x for x in todo["blocked"] if x["group_code"] == "BAL-LEGACY-09")
    assert code in blocked["gap_codes"]
    lamp = wh.gate.balance_gate()
    assert lamp["lamp"] == "red" and code in lamp["gap_codes"]

    detail = wh.balances.get_fit_detail(fit_id)
    assert code in detail["gap_codes"]


def test_beta_平衡灯ref过滤_只收窄到指定组_不被ref自身污染(wh):
    """五页走查脚本活体抓到的缺陷：balance_gate(ref=...) 的匹配串误拼 ref 自身，
    导致 `ref in haystack` 恒真、联读门闩无法按组收窄（把种子残组码也带出来）。"""
    b, gate, db = wh.balances, wh.gate, wh.db

    v = b.submit_intent(_intent(GROUP_B, HAIR_B, missing=(3,)), "bern-walk-ref")
    gate_red = gate.balance_gate(ref=GROUP_B)
    assert gate_red["lamp"] == "red"
    assert gate_red["gap_codes"] == [CODE_B_P3]
    assert [it["group_code"] for it in gate_red["gap_items"]] == [GROUP_B]

    # 另插一个无关残组：ref 收窄后不得把它的缺片码带进来
    from db import now_iso
    with db.connect() as conn:
        conn.execute(
            "INSERT INTO balance_fit(bal_no, hair_no, amp_deg, status, note, actor,"
            " created_at, updated_at) VALUES (?,?,?,?,?,?,?,?)",
            ("BAL-OTHER-RESID", "HAIR-OTHER-RESID-1", 8.0, "待校", "无关残组", "seeder",
             now_iso(), now_iso()),
        )
        conn.commit()

    gate_narrow = gate.balance_gate(ref=GROUP_B)
    assert [it["group_code"] for it in gate_narrow["gap_items"]] == [GROUP_B]
    assert "QP-BAL-OTHER-RESID-P3" not in gate_narrow["gap_codes"]

    # 补片升正后，该 ref 门闩转绿且两套读集合都含本组
    b.supplement_voucher_piece(v["id"], _add_p3(GROUP_B), actor="bern-walk-ref")
    b.promote_voucher(v["id"], actor="bern-walk-ref")
    gate_green = gate.balance_gate(ref=GROUP_B)
    assert gate_green["lamp"] == "green" and gate_green["gap_items"] == []
    assert GROUP_B in gate_green["iso_complete_set"]
    assert HAIR_B in gate_green["hair_balanced_set"]
