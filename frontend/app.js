// QKD μ-Otimizador — front-end (JS puro + Chart.js + KaTeX)
const $ = (s, el = document) => el.querySelector(s);
const $$ = (s, el = document) => [...el.querySelectorAll(s)];
const form = $("#form");
let PRESETS = {}, FORMULAS = {}, chMu = null, chL = null, last = null;

// ---------- utilidades ----------
const fmt = (x, d = 4) => (x == null || !isFinite(x)) ? "—" : Number(x).toLocaleString("pt-BR", { maximumFractionDigits: d, minimumFractionDigits: Math.min(d, 2) });
const sci = (x, d = 3) => {
  if (x == null || !isFinite(x)) return "—";
  if (x === 0) return "0";
  const e = Math.floor(Math.log10(Math.abs(x))), m = x / 10 ** e;
  return (Math.abs(e) < 3) ? fmt(x, d + 1) : `${m.toFixed(d - 1).replace(".", ",")}×10<sup>${e}</sup>`;
};
const tex = (s, display = true) => { try { return katex.renderToString(s, { displayMode: display, throwOnError: false }); } catch { return s; } };
const css = (v) => getComputedStyle(document.documentElement).getPropertyValue(v).trim();
function toast(msg) { const t = $("#toast"); t.textContent = msg; t.hidden = false; clearTimeout(t._h); t._h = setTimeout(() => t.hidden = true, 3200); }

async function api(path, opts = {}) {
  let r;
  try {
    r = await fetch(path, { headers: { "Content-Type": "application/json" }, ...opts });
  } catch {
    throw new Error("Não foi possível conectar ao servidor. Ele está rodando?");
  }
  const body = await r.json().catch(() => ({}));
  if (!r.ok) {
    const e = new Error(body.erro || body.detail || `O servidor respondeu com erro ${r.status}.`);
    e.campos = body.campos || [];
    throw e;
  }
  return body;
}

// ---------- abas ----------
$$(".tab").forEach(b => b.addEventListener("click", () => {
  $$(".tab").forEach(x => x.classList.toggle("active", x === b));
  $$(".panel").forEach(p => p.classList.toggle("active", p.id === "tab-" + b.dataset.tab));
  if (b.dataset.tab === "hist") loadHist();
}));

// ---------- inicialização ----------
async function init() {
  try {
    await api("/api/saude");
    $("#health").textContent = "servidor online"; $("#health").className = "pill ok";
    [PRESETS, FORMULAS] = await Promise.all([api("/api/presets"), api("/api/formulas")]);
    const sel = $("#preset");
    sel.innerHTML = Object.entries(PRESETS).map(([k, v]) => `<option value="${k}">${v.label}</option>`).join("") + `<option value="">Personalizado</option>`;
    applyPreset("GYS");
    // Após F5: restaura o último cenário salvo no banco (SQLite), se existir
    const hist = await api("/api/simulacoes");
    if (hist.length) {
      const s = await api(`/api/simulacoes/${hist[0].id}`);
      fillForm(s);
      $("#restored").innerHTML = `Cenário restaurado do banco de dados: <b>#${s.id} · ${escapeHtml(s.nome)}</b> (salvo em ${new Date(s.criado_em).toLocaleString("pt-BR")}).`;
      $("#restored").hidden = false;
    }
    calc(false);
  } catch (e) {
    $("#health").textContent = "servidor offline"; $("#health").className = "pill err";
    showErr(e.message);
  }
}
function applyPreset(k) {
  const p = PRESETS[k];
  $("#presetRef").textContent = p ? "Fonte dos dados: " + p.ref : "Parâmetros definidos manualmente.";
  if (!p) return;
  for (const [n, v] of Object.entries(p.params)) form.elements[n].value = v;
  if (p.rep_rate_mhz) form.elements.rep_rate_mhz.value = p.rep_rate_mhz;
}
$("#preset").addEventListener("change", e => applyPreset(e.target.value));
$$(".params input").forEach(i => i.addEventListener("input", () => { $("#preset").value = ""; $("#presetRef").textContent = "Parâmetros definidos manualmente."; }));
$("#Lrange").addEventListener("input", e => $("#Lout").textContent = e.target.value);
$("#Lrange").addEventListener("change", () => calc(false));

// ---------- cálculo ----------
const ROTULOS = {
  L: "Distância da fibra", rep_rate_mhz: "Taxa de repetição do laser", eta_bob: "Eficiência do detector (η_Bob)",
  alpha: "Perda da fibra (α)", Y0: "Contagem escura (Y₀)", e_d: "Erro óptico (e_d)",
  f: "Ineficiência da correção (f)", q: "Fração de bases (q)",
};
function markBad(campos) {
  for (const n of Object.keys(ROTULOS)) form.elements[n].classList.toggle("bad", campos.includes(n));
  if (campos.some(n => !["L", "rep_rate_mhz"].includes(n))) $("details").open = true;
}
function readForm() {
  const f = form.elements, out = { nome: f.nome.value.trim() || "Simulação", preset: f.preset.value || null, salvar: f.salvar.checked };
  const bad = [];
  for (const n of Object.keys(ROTULOS)) {
    const raw = String(f[n].value).trim().replace(",", ".");
    const v = Number(raw);
    if (raw === "" || !isFinite(v)) bad.push(n); else out[n] = v;
  }
  markBad(bad);
  if (bad.length) {
    const e = new Error("Preencha com um número válido: " + bad.map(n => ROTULOS[n]).join(", ") + ".");
    e.campos = bad; throw e;
  }
  return out;
}
function showErr(msg) {
  const e = $("#formErr"); e.textContent = msg; e.hidden = !msg;
  if (msg) {
    const reco = $("#reco");
    reco.classList.remove("muted"); reco.classList.add("bad");
    reco.innerHTML = "<b>Não foi possível calcular.</b> Corrija o campo destacado em vermelho e clique em <b>Calcular μ ótimo</b> de novo. Os números abaixo são do último cálculo válido.";
  }
}

form.addEventListener("submit", e => { e.preventDefault(); calc(); });

async function calc(save = true) {
  showErr("");
  let body;
  try { body = readForm(); } catch (e) { return showErr(e.message); }
  if (!save) body.salvar = false;
  const btn = $("#btnCalc"); btn.disabled = true; btn.innerHTML = `<span class="spin"></span> Calculando…`;
  try {
    const r = await api("/api/otimizar", { method: "POST", body: JSON.stringify(body) });
    last = r; render(r);
    if (r.id) toast(`Simulação #${r.id} salva no banco de dados — continua aqui mesmo após atualizar a página`);
  } catch (e) { markBad(e.campos || []); showErr(e.message); }
  finally { btn.disabled = false; btn.textContent = "Calcular μ ótimo"; }
}

function render(r) {
  const o = r.otimo, ok = o.viavel;
  $("#k_mu").textContent = ok ? fmt(o.mu_star, 4) : "—";
  const kbps = o.taxa_kbps;
  if (kbps >= 1) { $("#k_rate").textContent = fmt(kbps, 2); $("#k_rate_u").textContent = "kbps"; }
  else { $("#k_rate").textContent = fmt(o.taxa_bps, 1); $("#k_rate_u").textContent = "bits/s"; }
  $("#k_R").innerHTML = ok ? sci(o.R_star) : "0";
  $("#k_L").textContent = fmt(r.L_max_km, 1);

  const L = r.entrada.L, meta = kbps >= 1;
  const reco = $("#reco");
  reco.classList.remove("muted");
  reco.classList.toggle("bad", !ok);
  reco.innerHTML = ok
    ? `<b>Recomendação:</b> configure o laser com <b>μ = ${fmt(o.mu_star, 3)}</b> fótons por pulso. Em ${fmt(L, 0)} km o enlace gera <b>${kbps >= 1 ? fmt(kbps, 2) + " kbps" : fmt(o.taxa_bps, 1) + " bits/s"}</b> de chave segura
       ${meta ? "— <b>atende</b> a meta de 1 kbps." : `— <b>abaixo</b> da meta de 1 kbps; aumente a taxa de repetição ou encurte o enlace.`}
       A margem até o limite físico é de <b>${fmt(r.L_max_km - L, 1)} km</b>.
       ${r.sensibilidade ? `Errar μ em 10% custa apenas ≈${fmt(r.sensibilidade.perda_pct_mu_10pct, 2)}% da taxa (o máximo é “achatado”).` : ""}`
    : `<b>Sem chave segura nesta configuração.</b> ${o.mensagem} O alcance máximo com estes equipamentos é <b>${fmt(r.L_max_km, 1)} km</b>.`;

  drawCharts(r);
  renderComo(r);
}

function drawCharts(r) {
  const acc = css("--accent"), acc2 = css("--accent-2"), grid = css("--border"), txt = css("--muted");
  Chart.defaults.color = txt; Chart.defaults.font.family = "Inter";
  const scale = (title, extra = {}) => ({ title: { display: true, text: title }, grid: { color: grid }, ...extra });

  const pts = r.curva_mu.mu.map((m, i) => ({ x: m, y: r.curva_mu.R[i] }));
  const opt = r.otimo.viavel ? [{ x: r.otimo.mu_star, y: r.otimo.R_star }] : [];
  chMu?.destroy();
  chMu = new Chart($("#chMu"), {
    type: "scatter",
    data: { datasets: [
      { label: "R(μ)", data: pts, showLine: true, pointRadius: 0, borderColor: acc, borderWidth: 2.2 },
      { label: "Ótimo μ*", data: opt, pointRadius: 7, pointBackgroundColor: acc2, pointBorderColor: "#fff", pointBorderWidth: 2 },
    ] },
    options: { animation: false, responsive: true, plugins: { tooltip: { callbacks: { label: c => `μ=${c.parsed.x.toFixed(4)}  R=${c.parsed.y.toExponential(3)}` } } },
      scales: { x: scale("μ (fótons por pulso)", { min: 0, max: 2 }), y: scale("R (bits por pulso)") } },
  });

  const RL = r.curva_L.L.map((x, i) => ({ x, y: r.curva_L.R_star[i] > 0 ? r.curva_L.R_star[i] : null }));
  const ML = r.curva_L.L.map((x, i) => ({ x, y: r.curva_L.R_star[i] > 0 ? r.curva_L.mu_star[i] : null }));
  chL?.destroy();
  chL = new Chart($("#chL"), {
    type: "scatter",
    data: { datasets: [
      { label: "R*(L) — taxa no ótimo", data: RL, showLine: true, pointRadius: 0, borderColor: acc, borderWidth: 2.2, yAxisID: "y" },
      { label: "μ*(L)", data: ML, showLine: true, pointRadius: 0, borderColor: acc2, borderDash: [5, 4], borderWidth: 2, yAxisID: "y2" },
      { label: "Distância escolhida", data: [{ x: r.entrada.L, y: r.otimo.viavel ? r.otimo.R_star : null }], pointRadius: 6, pointBackgroundColor: acc, yAxisID: "y" },
    ] },
    options: { animation: false, responsive: true, spanGaps: false,
      scales: { x: scale("Distância L (km)"), y: scale("R* (bits por pulso, escala log)", { type: "logarithmic" }),
        y2: scale("μ*", { position: "right", min: 0, max: 1.2, grid: { drawOnChartArea: false } }) } },
  });
}

// ---------- "Como a solução foi escolhida" ----------
function renderComo(r) {
  const o = r.otimo, s = r.simplificado, sens = r.sensibilidade, F = FORMULAS, p = r.entrada;
  const it = o.iteracoes.map(i => `<tr><td>${i.k}</td><td class="num">${i.mu.toFixed(10)}</td><td class="num">${i.dR.toExponential(3)}</td><td>${i.passo}</td></tr>`).join("");
  const fr = o.fronteiras || {};
  const step = (n, title, html) => `<div class="step"><div class="n">${n}</div><div><h3>${title}</h3>${html}</div></div>`;
  $("#como").innerHTML = `
    <h2>Como a solução foi escolhida</h2>
    <p>Cenário: <b>${p.nome}</b> — L = ${fmt(p.L, 1)} km, η<sub>Bob</sub> = ${p.eta_bob}, α = ${p.alpha} dB/km, Y<sub>0</sub> = ${p.Y0}, e<sub>d</sub> = ${p.e_d}, f = ${p.f}.</p>
    ${step(1, "Variável de decisão e função objetivo", `
      <p>Decidimos <b>μ</b>, o número médio de fótons por pulso. O número de fótons segue Poisson, então a fração de pulsos com exatamente 1 fóton (os únicos totalmente seguros) é μe<sup>−μ</sup>. A taxa de chave segura (Ma et al., 2005) é:</p>
      <div class="eq">${tex(F.R)}</div>
      <div class="eq">${tex(F.eta + "\\qquad " + F.Q_mu)}</div>
      <div class="eq">${tex(F.E_mu + "\\qquad " + F.Y1e1)}</div>
      <p><b>Domínio:</b> μ ∈ (0, 2]. Fora dele a fração multi-fóton domina e R″ deixa de ser negativa.</p>`)}
    ${step(2, "Derivada e ponto crítico", `
      <p>O SymPy calcula R′(μ) e R″(μ) simbolicamente. Varrendo o sinal de R′ em 400 pontos, ele troca de + para − no intervalo
      <b>[${o.intervalo_inicial ? o.intervalo_inicial.map(x => x.toFixed(4)).join(", ") : "—"}]</b>; pelo Teorema do Valor Intermediário existe μ* com R′(μ*) = 0 ali.
      Como a equação é transcendental, usamos o <b>método de Newton</b> (protegido por bissecção):</p>
      <div class="eq">${tex(F.newton)}</div>
      <div class="tablewrap"><table><tr><th>k</th><th>μ<sub>k</sub></th><th>R′(μ<sub>k</sub>)</th><th>passo</th></tr>${it}</table></div>`)}
    ${step(3, "Teste da segunda derivada", `
      <div class="eq">${tex(`R''(\\mu^*) = ${o.d2R_star.toExponential(3).replace("e", "\\times 10^{") + "}"} ${o.d2R_star < 0 ? "< 0" : "\\ge 0"}`)}</div>
      <p>${o.d2R_star < 0 ? "A concavidade é para baixo: μ* é <b>máximo local</b>." : "Não é máximo local."}</p>`)}
    ${step(4, "Comparação com as fronteiras do domínio", `
      <div class="tablewrap"><table>
        <tr><th>ponto</th><th>μ</th><th>R(μ)</th></tr>
        <tr><td>fronteira inferior</td><td class="num">${sci(fr.mu_min)}</td><td class="num">${sci(fr.R_mu_min)}</td></tr>
        <tr><td><b>ponto crítico</b></td><td class="num"><b>${fmt(o.mu_star, 6)}</b></td><td class="num"><b>${sci(o.R_star)}</b></td></tr>
        <tr><td>fronteira superior</td><td class="num">${fmt(fr.mu_max, 2)}</td><td class="num">${sci(fr.R_mu_max)}</td></tr>
      </table></div>
      <p>O ponto crítico supera ambas as fronteiras, logo é o <b>máximo global</b> em (0, 2].</p>`)}
    ${step(5, "Conferência com solução de referência (força bruta)", `
      <p>Avaliando R em 200 001 pontos sem usar derivadas: μ*<sub>grade</sub> = ${fmt(r.referencia_grade.mu_star, 6)}. Diferença para Newton: <b>${r.referencia_grade.diferenca_mu.toExponential(2)}</b>.</p>`)}
    ${step(6, "Versão de Cálculo 1 com solução fechada", s.existe ? `
      <p>Para curtas distâncias (Y<sub>0</sub> ≈ 0, ημ ≪ 1) o modelo vira:</p>
      <div class="eq">${tex(F.R_simp)}</div><div class="eq">${tex(F.dR_simp)}</div><div class="eq">${tex(F.d2R_simp)}</div>
      <p>Com A = ${fmt(s.A, 4)} e B = ${fmt(s.B, 4)}, R′ = 0 ⇔ A e<sup>−μ</sup>(1−μ) = B, cuja solução usa a função W de Lambert:</p>
      <div class="eq">${tex(F.mu_star_simp + ` = ${s.mu_star.toFixed(4)}`)}</div>
      <p>Diferença para o modelo completo: ${fmt(100 * Math.abs(s.mu_star - o.mu_star) / o.mu_star, 2)}%. Como R″ = qηAe<sup>−μ</sup>(μ−2) &lt; 0 para μ &lt; 2, é máximo.</p>` :
      `<p>B ≥ A: o erro do detector é alto demais e nem o modelo simplificado tem máximo positivo.</p>`)}
    ${sens ? step(7, "Sensibilidade (derivação implícita)", `
      <div class="eq">${tex(F.implicit)}</div>
      <ul>
        <li>dμ*/dL = <b>${sens.dmu_dL.toExponential(3)}</b> por km: μ* quase não muda com a distância.</li>
        <li>dμ*/de<sub>d</sub> = <b>${fmt(sens.dmu_ded, 3)}</b>: +1 ponto percentual de erro óptico reduz μ* em ≈${fmt(Math.abs(sens.dmu_ded) * 0.01, 4)}.</li>
        <li>dR*/dL = ${sens.dRstar_dL.toExponential(3)} (≈${fmt(sens.dRstar_dL_relativo_pct, 2)}% por km): cada km a mais custa ≈${fmt(Math.abs(sens.dRstar_dL_relativo_pct), 1)}% da taxa (≈ α·ln10/10).</li>
        <li>Errar μ em ±10% reduz R em só ≈${fmt(sens.perda_pct_mu_10pct, 2)}% (aproximação de Taylor de 2ª ordem).</li>
      </ul>`) : ""}
    <div class="verdict ${o.viavel ? "" : "bad"}">${o.viavel
      ? `Conclusão: μ* = ${fmt(o.mu_star, 4)} satisfaz R′(μ*) = 0, R″(μ*) &lt; 0 e R(μ*) &gt; R(fronteiras), portanto é a intensidade que maximiza a taxa de chave segura.`
      : `Conclusão: ${o.mensagem}`}</div>`;
}

// ---------- testes ----------
$("#btnTest").addEventListener("click", async () => {
  const btn = $("#btnTest"); btn.disabled = true; btn.innerHTML = `<span class="spin"></span> Rodando…`;
  $("#testList").innerHTML = ""; $("#testSummary").innerHTML = "";
  try {
    const r = await api("/api/selftest");
    const all = r.passaram === r.total;
    $("#testSummary").innerHTML = `<div class="alert ${all ? "ok" : "err"}"><b>${r.passaram}/${r.total} testes passaram</b> em ${fmt(r.ms / 1000, 2)} s ${all ? "— sistema verificado ✓" : "— verifique os itens em vermelho"}</div>`;
    $("#testList").innerHTML = r.testes.map(t => `<li class="${t.passou ? "pass" : "fail"}"><div class="ico">${t.passou ? "✓" : "✕"}</div>
      <div><b>${t.nome}</b><div class="muted" style="font-size:.85rem">${t.descricao}</div><div class="d">${t.detalhe}</div></div><div class="ms">${t.ms} ms</div></li>`).join("");
  } catch (e) { $("#testSummary").innerHTML = `<div class="alert err">${e.message}</div>`; }
  finally { btn.disabled = false; btn.textContent = "Rodar todos os testes"; }
});

$("#btnVal").addEventListener("click", async () => {
  const btn = $("#btnVal"); btn.disabled = true;
  const rows = [];
  try {
    for (const [k, p] of Object.entries(PRESETS)) for (const L of [0, 25, 50, 75, 100]) {
      const r = await api("/api/otimizar", { method: "POST", body: JSON.stringify({ ...p.params, L, nome: `validação ${k}`, salvar: false }) });
      rows.push({ k, L, r });
    }
    $("#valTable").innerHTML = `<tr><th>dados</th><th>L (km)</th><th>μ* Newton</th><th>μ* força bruta</th><th>μ* Lambert W</th><th>R* (bits/pulso)</th><th>R″(μ*)</th><th>L<sub>max</sub></th></tr>` +
      rows.map(({ k, L, r }) => `<tr><td>${k}</td><td class="num">${L}</td><td class="num">${fmt(r.otimo.mu_star, 4)}</td><td class="num">${fmt(r.referencia_grade.mu_star, 4)}</td>
        <td class="num">${fmt(r.simplificado.mu_star, 4)}</td><td class="num">${sci(r.otimo.R_star)}</td><td class="num">${sci(r.otimo.d2R_star)}</td><td class="num">${fmt(r.L_max_km, 1)}</td></tr>`).join("");
  } catch (e) { toast(e.message); }
  finally { btn.disabled = false; }
});

// ---------- histórico ----------
async function loadHist() {
  try {
    const rows = await api("/api/simulacoes");
    $("#histMsg").innerHTML = rows.length ? "" : `<p class="muted">Nenhuma simulação salva ainda.</p>`;
    $("#histTable").innerHTML = rows.length ? `<tr><th>#</th><th>quando</th><th>nome</th><th>dados</th><th>L (km)</th><th>μ*</th><th>taxa</th><th>L<sub>max</sub></th><th>status</th><th></th></tr>` +
      rows.map(s => `<tr class="click" data-id="${s.id}"><td>${s.id}</td><td>${new Date(s.criado_em).toLocaleString("pt-BR")}</td><td>${escapeHtml(s.nome)}</td><td>${s.preset || "pers."}</td>
        <td class="num">${fmt(s.L_km, 1)}</td><td class="num">${fmt(s.mu_otimo, 4)}</td><td class="num">${fmt(s.taxa_kbps, 2)} kbps</td><td class="num">${fmt(s.L_max_km, 1)}</td>
        <td><span class="tag ${s.viavel ? "ok" : "err"}">${s.viavel ? "viável" : "inviável"}</span></td><td><button class="link" data-del="${s.id}">apagar</button></td></tr>`).join("") : "";
  } catch (e) { $("#histMsg").innerHTML = `<div class="alert err">${e.message}</div>`; }
}
const escapeHtml = s => String(s).replace(/[&<>"]/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
$("#histTable").addEventListener("click", async e => {
  const del = e.target.closest("[data-del]");
  if (del) {
    e.stopPropagation();
    if (!confirm(`Apagar a simulação #${del.dataset.del}?`)) return;
    try { await api(`/api/simulacoes/${del.dataset.del}`, { method: "DELETE" }); toast("Simulação apagada"); loadHist(); } catch (err) { toast(err.message); }
    return;
  }
  const tr = e.target.closest("tr[data-id]"); if (!tr) return;
  try {
    const s = await api(`/api/simulacoes/${tr.dataset.id}`);
    fillForm(s);
    $("#restored").innerHTML = `Cenário carregado do histórico: <b>#${s.id} · ${escapeHtml(s.nome)}</b>.`;
    $("#restored").hidden = false;
    $$(".tab")[0].click(); calc(false);
  } catch (err) { toast(err.message); }
});
function fillForm(s) {
  const f = form.elements;
  f.nome.value = s.nome;
  f.preset.value = PRESETS[s.preset] ? s.preset : "";
  $("#presetRef").textContent = PRESETS[s.preset] ? "Fonte dos dados: " + PRESETS[s.preset].ref : "Parâmetros definidos manualmente.";
  for (const [n, k] of [["L", "L_km"], ["eta_bob", "eta_bob"], ["alpha", "alpha"], ["Y0", "Y0"], ["e_d", "e_d"], ["f", "f"], ["q", "q"], ["rep_rate_mhz", "rep_rate_mhz"]]) f[n].value = s[k];
  $("#Lout").textContent = s.L_km;
  markBad([]);
}
$("#imp").addEventListener("change", async e => {
  const file = e.target.files[0]; if (!file) return;
  try {
    const texto = await file.text();
    let r;
    if (file.name.toLowerCase().endsWith(".csv")) {
      r = await api("/api/importar-csv", { method: "POST", headers: { "Content-Type": "text/csv" }, body: texto });
    } else {
      let data;
      try { data = JSON.parse(texto); } catch { throw new Error("o arquivo não é um JSON válido. Use um arquivo exportado pelo próprio sistema (.json ou .csv)."); }
      if (!Array.isArray(data)) throw new Error("o arquivo deve conter uma lista de simulações, como a gerada por “Exportar JSON”.");
      r = await api("/api/importar", { method: "POST", body: JSON.stringify(data) });
    }
    const erros = r.erros.length ? `<br>${r.erros.length} linha(s) ignorada(s):<br>• ${r.erros.map(escapeHtml).join("<br>• ")}` : "";
    await loadHist();
    $("#histMsg").innerHTML = `<div class="alert ${r.importados ? "ok" : "err"}"><b>${r.importados} simulação(ões) importada(s)</b> de ${escapeHtml(file.name)}.${erros}</div>`;
  } catch (err) { $("#histMsg").innerHTML = `<div class="alert err">Falha na importação: ${escapeHtml(err.message)}</div>`; }
  e.target.value = "";
});

init();
