# -*- coding: utf-8 -*-
"""watchhair-02 · 甲案（alpha）：落号写口把装校主记录与三片校正片明细捆死同一事务。

题面锚点：
  - 夹具「缺第三片偷落号」：主行可能已写入，但第三片校正片缺失，正式计数却已涨 —— 必须先挂红。
  - 甲案缺任一片 => 整笔回滚：balance_fit 与 correction_piece 皆零改。
  - 三片齐 => 主记录 + 三明细同一事务落库，正式装校计数只涨 1。
  - HTTP 写口（/api/balances/register 与旧 /api/balances 带 pieces）同契约，缺片返回缺片码。
"""
from __future__ import annotations

import pytest

from conftest import http_json, login_headers


GROUP_A = "BAL-BERN-ALPHA-01"
HAIR_A = "HAIR-BERN-ALPHA-01"
GAP_P3_A = f"QP-{GROUP_A}-P3"


def _pieces(group):
    return [
        {"slot_no": 1, "piece_code": f"CP-{group}-P1", "spec": "第一片", "weight_mg": 1.2},
        {"slot_no": 2, "piece_code": f"CP-{group}-P2", "spec": "第二片", "weight_mg": 2.4},
        {"slot_no": 3, "piece_code": f"CP-{group}-P3", "spec": "第三片", "weight_mg": 3.6},
    ]


def _payload(group=GROUP_A, hair=HAIR_A, missing=(), **over):
    body = {
        "bal_no": group,
        "hair_no": hair,
        "amp_deg": 12.5,
        "note": "伯尔尼动平衡台·甲案",
        "pieces": [p for p in _pieces(group) if p["slot_no"] not in set(missing)],
    }
    body.update(over)
    return body


def _counts(ctx):
    with ctx.db.connect() as conn:
        fit_n = conn.execute("SELECT COUNT(*) AS c FROM balance_fit").fetchone()["c"]
        try:
            piece_n = conn.execute("SELECT COUNT(*) AS c FROM correction_piece").fetchone()["c"]
        except Exception:
            piece_n = "no-table"
        formal_n = conn.execute(
            "SELECT COUNT(*) AS c FROM balance_fit WHERE status='正式'"
        ).fetchone()["c"]
    return {"fit": fit_n, "piece": piece_n, "formal": formal_n}


def test_alpha_夹具缺第三片偷落号_甲案整笔回滚_balances与校正片皆零改(wh):
    """题面挂红夹具：缺第三片偷落号。缺 P3 时 register_fit 必须拒写且两表零改。"""
    payload = _payload(missing=(3,))
    assert [p["slot_no"] for p in payload["pieces"]] == [1, 2]

    with pytest.raises(Exception) as ei:
        wh.balances.register_fit(payload, "bern-worker-a1")

    err = ei.value
    # 缺片码必须随拒绝带出，供列表/详情/附页同码露出
    assert getattr(err, "gap_codes", None) == [GAP_P3_A], getattr(err, "gap_codes", None)
    assert getattr(err, "group_code", None) == GROUP_A

    counts = _counts(wh)
    assert counts["fit"] == 0, f"甲案回滚后 balance_fit 必须零改，实际 {counts}"
    assert counts["piece"] == 0, f"甲案回滚后 correction_piece 必须零改，实际 {counts}"
    assert counts["formal"] == 0, "正式装校计数不得上涨"

    # 正式计数读模型同样不得把这笔算成正式装校
    assert wh.balances.summarize()["by_status"].get("正式", 0) == 0


def test_alpha_缺任意片位都整笔回滚(wh):
    for missing in ((1,), (2,), (1, 2), (1, 3)):
        group = f"BAL-ALPHA-M{'-'.join(map(str, missing))}"
        code = [f"QP-{group}-P{s}" for s in (1, 2, 3) if s in missing]
        with pytest.raises(Exception) as ei:
            wh.balances.register_fit(
                _payload(group=group, hair=f"HAIR-{group}", missing=missing), "w"
            )
        assert getattr(ei.value, "gap_codes", None) == code


def test_alpha_三片齐_主记录与三明细同一事务落库_正式计数只涨1(wh):
    item = wh.balances.register_fit(_payload(), "bern-worker-a2")

    assert item["status"] == "正式"
    assert item.get("formal") is True
    assert item.get("badge") == "正式装校"
    assert item["gap_codes"] == []
    assert [p["slot_no"] for p in item["pieces"]] == [1, 2, 3]

    counts = _counts(wh)
    assert counts == {"fit": 1, "piece": 3, "formal": 1}, counts

    with wh.db.connect() as conn:
        fit = conn.execute("SELECT * FROM balance_fit WHERE bal_no=?", (GROUP_A,)).fetchone()
        assert fit is not None and fit["status"] == "正式"
        rows = conn.execute(
            "SELECT slot_no, piece_code, fit_id FROM correction_piece "
            "WHERE group_code=? ORDER BY slot_no", (GROUP_A,)
        ).fetchall()
    assert [r["slot_no"] for r in rows] == [1, 2, 3]
    assert all(r["fit_id"] == fit["id"] for r in rows)
    assert [r["piece_code"] for r in rows] == [f"CP-{GROUP_A}-P{i}" for i in (1, 2, 3)]
    assert wh.balances.summarize()["by_status"].get("正式") == 1


def test_alpha_片位重复或片码为空一律拒写(wh):
    bad = _payload()
    bad["pieces"][1] = dict(bad["pieces"][1], slot_no=1)  # 两片抢 P1
    with pytest.raises(Exception):
        wh.balances.register_fit(bad, "w")
    bad2 = _payload()
    bad2["pieces"][2]["piece_code"] = "  "
    with pytest.raises(Exception):
        wh.balances.register_fit(bad2, "w")
    assert _counts(wh)["fit"] == 0


def test_alpha_http_register_缺第三片返回400且带同码(wh):
    headers = login_headers(wh)
    st, data = http_json(wh, "POST", "/api/balances/register", _payload(missing=(3,)), headers)
    assert st == 400, data
    assert data.get("gap_codes") == [GAP_P3_A], data
    assert _counts(wh)["fit"] == 0 and _counts(wh)["piece"] == 0


def test_alpha_http_register_三片齐返回正式装校项(wh):
    headers = login_headers(wh)
    st, data = http_json(wh, "POST", "/api/balances/register", _payload(), headers)
    assert st == 200, data
    item = data["item"]
    assert item["formal"] is True and item["badge"] == "正式装校"
    assert len(item["pieces"]) == 3


def test_alpha_旧通用口_post_balances带片也走捆死事务(wh):
    """旧通用写口 POST /api/balances 一旦携带校正片，也必须走同一原子落号口。"""
    headers = login_headers(wh)
    body = _payload(group="BAL-ALPHA-GENERIC", hair="HAIR-ALPHA-GENERIC",
                    missing=(3,), status="正式")
    st, data = http_json(wh, "POST", "/api/balances", body, headers)
    assert st == 400, data
    assert data.get("gap_codes") == ["QP-BAL-ALPHA-GENERIC-P3"], data
    assert _counts(wh)["fit"] == 0


def test_alpha_observer只读账号不可落号(wh):
    headers = login_headers(wh, username="observer", password="watchhair")
    st, data = http_json(wh, "POST", "/api/balances/register", _payload(), headers)
    assert st == 403, data
    assert _counts(wh)["fit"] == 0
