/* 钟表游丝校准台 · 摆轮装校（watchhair-02 伯尔尼三片校正片齐套账册） */
(function () {
  const api = "/api/balances";
  const title = "摆轮装校";

  function gapCode(group, slot) { return `QP-${group}-P${slot}`; }

  async function loadHairOptions() {
    try {
      const rows = await WH.get("/api/hairs");
      const dl = document.getElementById("hair-datalist");
      if (!dl) return;
      dl.innerHTML = (rows.items || [])
        .map((h) => `<option value="${WH.esc(h.hair_no)}"></option>`).join("");
    } catch (_) { /* 游丝目录加载失败不阻断手填 */ }
  }

  function renderGroups(groups) {
    const el = document.getElementById("groups-table");
    if (!el) return;
    if (!groups || !groups.length) {
      el.innerHTML = '<p class="muted">暂无装校组；请在上方选中游丝点，录入三片校正片后落号。</p>';
      return;
    }
    let html = '<table><thead><tr>' +
      "<th>装校组码</th><th>游丝点</th><th>来源</th><th>状态/详情态</th><th>片数</th>" +
      "<th>缺片码（列表·详情·附页同码）</th><th>正式徽</th><th>操作</th>" +
      "</tr></thead><tbody>";
    for (const g of groups) {
      html += "<tr>" +
        `<td class="mono">${WH.esc(g.group_code)}</td>` +
        `<td class="mono">${WH.esc(g.hair_no)}</td>` +
        `<td><span class="chip src-voucher">${g.kind === "voucher" ? "独立凭证" : "装校主记录"}</span></td>` +
        `<td>${WH.esc(g.status || "")} / ${WH.esc(g.state || "")}</td>` +
        `<td>${g.piece_count}/3</td>` +
        `<td>${WH.gapChips(g.gap_codes)}</td>` +
        `<td>${WH.formalBadge(g)}</td>` +
        `<td class="row-actions"><button type="button" data-detail-group="${WH.esc(g.group_code)}">详情/明细</button></td>` +
      "</tr>";
    }
    html += "</tbody></table>";
    el.innerHTML = html;
    el.querySelectorAll("button[data-detail-group]").forEach((b) => {
      b.onclick = () => showDetailByGroup(b.dataset.detailGroup).catch((e) => WH.flash(e, true));
    });
  }

  function pieceRowHtml(slot, p, group) {
    if (p) {
      return `<tr><td><strong>P${slot}</strong></td>` +
        `<td class="mono">${WH.esc(p.piece_code)}</td>` +
        `<td>${WH.esc(p.spec || "")}</td>` +
        `<td>${p.weight_mg === null || p.weight_mg === undefined ? "" : WH.esc(p.weight_mg)}</td>` +
        `<td>${WH.esc(p.status || "在片")}</td></tr>`;
    }
    return `<tr><td><strong>P${slot}</strong></td>` +
      `<td class="miss mono">${WH.esc(gapCode(group, slot))}</td>` +
      '<td class="miss" colspan="3">校正片明细缺失：不得计入正式装校，等时侧不得读取本组</td></tr>';
  }

  function renderDetail(d) {
    const box = document.getElementById("detail-box");
    if (!box || !d) return;
    const isVoucher = d.kind === "voucher";
    let html = d.formal
      ? `<div class="detail-banner ok"><strong>正式装校</strong>　组码 <span class="mono">${WH.esc(d.group_code)}</span> · ` +
        `游丝点 <span class="mono">${WH.esc(d.hair_no)}</span> · 状态 ${WH.esc(d.status)} · 三片齐套同事务落库</div>`
      : `<div class="detail-banner"><strong>装校详情停在「可补片」</strong>　组码 <span class="mono">${WH.esc(d.group_code)}</span> · ` +
        `游丝点 <span class="mono">${WH.esc(d.hair_no)}</span> · ${isVoucher ? "凭证状态" : "主记录状态"}=${WH.esc(d.status)}<br/>` +
        `缺片码钉在此处：${WH.gapChips(d.gap_codes)}</div>`;

    html += `<p class="muted small">记录 id=${d.id} · amp_deg=${WH.esc(d.amp_deg ?? "")} · ` +
      `actor=${WH.esc(d.actor || "")} · 更新=${WH.esc(d.updated_at || "")} · 来源=${WH.esc(d.record_kind || d.kind || "")}` +
      (d.voucher_no ? ` · 凭证号=${WH.esc(d.voucher_no)}` : "") + "</p>";

    const bySlot = {};
    (d.pieces || []).forEach((p) => { bySlot[p.slot_no] = p; });
    html += '<h4>校正片明细（三片）</h4><table><thead><tr><th>片位</th><th>校正片码</th><th>规格</th><th>重量 mg</th><th>状态</th></tr></thead><tbody>' +
      [1, 2, 3].map((s) => pieceRowHtml(s, bySlot[s], d.group_code)).join("") +
      "</tbody></table>";

    if (isVoucher && d.status !== "已升正") {
      const miss = d.missing_slots && d.missing_slots.length ? d.missing_slots : [3];
      const s = miss[0];
      html += '<div class="inline-actions">' +
        `<input id="supplement-code" placeholder="补第 P${s} 片校正片码" value="CP-${WH.esc(d.group_code)}-P${s}" />` +
        `<button type="button" data-act="supplement" data-vid="${d.id}" data-slot="${s}">补第 ${s} 片</button>` +
        `<button type="button" data-act="promote" data-vid="${d.id}">三片齐 · 原子升正</button></div>` +
        '<p class="muted small">升正为原子事务：同笔写入装校主记录与三片校正片明细；升正后等时「齐片集合」与游丝「已平衡集合」才读到本组。</p>';
    } else if (d.formal) {
      html += '<p style="margin-top:8px"><span class="chip badge-formal">正式装校徽已生效 · 正式计数 +1</span></p>';
    }
    box.innerHTML = html;
  }

  async function showDetailByGroup(group) {
    const out = await WH.get(api + "/detail?group=" + encodeURIComponent(group));
    renderDetail(out.detail);
  }
  async function showDetailVoucher(vid) {
    const out = await WH.get(api + "/detail?voucher_id=" + encodeURIComponent(vid));
    renderDetail(out.detail);
  }

  async function refreshGroups() {
    const data = await WH.get(api + "/groups");
    renderGroups(data.groups || []);
    const sum = await WH.get(api + "/summary");
    document.getElementById("summary-box").textContent = JSON.stringify(sum, null, 2);
  }

  async function refreshAll() {
    await refreshGroups();
    await WH.loadBalanceGate(document.getElementById("balance-gate-box"));
  }

  function readFormPieces(form) {
    const fd = new FormData(form);
    return [1, 2, 3].map((s) => ({
      slot_no: s,
      piece_code: (fd.get(`piece_${s}_code`) || "").toString().trim(),
      spec: (fd.get(`piece_${s}_spec`) || "").toString().trim()
    })).filter((p) => p.piece_code);
  }

  function fillDemo(missingThird) {
    const tag = Math.floor(Math.random() * 9000 + 1000);
    const bal = `BAL-BERN-DEMO-${tag}`;
    const hair = `HAIR-BERN-DEMO-${tag}`;
    const form = document.getElementById("register-form");
    form.bal_no.value = bal;
    form.hair_no.value = hair;
    form.amp_deg.value = "12.5";
    form.note.value = missingThird ? "演练：缺第三片偷落号" : "伯尔尼齐套示例";
    [1, 2, 3].forEach((s) => {
      form[`piece_${s}_code`].value = (missingThird && s === 3) ? "" : `CP-${bal}-P${s}`;
      form[`piece_${s}_spec`].value = `第${s}校正片`;
    });
    document.querySelectorAll(".piece-cell").forEach((cell) => {
      cell.classList.toggle("missing", missingThird && cell.dataset.slot === "3");
    });
  }

  function bind() {
    WH.wireChrome();
    document.getElementById("btn-refresh").onclick = () => refreshAll().catch((e) => WH.flash(e, true));
    document.getElementById("btn-fill-demo").onclick = () => fillDemo(false);
    document.getElementById("btn-fill-missing").onclick = () => fillDemo(true);

    const form = document.getElementById("register-form");
    form.onsubmit = async (e) => {
      e.preventDefault();
      const submitter = e.submitter || form.querySelector('button[type="submit"]');
      const mode = submitter && submitter.dataset.mode ? submitter.dataset.mode : "register";
      const fd = new FormData(form);
      const body = {
        bal_no: (fd.get("bal_no") || "").toString().trim(),
        hair_no: (fd.get("hair_no") || "").toString().trim(),
        amp_deg: fd.get("amp_deg") || 0,
        note: (fd.get("note") || "").toString(),
        pieces: readFormPieces(form)
      };
      try {
        if (mode === "intent") {
          const r = await WH.post(api + "/vouchers", body);
          const codes = (r.voucher.gap_codes || []).join(",") || "无";
          WH.flash(`乙案：意图已沉审计账册并物化凭证 ${r.voucher.voucher_no}；缺片码 ${codes}`, false);
          await refreshAll();
          renderDetail(r.voucher);
        } else {
          const r = await WH.post(api + "/register", body);
          WH.flash(`甲案落号成功：${r.item.bal_no} 三片齐，主记录与明细同事务落库（正式计数 +1）`, false);
          form.reset();
          document.querySelectorAll(".piece-cell").forEach((c) => c.classList.remove("missing"));
          await refreshAll();
          renderDetail(r.item);
        }
      } catch (ex) {
        WH.flash(ex, true);
      }
    };

    document.getElementById("detail-box").addEventListener("click", async (e) => {
      const btn = e.target.closest("button[data-act]");
      if (!btn) return;
      const vid = btn.dataset.vid;
      try {
        if (btn.dataset.act === "supplement") {
          const slot = parseInt(btn.dataset.slot, 10);
          const code = (document.getElementById("supplement-code")?.value || "").trim();
          if (!code) throw new Error(`请填写第 ${slot} 片校正片码`);
          const r = await WH.post(`${api}/vouchers/${vid}/supplement`, { piece: { slot_no: slot, piece_code: code } });
          WH.flash(`已补第 ${slot} 片 ${code}`, false);
          await refreshAll();
          renderDetail(r.voucher);
        } else if (btn.dataset.act === "promote") {
          const r = await WH.post(`${api}/vouchers/${vid}/promote`, {});
          WH.flash("原子升正完成：装校主记录 + 三片校正片明细同事务落库", false);
          await refreshAll();
          renderDetail(r.item);
        }
      } catch (ex) { WH.flash(ex, true); }
    });

    document.getElementById("btn-cross").onclick = async () => {
      try {
        const ref = document.getElementById("cross-ref").value.trim();
        const out = await WH.get("/api/gate/snapshot?ref=" + encodeURIComponent(ref));
        document.getElementById("cross-out").textContent = JSON.stringify(out, null, 2);
        WH.renderReadiness(document.getElementById("readiness-box"), out.readiness);
        WH.renderBalanceGate(document.getElementById("balance-gate-box"), out.balance_gate);
      } catch (ex) { WH.flash(ex, true); }
    };
  }

  function start() {
    bind();
    setTimeout(async () => {
      try {
        await WH.boot(title);
        await loadHairOptions();
        await refreshAll();
      } catch (e) { WH.flash(e, true); }
    }, 50);
  }
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", start);
  else start();
})();
