# -*- coding: utf-8 -*-
"""watchhair-02 伯尔尼动平衡台 · 三片校正片齐套账册 —— 共享夹具。

三个 shim 测试文件（alpha 甲案原子回滚 / beta 乙案凭证升正与读集合分叉 /
race 双会话抢同一游丝）共用本夹具：每个测试拿到独立临时 SQLite，
并在设置 WATCHHAIR_DATA 之后重新导入 backend 模块，避免 db.DB_PATH
在 collection 期被固化到 /data。
"""
from __future__ import annotations

import json
import sys
import importlib
from pathlib import Path
from types import SimpleNamespace

import pytest

BACKEND_DIR = Path(__file__).resolve().parents[1] / "backend"
FRONTEND_DIR = Path(__file__).resolve().parents[1] / "frontend"

REQUIRED_SLOTS = (1, 2, 3)


def gap_code(group_code: str, slot_no: int) -> str:
    """全链路同码：列表 / 详情 / 等时附页 / 门闩灯共用的缺片码。"""
    return f"QP-{group_code}-P{int(slot_no)}"


def make_pieces(group_code: str, missing_slots=(), *, prefix: str = "CP"):
    """生成三片校正片载荷；missing_slots 中的片位不产出（模拟偷落号缺片）。"""
    missing = set(missing_slots)
    out = []
    labels = {1: "第一片", 2: "第二片", 3: "第三片"}
    weights = {1: 1.20, 2: 2.40, 3: 3.60}
    for slot in REQUIRED_SLOTS:
        if slot in missing:
            continue
        out.append({
            "slot_no": slot,
            "piece_code": f"{prefix}-{group_code}-P{slot}",
            "spec": labels[slot],
            "weight_mg": weights[slot],
        })
    return out


@pytest.fixture
def wh(tmp_path, monkeypatch):
    data_dir = tmp_path / "data"
    monkeypatch.setenv("WATCHHAIR_DATA", str(data_dir))
    monkeypatch.setenv("LAB_FRONTEND", str(FRONTEND_DIR))
    if str(BACKEND_DIR) not in sys.path:
        sys.path.insert(0, str(BACKEND_DIR))

    # 让 db 以新的 WATCHHAIR_DATA 重新加载，连带重导所有 backend 模块。
    for name in list(sys.modules):
        if name == "db" or name == "auth" or name == "seed" or name == "session_util" \
                or name == "http_core" or name == "main" or name.startswith("services"):
            del sys.modules[name]

    import db  # noqa: E402
    db.ensure_db()
    import auth  # noqa: E402
    auth.ensure_users()
    from services import balances_svc, isochrons_svc, hairs_svc, hair_gate, policy  # noqa: E402
    http_core = importlib.import_module("http_core")  # noqa: E402

    ctx = SimpleNamespace()
    ctx.tmp_path = tmp_path
    ctx.data_dir = data_dir
    ctx.db = db
    ctx.auth = auth
    ctx.policy = policy
    ctx.balances = balances_svc
    ctx.isochrons = isochrons_svc
    ctx.hairs = hairs_svc
    ctx.gate = hair_gate
    ctx.http = http_core
    ctx.gap_code = staticmethod(gap_code)
    ctx.make_pieces = staticmethod(make_pieces)
    return ctx


def login_headers(ctx, username: str = "dispatcher", password: str = "watchhair") -> dict:
    token = ctx.auth.login(username, password)
    assert token, "登录失败：dispatcher/watchhair"
    return {"X-Watchhair-Token": token}


def http_json(ctx, method: str, path: str, body=None, headers=None, cookies=None):
    """直调框架无关入口 http_core.handle，返回 (status, json_body)。"""
    st, raw, _ct, _set_c, _del_c, _redir = ctx.http.handle(
        method, path, body if body is not None else {}, cookies or {}, headers or {}
    )
    try:
        data = json.loads(raw.decode("utf-8")) if raw else {}
    except Exception:
        data = {"_raw": raw.decode("utf-8", "replace")}
    return st, data
