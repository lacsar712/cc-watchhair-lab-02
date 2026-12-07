/* 钟表游丝校准台 · 等时性测（watchhair-02：齐片集合门闩 + 待办附页同码） */
(function () {
  const api = "/api/isochrons";
  const title = "等时性测";
  let readyGroups = [];
  let blockedMap = {};

  function renderTodo(todo) {
    const box = document.getElementById("iso-todo");
    if (!box || !todo) return;
    readyGroups = todo.ready || [];
    blockedMap = {};
    (todo.blocked || []).forEach((b) => { blockedMap[b.bal_no || b.group_code] = b; });

    const dl = document.getElementById("iso-bal-datalist");
    if (dl) dl.innerHTML = readyGroups.map((g) =>
      `<option value="${WH.esc(g.bal_no)}">${WH.esc(g.hair_no || "")} · ${(g.piece_codes || []).length}片齐</option>`).join("");

    let html = `<div class="todo-cols">` +
      `<div class="todo-card ready"><h4>可测 · 齐片集合（${(todo.ready || []).length}）</h4>`;
    if (!readyGroups.length) {
      html += '<p class="muted small">当前没有三片齐的正式装校组；等时席不得开干。</p>';
    } else {
      html += readyGroups.map((g) =>
        `<div class="gap-row" style="justify-content:space-between">` +
        `<span class="mono">${WH.esc(g.bal_no)}</span><span class="chip ok">三片齐 · 可测</span></div>` +
        `<p class="muted small" style="margin:2px 0 8px">游丝点 ${WH.esc(g.hair_no)} · 片码 ${(g.piece_codes || []).map(WH.esc).join(" / ")}</p>`
      ).join("");
    }
    html += `</div>`;

    html += `<div class="todo-card blocked"><h4>阻断 · 缺片待补（${(todo.blocked || []).length}）</h4>`;
    const blocked = todo.blocked || [];
    if (!blocked.length) {
      html += '<p class="muted small">无缺片残组，附页全绿。</p>';
    } else {
      html += blocked.map((b) =>
        `<div style="margin:6px 0;padding:6px 8px;border:1px solid #6a3a34;border-radius:8px">` +
        `<div><span class="mono">${WH.esc(b.group_code)}</span> ` +
        `<span class="chip src-voucher">${WH.esc(b.source === "voucher" ? "凭证" : "主行")}</span> ` +
        `<span class="chip warn">${WH.esc(b.state || b.kind || "可补片")}</span></div>` +
        `<p class="muted small" style="margin:3px 0">游丝点 ${WH.esc(b.hair_no || "—")} · 已到片 ${b.piece_count}/3</p>` +
        `<div class="gap-row">${WH.gapChips(b.gap_codes)}</div></div>`
      ).join("");
    }
    html += `</div></div>`;

    if ((todo.pending_promotion || []).length) {
      html += `<div class="todo-card" style="border-color:#6a8fd0"><h4>齐套待原子升正（${todo.pending_promotion.length}）</h4>` +
        todo.pending_promotion.map((b) =>
          `<p class="small mono">${WH.esc(b.group_code)} · ${WH.esc(b.voucher_no || "")} · 三片已齐，请到摆轮装校页点「原子升正」</p>`).join("") + `</div>`;
    }
    html += `<p class="muted small">附页汇总：ready=${todo.summary?.ready ?? readyGroups.length}，blocked=${todo.summary?.blocked ?? blocked.length}，` +
      `pending_promotion=${todo.summary?.pending_promotion ?? (todo.pending_promotion || []).length}；全局缺片码：${(todo.gap_codes || []).join("、") || "无"}</p>`;
    box.innerHTML = html;
  }

  async function refreshTodo() {
    const todo = await WH.get(api + "/todo");
    renderTodo(todo);
    await WH.loadBalanceGate(document.getElementById("iso-gate"));
  }

  async function refresh() {
    const rows = await WH.get(api);
    WH.renderTable(document.getElementById("data-table"), rows.items || [], ["id", "status", "note"]);
    const sum = await WH.get(api + "/summary");
    document.getElementById("summary-box").textContent = JSON.stringify(sum, null, 2);
    await refreshTodo();
  }

  function bind() {
    WH.wireChrome();
    document.getElementById("btn-refresh").onclick = () => refresh().catch((e) => WH.flash(e, true));
    document.getElementById("btn-todo-refresh").onclick = () => refreshTodo().catch((e) => WH.flash(e, true));
    document.getElementById("btn-fill-ready").onclick = () => {
      if (!readyGroups.length) { WH.flash("齐片集合为空：缺片未齐，等时席不得开测", true); return; }
      const input = document.querySelector('#action-form [name="bal_no"]');
      input.value = readyGroups[0].bal_no;
      WH.flash(`已填入可测齐片组 ${readyGroups[0].bal_no}`, false);
    };

    document.getElementById("action-form").onsubmit = async (e) => {
      e.preventDefault();
      const fd = new FormData(e.target);
      const bal = (fd.get("bal_no") || "").toString().trim();
      // 页面前置门闩：阻断组直接拦下，并把同码钉给操作员
      if (blockedMap[bal]) {
        const b = blockedMap[bal];
        WH.flash(`等时席拒测：${bal} 缺片未齐（${(b.gap_codes || []).join(",")}），该组不得开干`, true);
        return;
      }
      if (readyGroups.length && !readyGroups.some((g) => g.bal_no === bal)) {
        WH.flash(`等时席拒测：${bal} 不在齐片集合（正式且 P1/P2/P3 齐）；请先到摆轮装校页补齐/升正`, true);
        return;
      }
      try {
        const body = {};
        fd.forEach((v, k) => { body[k] = v; });
        await WH.post(api, body);
        WH.flash(title + "已写入（齐片组）", false);
        e.target.reset();
        await refresh();
      } catch (ex) { WH.flash(ex, true); }
    };
    document.getElementById("btn-cross").onclick = async () => {
      try {
        const ref = document.getElementById("cross-ref").value.trim();
        const out = await WH.get("/api/gate/snapshot?ref=" + encodeURIComponent(ref));
        document.getElementById("cross-out").textContent = JSON.stringify(out, null, 2);
        WH.renderReadiness(document.getElementById("readiness-box"), out.readiness);
        WH.renderBalanceGate(document.getElementById("iso-gate"), out.balance_gate);
      } catch (ex) { WH.flash(ex, true); }
    };
  }
  function start() {
    bind();
    setTimeout(async () => {
      try { await WH.boot(title); await refresh(); }
      catch (e) { WH.flash(e, true); }
    }, 50);
  }
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", start);
  else start();
})();
