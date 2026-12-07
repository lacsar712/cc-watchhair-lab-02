window.WH = {
  tokenKey: "watchhair_token",
  getToken() { try { return sessionStorage.getItem(this.tokenKey) || ""; } catch (_) { return ""; } },
  setToken(token) {
    try {
      if (token) sessionStorage.setItem(this.tokenKey, token);
      else sessionStorage.removeItem(this.tokenKey);
    } catch (_) {}
  },
  headers(extra) {
    const h = Object.assign({}, extra || {});
    const token = this.getToken();
    if (token) h["X-Watchhair-Token"] = token;
    return h;
  },
  wireChrome() {
    const btn = document.getElementById("btn-logout");
    if (btn && !btn.dataset.bound) {
      btn.dataset.bound = "1";
      btn.onclick = async () => {
        try { await this.post("/api/logout", {}); } catch (_) {}
        this.setToken("");
        location.href = "/login";
      };
    }
  },
  async boot(title) {
    this.wireChrome();
    let me = null;
    try { me = await this.get("/api/me"); } catch (_) { me = null; }
    if (!me || !me.user) { location.href = "/login"; return; }
    const banner = document.getElementById("session-banner");
    if (banner) banner.textContent = me.user.username + " · " + me.user.role + (title ? " · " + title : "");
    if (me.user.role !== "dispatcher") {
      document.querySelectorAll("[data-write-only]").forEach((el) => {
        el.style.opacity = .5;
        el.querySelectorAll("input,button,select").forEach(i => i.disabled = true);
      });
    }
    this.renderChainHint();
  },
  renderChainHint() {
    const box = document.getElementById("triage-hint");
    if (!box) return;
    this.get("/api/gate/triage").then((data) => {
      if (!data.items || !data.items.length) {
        box.innerHTML = '<span class="chip ok">当前无阻断提示</span>';
        return;
      }
      box.innerHTML = `<p class="muted">共 ${data.count} 条</p><ul>` +
        data.items.slice(0, 12).map(i => `<li><span class="chip warn">${i.kind}</span> ${i.ref} · ${i.text}</li>`).join("") +
        "</ul>";
    }).catch((e) => { box.textContent = e.message || String(e); });
  },
  renderReadiness(el, readiness) {
    if (!el || !readiness) return;
    el.innerHTML = `<p>${readiness.summary_zh || ""}</p>` + (readiness.checks || []).map(c =>
      `<div class="chip ${c.ok ? "ok" : "warn"}">${c.title}: ${c.ok ? "可继续" : "阻断"}</div> <span class="muted">${c.detail}</span><br/>`
    ).join("");
  },
  async get(url) {
    const r = await fetch(url, { credentials: "same-origin", headers: this.headers() });
    if (r.status === 401) { this.setToken(""); location.href = "/login"; throw new Error("未登录"); }
    return r.json();
  },
  async post(url, body) {
    const r = await fetch(url, {
      method: "POST", credentials: "same-origin",
      headers: this.headers({ "Content-Type": "application/json" }),
      body: JSON.stringify(body || {})
    });
    const data = await r.json().catch(() => ({}));
    if (!r.ok) throw new Error(data.error || ("HTTP " + r.status));
    return data;
  },
  async api(method, url, body) {
    if (method === "GET") return this.get(url);
    const data = await this.post(url, body);
    if (data.token) this.setToken(data.token);
    return data;
  },
  renderTable(el, rows, prefer) {
    if (!el) return;
    if (!rows || !rows.length) { el.innerHTML = "<p class=\"muted\">暂无数据</p>"; return; }
    const keys = prefer && prefer.length ? [...new Set([...prefer, ...Object.keys(rows[0])])] : Object.keys(rows[0]);
    el.innerHTML = "<table><thead><tr>" + keys.map(k => `<th>${k}</th>`).join("") + "</tr></thead><tbody>" +
      rows.map(r => "<tr>" + keys.map(k => `<td>${r[k] ?? ""}</td>`).join("") + "</tr>").join("") + "</tbody></table>";
  },
  flash(msg, err) {
    const bar = document.getElementById("flash-bar");
    if (!bar) { alert(msg); return; }
    bar.classList.remove("hidden");
    bar.classList.toggle("err", !!err);
    bar.textContent = String(msg && msg.message ? msg.message : msg);
  },
  /* watchhair-02：三片校正片齐套账册的共享渲染（五页同码） */
  esc(v) {
    return String(v == null ? "" : v).replace(/[&<>"']/g, (c) => ({
      "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"
    }[c]));
  },
  gapChips(codes) {
    if (!codes || !codes.length) return '<span class="chip ok">三片齐</span>';
    return codes.map((c) =>
      `<span class="chip gap-code" title="缺片码：装校列表/校正片明细/等时待办附页同码">${this.esc(c)}</span>`
    ).join(" ");
  },
  formalBadge(g) {
    if (g && g.formal) return '<span class="chip badge-formal">正式装校</span>';
    const label = g && g.badge ? g.badge : "可补片";
    return `<span class="chip warn badge-supplement">${this.esc(label)}</span>`;
  },
  renderBalanceGate(el, gate) {
    if (!el || !gate) return;
    const green = gate.lamp === "green";
    const iso = (gate.iso_complete_set || []).map((x) => this.esc(x)).join("、");
    const hair = (gate.hair_balanced_set || []).map((x) => this.esc(x)).join("、");
    el.innerHTML =
      `<div class="gate-lamp ${green ? "lamp-green" : "lamp-red"}">` +
      `<span class="lamp-dot"></span><strong>${green ? "平衡灯 · 绿：三片齐套，可放行等时" : "平衡灯 · 红：缺片未齐，禁止假绿"}</strong></div>` +
      `<p class="muted">${this.esc(gate.summary_zh || "")}</p>` +
      `<div class="gap-row">${this.gapChips(gate.gap_codes)}</div>` +
      `<p class="muted small">等时·齐片集合（键 bal_no）：${iso || "（空）"}<br>` +
      `游丝·已平衡集合（键 hair_no）：${hair || "（空）"}</p>`;
  },
  async loadBalanceGate(el) {
    if (!el) return null;
    try {
      const snap = await this.get("/api/gate/snapshot");
      this.renderBalanceGate(el, snap.balance_gate);
      return snap.balance_gate;
    } catch (e) {
      el.textContent = "平衡灯读取失败：" + (e.message || e);
      return null;
    }
  },
  /* watchhair-02：位差测/温度补偿等下游页共用的齐片门闩附页（只显阻断同码） */
  renderPieceTodo(el, todo) {
    if (!el || !todo) return;
    const blocked = todo.blocked || [];
    let html = `<p class="muted small">齐片门闩附页：可测齐片组 ${(todo.ready || []).length} 组 · ` +
      `阻断残组 ${blocked.length} 组 · 缺片码 ${(todo.gap_codes || []).length} 个（与装校列表/详情/等时附页同码）</p>`;
    if (!blocked.length) {
      html += '<div class="todo-card ready"><span class="chip ok">无缺片残组，齐片门闩全绿</span></div>';
    } else {
      html += blocked.map((b) =>
        `<div class="todo-card blocked"><h4 class="mono">${this.esc(b.group_code)} ` +
        `<span class="chip src-voucher">${b.source === "voucher" ? "凭证" : "装校主行"}</span> ` +
        `<span class="chip warn">${this.esc(b.state || b.kind || "可补片")}</span></h4>` +
        `<p class="muted small">游丝点 ${this.esc(b.hair_no || "—")} · 已到片 ${b.piece_count}/3</p>` +
        `<div class="gap-row">${this.gapChips(b.gap_codes)}</div></div>`
      ).join("");
    }
    el.innerHTML = html;
  },
  async loadPieceAttachment(gateEl, todoEl) {
    try {
      const [snap, todo] = await Promise.all([
        this.get("/api/gate/snapshot"),
        this.get("/api/isochrons/todo")
      ]);
      this.renderBalanceGate(gateEl, snap.balance_gate);
      this.renderPieceTodo(todoEl, todo);
      return { gate: snap.balance_gate, todo };
    } catch (e) {
      if (gateEl) gateEl.textContent = "齐片门闩读取失败：" + (e.message || e);
      if (todoEl) todoEl.textContent = "待办附页读取失败：" + (e.message || e);
      return null;
    }
  }
};
WH.wireChrome();
