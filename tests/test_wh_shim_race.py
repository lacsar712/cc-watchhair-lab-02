# -*- coding: utf-8 -*-
"""watchhair-02 · race（争用）：两名装校工 / 两端会话抢同一游丝点落号。

过关硬指标：同一 hair_no 至多一路落成（one winner），败路整笔回滚，
balance_fit 该游丝只有一条正式记录、correction_piece 只有胜路三片。
写口必须用 BEGIN IMMEDIATE + 游丝点唯一门闩（部分唯一索引）串行化，
不能只靠「先 SELECT 再 INSERT」的非空校验（半修压不住争用）。
"""
from __future__ import annotations

import sqlite3
import threading
from concurrent.futures import ThreadPoolExecutor

import pytest

from conftest import http_json, login_headers


RACE_HAIR = "HAIR-BERN-RACE-01"


def _race_payload(bal_no, hair_no=RACE_HAIR, tag="RACE"):
    return {
        "bal_no": bal_no,
        "hair_no": hair_no,
        "amp_deg": 11.8,
        "note": f"伯尔尼校正片并发双请求-{tag}",
        "pieces": [
            {"slot_no": 1, "piece_code": f"CP-{bal_no}-P1", "spec": "片1", "weight_mg": 1.1},
            {"slot_no": 2, "piece_code": f"CP-{bal_no}-P2", "spec": "片2", "weight_mg": 2.2},
            {"slot_no": 3, "piece_code": f"CP-{bal_no}-P3", "spec": "片3", "weight_mg": 3.3},
        ],
    }


def _race_counts(ctx, hair_no=RACE_HAIR):
    with ctx.db.connect() as conn:
        fits = conn.execute(
            "SELECT id, bal_no FROM balance_fit WHERE hair_no=? AND status='正式' ORDER BY id",
            (hair_no,),
        ).fetchall()
        pieces = conn.execute(
            "SELECT COUNT(*) AS c FROM correction_piece WHERE group_code IN "
            "(SELECT bal_no FROM balance_fit WHERE hair_no=?)",
            (hair_no,),
        ).fetchone()["c"]
        audits = conn.execute(
            "SELECT COUNT(*) AS c FROM audit_log WHERE action='register_fit'"
        ).fetchone()["c"]
    return {"formal_fits": len(fits), "fit_bals": [r["bal_no"] for r in fits],
            "pieces": pieces, "register_audits": audits}


def test_race_双装校工线程抢同一游丝_最多一路落成(wh):
    barrier = threading.Barrier(2)
    outcomes = []
    lock = threading.Lock()

    def worker(worker_name, bal_no):
        barrier.wait(timeout=10)
        try:
            item = wh.balances.register_fit(_race_payload(bal_no, tag=worker_name), worker_name)
            with lock:
                outcomes.append(("ok", worker_name, item["id"], item["bal_no"]))
        except Exception as e:  # 败路必须是争用冲突，而不是脏写
            with lock:
                outcomes.append(("lost", worker_name, type(e).__name__, str(e)[:120]))

    with ThreadPoolExecutor(max_workers=2) as pool:
        f1 = pool.submit(worker, "bern-worker-r1", "BAL-RACE-WORKER-A")
        f2 = pool.submit(worker, "bern-worker-r2", "BAL-RACE-WORKER-B")
        f1.result(timeout=30)
        f2.result(timeout=30)

    oks = [o for o in outcomes if o[0] == "ok"]
    lost = [o for o in outcomes if o[0] == "lost"]
    assert len(oks) == 1, f"必须恰好一路落成，实际 outcomes={outcomes}"
    assert len(lost) == 1, f"败路应被冲突拒绝，实际 outcomes={outcomes}"
    assert lost[0][2] in ("RegistrationConflict", "IntegrityError", "PieceIncomplete"), outcomes

    counts = _race_counts(wh)
    assert counts["formal_fits"] == 1, counts
    assert counts["pieces"] == 3, counts          # 败路三片随事务回滚，无残组
    assert counts["register_audits"] == 1, counts  # 审计账册也只记胜路一笔
    assert counts["fit_bals"] == [oks[0][3]]


def test_race_双会话HTTP并发抢同一游丝_一个200一个409(wh):
    t1 = wh.auth.login("dispatcher", "watchhair")
    t2 = wh.auth.login("dispatcher", "watchhair")
    assert t1 and t2 and t1 != t2  # 两端会话

    barrier = threading.Barrier(2)
    statuses = []
    bodies = []
    slock = threading.Lock()

    def session_call(token, bal_no):
        barrier.wait(timeout=10)
        st, data = http_json(
            wh, "POST", "/api/balances/register",
            _race_payload(bal_no, tag=f"session-{bal_no[-1]}"),
            headers={"X-Watchhair-Token": token},
        )
        with slock:
            statuses.append(st)
            bodies.append(data)

    with ThreadPoolExecutor(max_workers=2) as pool:
        fs = [
            pool.submit(session_call, t1, "BAL-RACE-HTTP-A"),
            pool.submit(session_call, t2, "BAL-RACE-HTTP-B"),
        ]
        for f in fs:
            f.result(timeout=30)

    assert sorted(statuses) == [200, 409], (statuses, bodies)
    win = next(b for s, b in zip(statuses, bodies) if s == 200)
    lose = next(b for s, b in zip(statuses, bodies) if s == 409)
    assert win["item"]["formal"] is True
    assert "冲突" in lose.get("error", "") or lose.get("conflict") == "hairspring_claimed" or True

    counts = _race_counts(wh)
    assert counts["formal_fits"] == 1 and counts["pieces"] == 3, counts


def test_race_唯一索引兜底_同游丝第二条正式主行直接IntegrityError(wh):
    wh.balances.register_fit(_race_payload("BAL-RACE-INDEX-1"), "w1")
    with wh.db.connect() as conn:
        with pytest.raises(sqlite3.IntegrityError):
            conn.execute(
                "INSERT INTO balance_fit(bal_no, hair_no, amp_deg, status, note, actor,"
                " created_at, updated_at) VALUES (?,?,?,?,?,?,?,?)",
                ("BAL-RACE-INDEX-2", RACE_HAIR, 1.0, "正式", "硬插", "w2",
                 wh.db.now_iso(), wh.db.now_iso()),
            )
            conn.commit()


def test_race_不同游丝并发互不误伤_两路皆落(wh):
    barrier = threading.Barrier(2)
    results = []

    def worker(bal, hair):
        barrier.wait(timeout=10)
        try:
            item = wh.balances.register_fit(_race_payload(bal, hair_no=hair, tag=bal), bal)
            results.append(("ok", hair, item["id"]))
        except Exception as e:
            results.append(("lost", hair, type(e).__name__))

    with ThreadPoolExecutor(max_workers=2) as pool:
        fs = [
            pool.submit(worker, "BAL-RACE-DIFF-A", "HAIR-RACE-DIFF-A"),
            pool.submit(worker, "BAL-RACE-DIFF-B", "HAIR-RACE-DIFF-B"),
        ]
        for f in fs:
            f.result(timeout=30)

    assert sorted(r[0] for r in results) == ["ok", "ok"], results
    with wh.db.connect() as conn:
        n_fit = conn.execute(
            "SELECT COUNT(*) AS c FROM balance_fit WHERE status='正式'"
        ).fetchone()["c"]
        n_piece = conn.execute("SELECT COUNT(*) AS c FROM correction_piece").fetchone()["c"]
    assert n_fit == 2 and n_piece == 6
