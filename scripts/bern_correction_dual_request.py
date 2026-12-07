#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
伯尔尼动平衡台 · 校正片并发双请求脚本（watchhair-02）

场景：两名装校工持有两个独立会话（两次 /api/login 得到两个不同 token），
选中同一个游丝点 hair_no，各自以不同装校组 bal_no 录入 P1/P2/P3 三片齐
校正片，并在同一道 Barrier 上同时 POST /api/balances/register 落号。

硬门闩（服务端）：
  1) 写事务 BEGIN IMMEDIATE 串行化；
  2) 同 hair_no 的正式装校由部分唯一索引
     ux_balance_fit_hair_formal ON balance_fit(hair_no) WHERE status='正式' 兜底；
  3) register_fit 三片不齐即 PieceIncomplete 整笔回滚（本脚本两片请求都齐片，
     所以竞争结果应为 200 vs 409，而不是 400）。

期望对账：
  - 两个 HTTP 状态码恰好为 {200, 409}；
  - 200 一路 item.formal=true、gap_codes=[]、piece_count=3；
  - 409 一路 body.conflict == "hairspring_claimed"；
  - GET /api/balances/groups 中该 hair_no 只有 1 条正式组、3 条明细；
  - GET /api/balances/reconcile 打印跨表联查账实（全局 ok 可能因种子历史残组
    BAL_-03 为 false——那是被审计曝光的旧账，不影响本并发用例的判定）。

用法：
  python3 scripts/bern_correction_dual_request.py \
      [--base-url http://127.0.0.1:14300] \
      [--username dispatcher] [--password watchhair] \
      [--hair-no HAIR-BERN-DUAL-xxxx] [--timeout 20]
退出码：全部断言通过 0；否则 1。
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import threading
import time
import urllib.error
import urllib.request
from datetime import datetime

PASS = "[PASS]"
FAIL = "[FAIL]"
INFO = "[INFO]"


def log(mark: str, msg: str) -> None:
    print(f"{mark} {datetime.now().strftime('%H:%M:%S.%f')[:-3]} {msg}", flush=True)


def http_request(base: str, method: str, path: str, token: str | None = None,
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
            return resp.status, {"_raw": raw}
    except urllib.error.HTTPError as exc:
        raw = exc.read().decode("utf-8", "replace")
        try:
            body = json.loads(raw) if raw else {}
        except json.JSONDecodeError:
            body = {"error": raw}
        return exc.code, body
    except urllib.error.URLError as exc:
        return 0, {"error": f"连接失败: {exc.reason}"}


def wait_ready(base: str, timeout: float) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        st, _ = http_request(base, "GET", "/login", timeout=5)
        if st == 200:
            return True
        time.sleep(0.5)
    return False


def login(base: str, username: str, password: str) -> str:
    st, body = http_request(base, "POST", "/api/login",
                            payload={"username": username, "password": password})
    if st != 200 or not body.get("token"):
        raise RuntimeError(f"登录失败 status={st} body={body}")
    return body["token"]


def make_payload(bal_no: str, hair_no: str, worker: int, run_tag: str) -> dict:
    return {
        "bal_no": bal_no,
        "hair_no": hair_no,
        "amp_deg": round(12.0 + worker * 0.1, 2),
        "note": f"伯尔尼校正片并发双请求 worker-{worker} run={run_tag}",
        "pieces": [
            {"slot_no": 1, "piece_code": f"CP-{bal_no}-P1", "spec": "P1 校正片", "weight_mg": 1.2},
            {"slot_no": 2, "piece_code": f"CP-{bal_no}-P2", "spec": "P2 校正片", "weight_mg": 2.4},
            {"slot_no": 3, "piece_code": f"CP-{bal_no}-P3", "spec": "P3 校正片", "weight_mg": 3.6},
        ],
    }


def main() -> int:
    ap = argparse.ArgumentParser(description="伯尔尼校正片并发双请求（同游丝抢落号）")
    ap.add_argument("--base-url", default=os.environ.get("WATCHHAIR_BASE_URL", "http://127.0.0.1:14300"))
    ap.add_argument("--username", default=os.environ.get("WATCHHAIR_USER", "dispatcher"))
    ap.add_argument("--password", default=os.environ.get("WATCHHAIR_PASS", "watchhair"))
    ap.add_argument("--hair-no", default=None, help="同一游丝点；默认按时间戳生成唯一名")
    ap.add_argument("--group-a", default=None)
    ap.add_argument("--group-b", default=None)
    ap.add_argument("--wait-timeout", type=float, default=30.0)
    ap.add_argument("--timeout", type=float, default=20.0)
    args = ap.parse_args()

    run_tag = datetime.now().strftime("%Y%m%d%H%M%S") + f"-{os.getpid()}"
    hair_no = args.hair_no or f"HAIR-BERN-DUAL-{run_tag}"
    group_a = args.group_a or f"BAL-BERN-DUAL-A-{run_tag}"
    group_b = args.group_b or f"BAL-BERN-DUAL-B-{run_tag}"

    print("=" * 78)
    print("伯尔尼动平衡台 · 校正片并发双请求对账")
    print(f"  base_url = {args.base_url}")
    print(f"  会话账号 = {args.username}（两名装校工各登录一次，双 token）")
    print(f"  争抢游丝 = {hair_no}")
    print(f"  甲组 bal = {group_a} / 乙组 bal = {group_b}（各三片齐 P1/P2/P3）")
    print("=" * 78, flush=True)

    if not wait_ready(args.base_url, args.wait_timeout):
        log(FAIL, f"服务器在 {args.wait_timeout}s 内未就绪：{args.base_url}（请先启动 backend/main.py）")
        return 1

    try:
        token_a = login(args.base_url, args.username, args.password)
        token_b = login(args.base_url, args.username, args.password)
    except RuntimeError as exc:
        log(FAIL, str(exc))
        return 1
    if token_a == token_b:
        log(FAIL, "两次登录返回了相同 token，无法构成双会话")
        return 1
    log(PASS, f"双会话就绪：tokenA={token_a[:8]}… tokenB={token_b[:8]}…")

    barrier = threading.Barrier(2)
    results: list[dict] = [None, None]  # type: ignore[list-item]

    def worker(idx: int, token: str, bal_no: str):
        payload = make_payload(bal_no, hair_no, idx + 1, run_tag)
        barrier.wait()  # 两路同时放行，最大化争抢窗口
        t0 = time.monotonic()
        st, body = http_request(args.base_url, "POST", "/api/balances/register",
                                token=token, payload=payload, timeout=args.timeout)
        elapsed = (time.monotonic() - t0) * 1000.0
        results[idx] = {"worker": idx + 1, "bal_no": bal_no, "status": st,
                        "body": body, "elapsed_ms": round(elapsed, 1)}
        log(INFO, f"worker-{idx + 1} {bal_no} -> HTTP {st} ({elapsed:.1f}ms) "
                  f"error={body.get('error', '') if isinstance(body, dict) else ''}")

    threads = [
        threading.Thread(target=worker, args=(0, token_a, group_a), name="bern-worker-A"),
        threading.Thread(target=worker, args=(1, token_b, group_b), name="bern-worker-B"),
    ]
    t_start = time.monotonic()
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=args.timeout + 10)
    wall_ms = (time.monotonic() - t_start) * 1000.0
    log(INFO, f"并发段墙钟 {wall_ms:.1f}ms")

    failures: list[str] = []

    if any(r is None for r in results):
        log(FAIL, "有工作线程未返回结果（超时/异常）")
        return 1

    statuses = sorted(r["status"] for r in results)
    if statuses != [200, 409]:
        failures.append(f"状态码集合应为 [200,409]，实际 {statuses}")
        log(FAIL, f"状态码集合异常：{statuses}")
    else:
        log(PASS, "恰好一路 200 落号、一路 409 争抢失败")

    winners = [r for r in results if r["status"] == 200]
    losers = [r for r in results if r["status"] == 409]

    if len(winners) == 1:
        w = winners[0]
        item = (w["body"] or {}).get("item") or {}
        if item.get("formal") is not True:
            failures.append(f"胜路 item.formal != true: {item}")
            log(FAIL, f"胜路返回项非正式：formal={item.get('formal')}")
        else:
            log(PASS, f"胜路 {w['bal_no']} 落为正式装校 id={item.get('id')} "
                      f"piece_count={item.get('piece_count')} gap_codes={item.get('gap_codes')}")
        if item.get("gap_codes"):
            failures.append(f"胜路不应有缺片码：{item.get('gap_codes')}")
        if int(item.get("piece_count") or 0) != 3:
            failures.append(f"胜路片数应为 3，实际 {item.get('piece_count')}")
    else:
        failures.append(f"200 路数应为 1，实际 {len(winners)}")

    if len(losers) == 1:
        l = losers[0]
        conflict = (l["body"] or {}).get("conflict")
        if conflict != "hairspring_claimed":
            failures.append(f"败路 conflict 应为 hairspring_claimed，实际 {conflict!r} body={l['body']}")
            log(FAIL, f"败路未带 hairspring_claimed：{l['body']}")
        else:
            log(PASS, f"败路 {l['bal_no']} 被游丝点门闩拒绝：409 hairspring_claimed "
                      f"hair_no={l['body'].get('hair_no')}")
    else:
        failures.append(f"409 路数应为 1，实际 {len(losers)}")

    # ---- 读侧账实核对：groups 中该游丝点只能有一条正式组 ----
    st, groups_body = http_request(args.base_url, "GET", "/api/balances/groups", token=token_a)
    if st != 200:
        failures.append(f"GET /api/balances/groups 失败 status={st} body={groups_body}")
        log(FAIL, f"读列表失败：{st} {groups_body}")
    else:
        groups = groups_body.get("groups") or []
        mine = [g for g in groups if g.get("hair_no") == hair_no]
        formal_mine = [g for g in mine if g.get("formal")]
        print("\n" + "-" * 78)
        print("对账表 · 同一游丝点的列表投影")
        print(f"  hair_no={hair_no}  命中组={len(mine)}  其中正式={len(formal_mine)}")
        for g in mine:
            print(f"    - group={g.get('group_code')} kind={g.get('kind')} status={g.get('status')} "
                  f"formal={g.get('formal')} pieces={g.get('piece_count')}/3 "
                  f"gap_codes={g.get('gap_codes')}")
        print("-" * 78)
        if len(formal_mine) != 1:
            failures.append(f"该游丝点正式组应为 1 条，实际 {len(formal_mine)}")
            log(FAIL, f"游丝点 {hair_no} 正式组数={len(formal_mine)}（双落号！）")
        else:
            g = formal_mine[0]
            if int(g.get("piece_count") or 0) != 3 or len(g.get("pieces") or []) != 3:
                failures.append(f"胜组明细应为 3 行：piece_count={g.get('piece_count')} "
                                f"pieces={len(g.get('pieces') or [])}")
            else:
                log(PASS, f"列表对账：{hair_no} 仅 1 条正式组 {g.get('group_code')}，"
                          f"校正片明细 3 行（P1/P2/P3），无缺片码")

    # ---- 跨表联查账册（HTTP 视图） ----
    st, rec = http_request(args.base_url, "GET", "/api/balances/reconcile", token=token_a)
    if st == 200 and isinstance(rec, dict):
        counts = rec.get("counts") or {}
        print("\n联查 /api/balances/reconcile 计数：")
        for k in ("balance_fits", "formal_fits", "formal_complete_groups",
                  "correction_pieces", "vouchers", "vouchers_promoted",
                  "voucher_pieces", "residual_groups"):
            print(f"    {k:26s} = {counts.get(k)}")
        bad_checks = [c for c in rec.get("checks", []) if not c.get("ok")]
        if rec.get("ok"):
            log(PASS, "reconcile 全项 ok（跨表双写账实相符）")
        else:
            log(INFO, f"reconcile 全局 ok=false，未过检查 {len(bad_checks)} 项"
                      f"（多为种子历史残组曝光；本并发用例新增账目本身须全部 ok）")
            for c in bad_checks:
                print(f"    [CHECK-FAIL] {c.get('name')} :: {c.get('detail')}")
        # 与本次并发游丝相关的检查必须全过
        related_bad = [c for c in bad_checks
                       if hair_no in str(c.get("detail")) or group_a in str(c.get("name"))
                       or group_b in str(c.get("name")) or hair_no in str(c.get("name"))]
        if related_bad:
            failures.append(f"本次并发相关联查检查失败：{[c.get('name') for c in related_bad]}")
    else:
        log(INFO, f"reconcile 端点不可用（status={st}），跳过跨表联查")

    print("\n" + "=" * 78)
    if failures:
        log(FAIL, "并发双请求脚本判定失败：")
        for f in failures:
            print(f"    ✗ {f}")
        print("=" * 78)
        return 1
    log(PASS, "伯尔尼并发双请求对账通过：同一游丝最多一路落成，胜路三片齐同事务，败路 409 不产生主行/明细。")
    print("=" * 78)
    return 0


if __name__ == "__main__":
    sys.exit(main())
