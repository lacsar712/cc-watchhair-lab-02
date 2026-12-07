/* 钟表游丝校准台 · 游丝选配（watchhair-02：游丝侧已平衡集合 + 平衡状态列） */
(function () {
  const api = "/api/hairs";
  const title = "游丝选配";
  let balanced = [];
  let balancedNos = new Set();

  function renderBalanced(data) {
    const box = document.getElementById("balanced-box");
    if (!box || !data) return;
    balanced = data.set || [];
    balancedNos = new Set(data.hair_nos || balanced.map((x) => x.hair_no));
    if (!balanced.length) {
      box.innerHTML = '<p class="muted">已平衡集合为空：尚无游丝点挂上三片齐的正式装校组；缺片凭证不会进入本集合。</p>';
      return;
    }
    let html = '<table><thead><tr><th>游丝点 hair_no（读集键）</th><th>装校组 bal_no</th><th>fit_id</th><th>三片校正片码</th><th>状态</th></tr></thead><tbody>';
    for (const b of balanced) {
      html += "<tr>" +
        `<td class="mono"><strong>${WH.esc(b.hair_no)}</strong></td>` +
        `<td class="mono">${WH.esc(b.group_code || b.bal_no)}</td>` +
        `<td>${WH.esc(b.fit_id)}</td>` +
        `<td class="mono small">${(b.piece_codes || []).map(WH.esc).join(" / ")}</td>` +
        '<td><span class="chip badge-formal">已平衡</span></td></tr>';
    }
    html += "</tbody></table>";
    box.innerHTML = html;
  }

  function renderCatalog(rows) {
    const el = document.getElementById("data-table");
    if (!el) return;
    if (!rows || !rows.length) { el.innerHTML = '<p class="muted">暂无游丝目录。</p>'; return; }
    const keys = ["id", "hair_no", "move_no", "spring_code", "status", "note", "actor", "updated_at"];
    let html = "<table><thead><tr><th>平衡状态（读集）</th>" + keys.map((k) => `<th>${k}</th>`).join("") + "</tr></thead><tbody>";
    for (const r of rows) {
      const isBal = balancedNos.has(r.hair_no);
      html += "<tr>" +
        (isBal
          ? '<td><span class="chip badge-formal">已平衡</span></td>'
          : '<td><span class="chip warn badge-supplement">未平衡·缺齐片正式组</span></td>') +
        keys.map((k) => `<td>${WH.esc(r[k] ?? "")}</td>`).join("") + "</tr>";
    }
    html += "</tbody></table>";
    el.innerHTML = html;
  }

  async function refreshBalanced() {
    const data = await WH.get(api + "/balanced");
    renderBalanced(data);
    await WH.loadBalanceGate(document.getElementById("hair-gate"));
  }

  async function refresh() {
    const rows = await WH.get(api);
    renderCatalog(rows.items || []);
    const sum = await WH.get(api + "/summary");
    document.getElementById("summary-box").textContent = JSON.stringify(sum, null, 2);
    await refreshBalanced();
  }

  function bind() {
    WH.wireChrome();
    document.getElementById("btn-refresh").onclick = () => refresh().catch((e) => WH.flash(e, true));
    document.getElementById("btn-balanced-refresh").onclick = () => refreshBalanced().catch((e) => WH.flash(e, true));
    document.getElementById("action-form").onsubmit = async (e) => {
      e.preventDefault();
      try {
        const fd = new FormData(e.target);
        const body = {};
        fd.forEach((v, k) => { body[k] = v; });
        await WH.post(api, body);
        WH.flash(title + "已写入（注意：选配写入不等于平衡；须摆轮装校三片齐升正后才进已平衡集合）", false);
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
        WH.renderBalanceGate(document.getElementById("hair-gate"), out.balance_gate);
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
