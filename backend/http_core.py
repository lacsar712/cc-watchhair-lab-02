# -*- coding: utf-8 -*-
"""Framework-agnostic handlers; adapters translate Request/Response."""
from __future__ import annotations

import json
from importlib import import_module
from pathlib import Path
import os

from auth import ensure_users, login, user_of
from db import ensure_db
from seed import seed_data
from session_util import COOKIE, TOKEN_HDR, current_user, require_login, require_write
from services.policy import policy_bundle
from services import GATE_MOD

FRONTEND = Path(os.environ.get("LAB_FRONTEND") or str(Path(__file__).resolve().parents[1] / "frontend"))


def boot() -> None:
    ensure_users()
    ensure_db()
    seed_data()


def json_bytes(data, status: int = 200):
    return status, json.dumps(data, ensure_ascii=False).encode("utf-8"), "application/json; charset=utf-8"


def html_bytes(name: str):
    path = FRONTEND / name
    if not path.is_file():
        return 404, b"not found", "text/plain"
    return 200, path.read_text(encoding="utf-8").encode("utf-8"), "text/html; charset=utf-8"


def static_bytes(rel: str):
    base = FRONTEND.resolve()
    fp = (FRONTEND / rel).resolve()
    if not str(fp).startswith(str(base)) or not fp.is_file():
        return 404, b"not found", "text/plain"
    ctype = "application/octet-stream"
    if fp.suffix == ".css":
        ctype = "text/css; charset=utf-8"
    elif fp.suffix == ".js":
        ctype = "application/javascript; charset=utf-8"
    return 200, fp.read_bytes(), ctype


def handle(method: str, path: str, body: dict | None, cookies: dict, headers: dict, path_params: dict | None = None):
    """Return (status, body_bytes, content_type, set_cookie|None, del_cookie|None, redirect|None)."""
    class R:
        pass
    req = R()
    req.cookies = cookies or {}
    req.headers = headers or {}
    req.json_body = body or {}
    req.query = {}
    if "?" in path:
        path, qs = path.split("?", 1)
        for part in qs.split("&"):
            if "=" in part:
                k, v = part.split("=", 1)
                req.query[k] = v

    path_params = path_params or {}

    def _user():
        return current_user(req)

    if method == "GET" and path == "/login":
        st, b, ct = html_bytes("login.html")
        return st, b, ct, None, None, None
    if method == "GET" and path in ("/", ""):
        if not _user():
            return 302, b"", "text/plain", None, None, "/login"
        # first page
        from services import FIRST_PAGE
        st, b, ct = html_bytes(f"{FIRST_PAGE}.html")
        return st, b, ct, None, None, None
    if method == "GET" and path.endswith(".html"):
        if not _user():
            return 302, b"", "text/plain", None, None, "/login"
        st, b, ct = html_bytes(path.lstrip("/"))
        return st, b, ct, None, None, None
    if method == "GET" and path.startswith("/static/"):
        st, b, ct = static_bytes(path[len("/static/"):])
        return st, b, ct, None, None, None

    if method == "POST" and path == "/api/login":
        token = login(str((body or {}).get("username") or ""), str((body or {}).get("password") or ""))
        if not token:
            return json_bytes({"error": "用户名或密码错误"}, 401) + (None, None, None)
        st, b, ct = json_bytes({"ok": True, "user": user_of(token), "token": token})
        return st, b, ct, (COOKIE, token), None, None
    if method == "POST" and path == "/api/logout":
        st, b, ct = json_bytes({"ok": True})
        return st, b, ct, None, COOKIE, None
    if method == "GET" and path == "/api/me":
        try:
            u = require_login(req)
        except PermissionError:
            return json_bytes({"error": "未登录"}, 401) + (None, None, None)
        return json_bytes({"user": u}) + (None, None, None)
    if method == "GET" and path == "/api/policy":
        try:
            require_login(req)
        except PermissionError:
            return json_bytes({"error": "未登录"}, 401) + (None, None, None)
        return json_bytes(policy_bundle()) + (None, None, None)

    gate = import_module(f"services.{GATE_MOD}")
    if method == "GET" and path.startswith("/api/gate/snapshot"):
        try:
            require_login(req)
        except PermissionError:
            return json_bytes({"error": "未登录"}, 401) + (None, None, None)
        return json_bytes(gate.snapshot(req.query.get("ref") or req.query.get("batch_no") or "")) + (None, None, None)
    if method == "GET" and path == "/api/gate/triage":
        try:
            require_login(req)
        except PermissionError:
            return json_bytes({"error": "未登录"}, 401) + (None, None, None)
        return json_bytes(gate.triage()) + (None, None, None)
    if method == "GET" and path == "/api/gate/board":
        try:
            require_login(req)
        except PermissionError:
            return json_bytes({"error": "未登录"}, 401) + (None, None, None)
        return json_bytes(gate.board()) + (None, None, None)

    # ---- watchhair-02 伯尔尼校正片齐套账册：落号写口 / 乙案凭证 / 下游读集合 / 联查 ----
    from services import balances_svc as _bsvc
    from services import isochrons_svc as _isvc
    from services import hairs_svc as _hsvc

    def _int(qkey):
        try:
            return int(req.query.get(qkey)) if req.query.get(qkey) not in (None, "") else None
        except (TypeError, ValueError):
            return None

    if method == "GET" and path == "/api/balances/groups":
        try:
            require_login(req)
        except PermissionError:
            return json_bytes({"error": "未登录"}, 401) + (None, None, None)
        return json_bytes({
            "groups": _bsvc.list_groups(),
            "formal_count": _bsvc.formal_installed_count(),
        }) + (None, None, None)

    if method == "GET" and path == "/api/balances/detail":
        try:
            require_login(req)
        except PermissionError:
            return json_bytes({"error": "未登录"}, 401) + (None, None, None)
        try:
            detail = _bsvc.get_group_detail(
                group_code=req.query.get("group") or req.query.get("group_code"),
                fit_id=_int("fit_id"), voucher_id=_int("voucher_id"),
            )
        except ValueError as e:
            return json_bytes({"error": str(e)}, 400) + (None, None, None)
        return json_bytes({"detail": detail}) + (None, None, None)

    if method == "POST" and path == "/api/balances/register":
        try:
            u = require_write(req)
        except PermissionError as e:
            return json_bytes({"error": str(e)}, 403) + (None, None, None)
        try:
            item = _bsvc.register_fit(body or {}, u["username"])
        except _bsvc.PieceIncomplete as e:
            return json_bytes({"error": str(e), "gap_codes": e.gap_codes,
                               "group_code": e.group_code}, 400) + (None, None, None)
        except _bsvc.RegistrationConflict as e:
            return json_bytes({"error": str(e), "conflict": e.conflict,
                               "hair_no": e.hair_no}, 409) + (None, None, None)
        except ValueError as e:
            return json_bytes({"error": str(e)}, 400) + (None, None, None)
        return json_bytes({"item": item}) + (None, None, None)

    if method == "POST" and path == "/api/balances/vouchers":
        try:
            u = require_write(req)
        except PermissionError as e:
            return json_bytes({"error": str(e)}, 403) + (None, None, None)
        try:
            voucher = _bsvc.submit_intent(body or {}, u["username"])
        except ValueError as e:
            payload = {"error": str(e)}
            if getattr(e, "gap_codes", None):
                payload["gap_codes"] = e.gap_codes
            return json_bytes(payload, 400) + (None, None, None)
        return json_bytes({"voucher": voucher}) + (None, None, None)

    if method == "GET" and path == "/api/balances/vouchers":
        try:
            require_login(req)
        except PermissionError:
            return json_bytes({"error": "未登录"}, 401) + (None, None, None)
        return json_bytes({"vouchers": _bsvc.list_vouchers()}) + (None, None, None)

    if method == "POST" and path.startswith("/api/balances/vouchers/") \
            and (path.endswith("/supplement") or path.endswith("/promote")):
        try:
            u = require_write(req)
        except PermissionError as e:
            return json_bytes({"error": str(e)}, 403) + (None, None, None)
        parts = path.strip("/").split("/")  # api / balances / vouchers / <id> / action
        if len(parts) != 5:
            return json_bytes({"error": "bad voucher path"}, 400) + (None, None, None)
        try:
            vid = int(parts[3])
        except (TypeError, ValueError):
            return json_bytes({"error": "bad voucher id"}, 400) + (None, None, None)
        try:
            if path.endswith("/supplement"):
                piece = (body or {}).get("piece") or body or {}
                voucher = _bsvc.supplement_voucher_piece(vid, piece, u["username"])
                return json_bytes({"voucher": voucher}) + (None, None, None)
            item = _bsvc.promote_voucher(vid, u["username"])
            return json_bytes({"item": item}) + (None, None, None)
        except _bsvc.PieceIncomplete as e:
            return json_bytes({"error": str(e), "gap_codes": e.gap_codes}, 400) + (None, None, None)
        except _bsvc.RegistrationConflict as e:
            return json_bytes({"error": str(e), "conflict": e.conflict}, 409) + (None, None, None)
        except ValueError as e:
            return json_bytes({"error": str(e)}, 400) + (None, None, None)

    if method == "GET" and path == "/api/balances/reconcile":
        try:
            require_login(req)
        except PermissionError:
            return json_bytes({"error": "未登录"}, 401) + (None, None, None)
        return json_bytes(_bsvc.reconcile_ledger()) + (None, None, None)

    if method == "GET" and path == "/api/isochrons/todo":
        try:
            require_login(req)
        except PermissionError:
            return json_bytes({"error": "未登录"}, 401) + (None, None, None)
        return json_bytes(_isvc.todo_attachments()) + (None, None, None)

    if method == "GET" and path == "/api/isochrons/eligible":
        try:
            require_login(req)
        except PermissionError:
            return json_bytes({"error": "未登录"}, 401) + (None, None, None)
        return json_bytes({"groups": _isvc.complete_balance_groups()}) + (None, None, None)

    if method == "GET" and path == "/api/hairs/balanced":
        try:
            require_login(req)
        except PermissionError:
            return json_bytes({"error": "未登录"}, 401) + (None, None, None)
        return json_bytes({"set": _hsvc.balanced_set(),
                           "hair_nos": _hsvc.balanced_hair_nos()}) + (None, None, None)

    from services import API_MAP
    for slug, modname in API_MAP.items():
        base = f"/api/{slug}"
        if path == base and method == "GET":
            try:
                require_login(req)
            except PermissionError:
                return json_bytes({"error": "未登录"}, 401) + (None, None, None)
            svc = import_module(f"services.{modname}")
            return json_bytes({"items": svc.list_items()}) + (None, None, None)
        if path == base + "/summary" and method == "GET":
            try:
                require_login(req)
            except PermissionError:
                return json_bytes({"error": "未登录"}, 401) + (None, None, None)
            svc = import_module(f"services.{modname}")
            return json_bytes(svc.summarize()) + (None, None, None)
        if path == base and method == "POST":
            try:
                u = require_write(req)
            except PermissionError as e:
                return json_bytes({"error": str(e)}, 403) + (None, None, None)
            svc = import_module(f"services.{modname}")
            try:
                item = svc.create_item(body or {}, u["username"])
            except ValueError as e:
                payload = {"error": str(e)}
                if getattr(e, "gap_codes", None):
                    payload["gap_codes"] = e.gap_codes
                status = 409 if type(e).__name__ == "RegistrationConflict" else 400
                if status == 409:
                    payload["conflict"] = getattr(e, "conflict", "hairspring_claimed")
                return json_bytes(payload, status) + (None, None, None)
            return json_bytes({"item": item}) + (None, None, None)
        if path.startswith(base + "/") and path.endswith("/status") and method == "POST":
            try:
                u = require_write(req)
            except PermissionError as e:
                return json_bytes({"error": str(e)}, 403) + (None, None, None)
            parts = path.strip("/").split("/")
            # api/{slug}/{id}/status
            try:
                item_id = int(parts[2])
            except Exception:
                return json_bytes({"error": "bad id"}, 400) + (None, None, None)
            svc = import_module(f"services.{modname}")
            try:
                item = svc.update_status(item_id, str((body or {}).get("status") or ""), u["username"])
            except ValueError as e:
                return json_bytes({"error": str(e)}, 400) + (None, None, None)
            return json_bytes({"item": item}) + (None, None, None)

    return 404, b"not found", "text/plain", None, None, None
