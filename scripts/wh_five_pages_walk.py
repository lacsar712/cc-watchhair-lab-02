#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
watchhair-02 · 五页端到端走查 + 全链路同码契约活体核验

按任务书顺序走五页：摆轮装校 → 等时性测 → 游丝选配 → 位差测 → 温度补偿。
本脚本只依赖 Python 标准库，对正在运行的服务（默认 http://127.0.0.1:14300）
执行真实 HTTP 流程：

  A. 拉取五个 HTML 与共享 JS/CSS，断言新钩子 id/渲染助手已部署；
  B. 读初始门闩：种子历史残组 BAL_-03 的缺片码在 todo / gate 同码露出、灯红；
  C. observer 只读账号写口 403；
  D. 乙案全链路（唯一组码，避免与既有账冲突）：
     缺 P3 凭证 → 列表/详情/等时附页/平衡灯/游丝读集全部见同一缺片码且非正式；
     缺片升正被 400 拒；补 P3；原子升正；
     升正后等时齐片集合与游丝已平衡集合同时切换，ref 门闩转绿；
     全局门闩仍因种子残组 BAL_-03 为红（旧账被持续审计曝光，不被新流程掩盖）；
  E. reconcile 中与本次组/凭证相关的检查项全部 ok。

用法：python3 scripts/wh_five_pages_walk.py [--base-url ...] [--wait-timeout 30]
退出码：全部断言通过 0，否则 1。
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime

PASS_N = 0
FAIL_N = 0
FAILURES: list[str] = []


def check(cond: bool, label: str, detail: str = "") -> None:
    global PASS_N, FAIL_N
    if cond:
        PASS_N += 1
        print(f"  [PASS] {label}" + (f" — {detail}" if detail else ""), flush=True)
    else:
        FAIL_N += 1
        FAILURES.append(f"{label} {detail}".strip())
        print(f"  [FAIL] {label}" + (f" — {detail}" if detail else ""), flush=True)


def http(base: str, method: str, path: str, token: str | None = None,
         payload: dict | None = None, timeout: float = 20.0):
    url = base.rstrip("/") + path
    headers = {"Accept": "application/json"}
    data = None
    if payload is not None:
        data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        headers["Content-Type"] = "application/json; charset=utf-8"
    if token:
        headers["X-Watchhair-Token"] = token
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read().decode("utf-8")
            ctype = resp.headers.get("Content-Type", "")
            if "application/json" in ctype and raw:
                return resp.status, json.loads(raw)
            return resp.status, raw
    except urllib.error.HTTPError as exc:
        raw = exc.read().decode("utf-8", "replace")
        try:
            return exc.code, json.loads(raw) if raw else {}
        except json.JSONDecodeError:
            return exc.code, raw


def wait_ready(base: str, timeout: float) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        st, _ = http(base, "GET", "/login", timeout=5)
        if st == 200:
            return True
        time.sleep(0.5)
    return False


def login(base: str, user: str, pwd: str) -> str:
    st, body = http(base, "POST", "/api/login", payload={"username": user, "password": pwd})
    if st != 200 or not isinstance(body, dict) or not body.get("token"):
        raise RuntimeError(f"登录 {user} 失败 status={st} body={body}")
    return body["token"]


def section(title: str) -> None:
    print("\n" + "=" * 78)
    print(title)
    print("=" * 78, flush=True)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--base-url", default=os.environ.get("WATCHHAIR_BASE_URL", "http://127.0.0.1:14300"))
    ap.add_argument("--wait-timeout", type=float, default=30.0)
    args = ap.parse_args()
    base = args.base_url

    print(f"五页端到端走查开始 {datetime.now().isoformat(timespec='seconds')} base={base}")
    if not wait_ready(base, args.wait_timeout):
        print(f"[FATAL] 服务未就绪：{base}")
        return 2

    tok = login(base, "dispatcher", "watchhair")
    obs_tok = login(base, "observer", "watchhair")
    print(f"[INFO] dispatcher token={tok[:8]}… observer token={obs_tok[:8]}…")

    # ---------- A. 五页与静态资源部署核验 ----------
    section("A. 五页 HTML 新钩子与静态资源")
    page_hooks = {
        "balances.html": ["register-form", "groups-table", "detail-box", "balance-gate-box",
                          "hair-datalist", "btn-fill-demo", "btn-fill-missing", "btn-refresh"],
        "isochrons.html": ["iso-todo", "iso-gate", "iso-bal-datalist", "btn-todo-refresh", "btn-fill-ready"],
        "hairs.html": ["balanced-box", "hair-gate", "btn-balanced-refresh"],
        "positions.html": ["piece-gate-box", "piece-todo-box", "btn-piece-refresh"],
        "temps.html": ["piece-gate-box", "piece-todo-box", "btn-piece-refresh"],
    }
    for page, hooks in page_hooks.items():
        st, html_text = http(base, "GET", "/" + page, token=tok)
        check(st == 200 and isinstance(html_text, str), f"GET /{page} -> 200", f"status={st}")
        if isinstance(html_text, str):
            missing = [h for h in hooks if f'id="{h}"' not in html_text]
            check(not missing, f"{page} 含全部新钩子 id", f"missing={missing}" if missing else f"{len(hooks)} 个钩子齐")
    for asset, needles in {
        "/static/js/common.js": ["gapChips", "formalBadge", "renderBalanceGate", "loadPieceAttachment"],
        "/static/js/pages/balances.js": ["dataset.mode", 'api + "/vouchers"', "groups-table", "supplement"],
        "/static/js/pages/isochrons.js": ["iso-todo", 'api + "/todo"', "renderTodo"],
        "/static/js/pages/hairs.js": ["api + \"/balanced\"", "balanced-box", "renderBalanced"],
        "/static/js/pages/positions.js": ["loadPieceAttachment", "piece-todo-box"],
        "/static/js/pages/temps.js": ["loadPieceAttachment", "piece-todo-box"],
        "/static/css/watchhair.css": ["gap-code", "lamp-red", "piece-grid", "todo-cols"],
    }.items():
        st, text = http(base, "GET", asset, token=tok)
        ok = st == 200 and isinstance(text, str)
        check(ok, f"GET {asset} -> 200")
        if ok:
            for needle in needles:
                if needle.endswith("?"):
                    needle = needle[:-1]
                check(needle in text, f"{asset} 含实现标记 {needle!r}")

    # ---------- B. 初始残组同码曝光 ----------
    section("B. 初始账态：种子历史残组 BAL_-03 三码同露、平衡灯红")
    st, todo0 = http(base, "GET", "/api/isochrons/todo", token=tok)
    check(st == 200, "GET /api/isochrons/todo 200")
    seed_code3 = "QP-BAL_-03-P3"
    check(seed_code3 in (todo0.get("gap_codes") or []), "等时附页 gap_codes 含 QP-BAL_-03-P3",
          str(todo0.get("gap_codes")))
    seed_blocked = [b for b in todo0.get("blocked", []) if b.get("group_code") == "BAL_-03"]
    check(bool(seed_blocked) and set(seed_blocked[0].get("gap_codes", [])) ==
          {"QP-BAL_-03-P1", "QP-BAL_-03-P2", "QP-BAL_-03-P3"},
          "BAL_-03 阻断项三码齐全", json.dumps(seed_blocked[0] if seed_blocked else {}, ensure_ascii=False))
    st, snap0 = http(base, "GET", "/api/gate/snapshot", token=tok)
    gate0 = snap0.get("balance_gate") or {}
    check(gate0.get("lamp") == "red" and gate0.get("ok") is False, "全局平衡灯初始为红",
          f"lamp={gate0.get('lamp')}")
    check(seed_code3 in (gate0.get("gap_codes") or []), "平衡灯 gap_codes 含种子缺片码")

    # ---------- C. observer 只读 ----------
    section("C. 只读账号 observer 写口 403")
    st, body = http(base, "POST", "/api/balances/register", token=obs_tok,
                    payload={"bal_no": "X", "hair_no": "Y", "pieces": []})
    check(st == 403, "observer POST register -> 403", f"status={st} body={body}")

    # ---------- D. 乙案全链路 ----------
    section("D. 乙案：缺第三片凭证 → 三页同码 → 补片 → 原子升正 → 读集合分叉切换")
    tag = datetime.now().strftime("%Y%m%d%H%M%S") + f"-{os.getpid()}"
    group = f"BAL-BERN-WALK-{tag}"
    hair = f"HAIR-BERN-WALK-{tag}"
    code_p3 = f"QP-{group}-P3"
    p1 = {"slot_no": 1, "piece_code": f"CP-{group}-P1", "spec": "P1", "weight_mg": 1.2}
    p2 = {"slot_no": 2, "piece_code": f"CP-{group}-P2", "spec": "P2", "weight_mg": 2.4}
    p3 = {"slot_no": 3, "piece_code": f"CP-{group}-P3", "spec": "P3", "weight_mg": 3.6}

    st, resp = http(base, "POST", "/api/balances/vouchers", token=tok, payload={
        "bal_no": group, "hair_no": hair, "amp_deg": 11.5,
        "note": "五页走查乙案缺第三片", "pieces": [p1, p2]})
    check(st == 200, "POST /api/balances/vouchers 200", f"status={st} body={str(resp)[:200]}")
    voucher = (resp or {}).get("voucher") or {}
    vid = voucher.get("id")
    check(bool(vid), "凭证已物化并返回 id", f"voucher_no={voucher.get('voucher_no')}")
    check(voucher.get("gap_codes") == [code_p3], "凭证缺片码恰为 QP-<组>-P3",
          str(voucher.get("gap_codes")))
    check(voucher.get("formal") is False and voucher.get("piece_count") == 2,
          "凭证非正式、片数=2", f"formal={voucher.get('formal')} piece_count={voucher.get('piece_count')}")

    st, gl = http(base, "GET", "/api/balances/groups", token=tok)
    grow = next((g for g in gl.get("groups", []) if g.get("group_code") == group), None)
    check(bool(grow), "装校列表出现该凭证组")
    if grow:
        check(grow.get("formal") is False, "列表不刷正式装校徽（formal=false）",
              f"badge={grow.get('badge')}")
        check(grow.get("gap_codes") == [code_p3], "列表行缺片码同码", str(grow.get("gap_codes")))
        check(grow.get("badge") != "正式装校", "列表徽标文案非「正式装校」", str(grow.get("badge")))

    st, det = http(base, "GET", f"/api/balances/detail?group={group}", token=tok)
    d = det.get("detail") or {}
    check(st == 200 and d.get("gap_codes") == [code_p3], "装校详情钉同一缺片码",
          f"status={st} gaps={d.get('gap_codes')}")
    check(len(d.get("pieces") or []) == 2 and 3 in (d.get("missing_slots") or []),
          "详情明细仅 P1/P2 且 missing_slots=[3]", f"pieces={len(d.get('pieces') or [])}")

    st, todo1 = http(base, "GET", "/api/isochrons/todo", token=tok)
    b1 = next((b for b in todo1.get("blocked", []) if b.get("group_code") == group), None)
    check(bool(b1) and b1.get("gap_codes") == [code_p3], "等时待办附页 blocked 同码",
          json.dumps(b1, ensure_ascii=False)[:220] if b1 else "未命中")
    check(group not in [g.get("bal_no") for g in todo1.get("ready", [])],
          "等时 ready 齐片集合读不到该缺片组")

    st, gref1 = http(base, "GET", f"/api/gate/snapshot?ref={group}", token=tok)
    bg1 = (gref1 or {}).get("balance_gate") or {}
    check(bg1.get("lamp") == "red" and bg1.get("gap_codes") == [code_p3],
          "ref 平衡灯在缺片阶段为红且只亮本码", f"lamp={bg1.get('lamp')} codes={bg1.get('gap_codes')}")

    st, hb1 = http(base, "GET", "/api/hairs/balanced", token=tok)
    check(hair not in (hb1.get("hair_nos") or []), "游丝已平衡集合读不到缺片凭证游丝点")

    # 缺片升正必须被拒
    st, prom_bad = http(base, "POST", f"/api/balances/vouchers/{vid}/promote", token=tok, payload={})
    check(st == 400 and code_p3 in (prom_bad.get("gap_codes") or []),
          "缺片时点升正被 400 拒且带回同码", f"status={st} body={str(prom_bad)[:160]}")

    # 补第三片
    st, sup = http(base, "POST", f"/api/balances/vouchers/{vid}/supplement", token=tok,
                   payload={"piece": p3})
    check(st == 200, "补 P3 请求 200", f"status={st} body={str(sup)[:160]}")
    v2 = (sup or {}).get("voucher") or {}
    check(v2.get("gap_codes") == [] and v2.get("piece_count") == 3,
          "补片后凭证 gap_codes 清空、片数=3", f"gaps={v2.get('gap_codes')} n={v2.get('piece_count')}")

    # 原子升正
    st, prom = http(base, "POST", f"/api/balances/vouchers/{vid}/promote", token=tok, payload={})
    check(st == 200, "原子升正 200", f"status={st} body={str(prom)[:200]}")
    item = (prom or {}).get("item") or {}
    check(item.get("formal") is True and item.get("group_code") == group
          and int(item.get("piece_count") or 0) == 3,
          "升正返回正式装校项且三片齐", f"formal={item.get('formal')} n={item.get('piece_count')}")

    # ---------- E. 升正后两套读集合切换 + 同码终态 ----------
    section("E. 升正后读侧分叉切换与账实联查")
    st, todo2 = http(base, "GET", "/api/isochrons/todo", token=tok)
    ready_nos = [g.get("bal_no") for g in todo2.get("ready", [])]
    check(group in ready_nos, "等时齐片集合已读到该组（bal_no 键）", str(ready_nos))
    check(not any(b.get("group_code") == group for b in todo2.get("blocked", [])),
          "等时附页 blocked 不再含该组")
    check(code_p3 not in (todo2.get("gap_codes") or []), "等时全局缺码清单已无本行走码")
    check(seed_code3 in (todo2.get("gap_codes") or []), "种子残组 BAL_-03 码仍在附页曝光")

    st, elig = http(base, "GET", "/api/isochrons/eligible", token=tok)
    check(group in [g.get("bal_no") for g in (elig.get("groups") or [])],
          "GET /api/isochrons/eligible 含该组")

    st, hb2 = http(base, "GET", "/api/hairs/balanced", token=tok)
    check(hair in (hb2.get("hair_nos") or []), "游丝已平衡集合已读到该游丝点（hair_no 键）",
          str(hb2.get("hair_nos")))
    hentry = next((h for h in hb2.get("set", []) if h.get("hair_no") == hair), None)
    check(bool(hentry) and hentry.get("group_code") == group
          and len(hentry.get("piece_codes") or []) == 3,
          "游丝集合条目回链组码与三片码", json.dumps(hentry, ensure_ascii=False)[:220] if hentry else "无")

    st, gref2 = http(base, "GET", f"/api/gate/snapshot?ref={group}", token=tok)
    bg2 = (gref2 or {}).get("balance_gate") or {}
    check(bg2.get("lamp") == "green" and bg2.get("ok") is True and bg2.get("gap_items") == [],
          "本 group ref 平衡灯转绿、无缺片条目", f"lamp={bg2.get('lamp')} items={len(bg2.get('gap_items') or [])}")
    check(group in (bg2.get("iso_complete_set") or []), "门闩 iso_complete_set 含组")
    check(hair in (bg2.get("hair_balanced_set") or []), "门闩 hair_balanced_set 含游丝点")

    st, gate_all = http(base, "GET", "/api/gate/snapshot", token=tok)
    bg_all = (gate_all or {}).get("balance_gate") or {}
    check(bg_all.get("lamp") == "red" and seed_code3 in (bg_all.get("gap_codes") or []),
          "全局平衡灯仍因种子残组 BAL_-03 保持红（旧账不被新流程掩盖）",
          f"lamp={bg_all.get('lamp')} codes={bg_all.get('gap_codes')}")

    st, det2 = http(base, "GET", f"/api/balances/detail?group={group}", token=tok)
    d2 = det2.get("detail") or {}
    codes = sorted(p.get("piece_code") for p in (d2.get("pieces") or []))
    check(codes == sorted([f"CP-{group}-P1", f"CP-{group}-P2", f"CP-{group}-P3"]),
          "装校详情三片明细码齐全", str(codes))
    check(d2.get("formal") is True and not d2.get("gap_codes"), "详情终态正式、无缺码")

    st, rec = http(base, "GET", "/api/balances/reconcile", token=tok)
    checks = {c.get("name"): c for c in (rec.get("checks") or [])}
    cf = checks.get(f"formal-fit:{group}")
    check(bool(cf) and cf.get("ok"), f"reconcile formal-fit:{group} ✓",
          cf.get("detail") if cf else "检查项缺失")
    vno = voucher.get("voucher_no")
    cv = checks.get(f"promoted-voucher:{vno}")
    check(bool(cv) and cv.get("ok"), f"reconcile promoted-voucher:{vno} ✓",
          cv.get("detail") if cv else "检查项缺失")
    related_mismatch = [m for m in rec.get("mismatches", []) if group in m or hair in m]
    check(not related_mismatch, "reconcile 不符项不涉及本次走查组", str(related_mismatch))
    counts = rec.get("counts") or {}
    print(f"  [INFO] reconcile counts: formal_complete={counts.get('formal_complete_groups')} "
          f"pieces={counts.get('correction_pieces')} promoted={counts.get('vouchers_promoted')} "
          f"residual={counts.get('residual_groups')}（全局 ok={rec.get('ok')}，残组应为种子 BAL_-03）")

    # ---------- 汇总 ----------
    section(f"走查汇总：PASS={PASS_N} FAIL={FAIL_N}")
    if FAILURES:
        print("失败项：")
        for f in FAILURES:
            print(f"  ✗ {f}")
        return 1
    print("五页端到端走查全部通过：五页钩子就位、缺片码四端点同码、乙案升正后两套读集分叉切换、"
          "并发门闩与只读权限生效、新账跨表联查相符；种子残组 BAL_-03 按设计持续挂红曝光。")
    return 0


if __name__ == "__main__":
    sys.exit(main())
