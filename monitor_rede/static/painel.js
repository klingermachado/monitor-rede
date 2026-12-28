const $ = s => document.querySelector(s), $$ = s => [...document.querySelectorAll(s)];
const esc = s => String(s ?? "").replace(/[&<>"']/g, c => ({"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"}[c]));
const css = v => getComputedStyle(document.documentElement).getPropertyValue(v).trim();
const SEV = {critica: "Crítico", alta: "Alto", media: "Médio", baixa: "Baixo"};
const demo = document.body.dataset.demo === "1";
let estado = null, escolhido = null, aba = "aparelhos", listaAlertas = "abertos", dias = 7, fichaAberta = null;

const nf = (n, c = 0) => n.toLocaleString("pt-BR", {minimumFractionDigits: c, maximumFractionDigits: c});
const taxa = b => { b *= 8; return b < 1e3 ? nf(b) + " bps" : b < 1e6 ? nf(b / 1e3) + " kbps" : b < 1e9 ? nf(b / 1e6, b < 1e7 ? 1 : 0) + " Mbps" : nf(b / 1e9, 2) + " Gbps"; };
const bytes = n => n < 1e3 ? n + " B" : n < 1e6 ? nf(n / 1e3) + " kB" : n < 1e9 ? nf(n / 1e6, 1) + " MB" : nf(n / 1e9, 2) + " GB";
const plural = (n, um, varios) => `${nf(n)} ${n === 1 ? um : varios}`;
const duracao = s => { s = Math.max(0, Math.floor(s)); return s < 60 ? s + " s" : s < 3600 ? Math.floor(s / 60) + " min" : Math.floor(s / 3600) + " h " + String(Math.floor(s % 3600 / 60)).padStart(2, "0") + " min"; };
const data = t => new Date(t * 1000).toLocaleString("pt-BR", {day: "2-digit", month: "2-digit", hour: "2-digit", minute: "2-digit"});
const quando = t => { const s = Date.now() / 1000 - t; return s < 60 ? "agora" : s < 86400 ? "há " + duracao(s) : data(t); };

async function api(rota, metodo = "GET", corpo) {
  const op = {method: metodo, headers: {}};
  if (metodo !== "GET") { op.headers = {"X-Monitor": "1", "Content-Type": "application/json"}; op.body = JSON.stringify(corpo || {}); }
  const r = await fetch(rota, op);
  if (r.status === 401) { location.reload(); throw new Error("Entre de novo para continuar."); }
  const j = await r.json();
  if (!r.ok) throw new Error(j.erro || "Não foi possível concluir.");
  return j;
}
let sumir;
function avisar(texto) { const a = $("#aviso"); a.textContent = texto; a.classList.add("visivel"); clearTimeout(sumir); sumir = setTimeout(() => a.classList.remove("visivel"), 4000); }
async function tentar(f, ok) { try { const r = await f(); if (ok) avisar(ok); return r ?? true; } catch (e) { avisar(e.message); return null; } }
const rotaDe = id => "/api/dispositivos/" + encodeURIComponent(id);

function tela(canvas) {
  const w = canvas.clientWidth, h = canvas.clientHeight, dpr = devicePixelRatio || 1;
  if (!w || !h) return null;
  canvas.width = w * dpr; canvas.height = h * dpr;
  const g = canvas.getContext("2d"); g.scale(dpr, dpr);
  return {g, w, h};
}
function espelho(canvas, hist, pontos, rotulo) {
  const t = tela(canvas); if (!t) return;
  const {g, w, h} = t, meio = h / 2, v = hist.slice(-pontos), pico = Math.max(125, ...v.map(p => Math.max(...p)));
  let max = 125; while (max < pico) max *= max.toString()[0] === "2" ? 2.5 : 2;
  const dx = w / (pontos - 1), x0 = w - (v.length - 1) * dx;
  [[0, -1, "--baixa"], [1, 1, "--sobe"]].forEach(([i, lado, cor]) => {
    if (!v.length) return;
    const y = p => meio + lado * (p[i] / max) * (meio - 6);
    g.beginPath(); g.moveTo(x0, meio); v.forEach((p, k) => g.lineTo(x0 + k * dx, y(p))); g.lineTo(w, meio); g.closePath();
    g.fillStyle = css(cor) + "44"; g.fill();
    g.beginPath(); v.forEach((p, k) => g.lineTo(x0 + k * dx, y(p))); g.strokeStyle = css(cor); g.lineWidth = 1.5; g.stroke();
  });
  g.strokeStyle = css("--linha"); g.beginPath(); g.moveTo(0, meio); g.lineTo(w, meio); g.stroke();
  if (rotulo) { g.fillStyle = css("--fraco"); g.font = "12px system-ui"; g.fillText("escala " + taxa(max), 2, 12); g.textAlign = "right"; g.fillText("últimos 2 min", w - 2, h - 4); }
}

function frase(e) {
  const on = e.dispositivos.filter(d => d.online).length, i = e.internet, graves = e.alertas.abertos.filter(a => a.sev === "critica" || a.sev === "alta").length;
  const net = i.situacao === "fora" ? "A internet está fora do ar." : i.situacao === "verificando" ? "Medindo a internet." :
    i.falhas_pct > 10 ? "A internet está instável." : i.media > 150 ? "A internet está lenta para responder." : "A internet está boa.";
  $("#frase").textContent = `${net} ${plural(on, "aparelho conectado", "aparelhos conectados")}.`;
  const partes = [];
  if (i.situacao === "fora") partes.push(`Fora há ${duracao(e.agora - i.desde)}, origem provável: ${i.origem.toLowerCase()}.`);
  else if (i.media != null) partes.push(`Resposta em ${nf(i.media)} ms.`);
  partes.push(graves ? `${plural(graves, "alerta importante", "alertas importantes")} para ver.` : "Nenhum alerta importante.");
  $("#fraseSub").textContent = partes.join(" ");
}

function nota(e) {
  const n = $("#notaVisao");
  const alheio = e.dispositivos.some(d => !d.este_pc && !d.roteador && d.down_hoje + d.up_hoje > 0);
  n.hidden = demo || alheio || e.agora - e.inicio < 60;
  if (n.hidden) return;
  $("#notaTitulo").textContent = "Por enquanto, o consumo aparece só neste computador";
  $("#notaTexto").textContent = (e.captura === "ligada" ? "" : "O monitor está no modo básico, sem ler o tráfego da placa. ") +
    "A lista de aparelhos e a medição da internet funcionam sem mais nada. Para ver o consumo dos outros computadores, instale o agente neles pela seção Computadores. Celulares, TVs e impressoras só aparecem com uma porta espelhada no switch.";
}

function filtrar(ds) {
  const q = $("#busca").value.trim().toLowerCase(), ip = d => d.ip.split(".").reduce((a, b) => a * 256 + +b, 0);
  const soma = (d, s) => d["down" + s] + d["up" + s];
  return ds.filter(d => (d.online || $("#ausentes").checked) && (!q || [d.nome, d.nome_original, d.ip, d.mac, d.fabricante, d.tipo].join(" ").toLowerCase().includes(q)))
    .sort({agora: (a, b) => soma(b, "") - soma(a, "") || a.nome.localeCompare(b.nome), hoje: (a, b) => soma(b, "_hoje") - soma(a, "_hoje") || a.nome.localeCompare(b.nome, "pt-BR"), nome: (a, b) => a.nome.localeCompare(b.nome, "pt-BR"), ip: (a, b) => ip(a) - ip(b), novo: (a, b) => b.primeiro - a.primeiro}[$("#ordem").value]);
}

function desenharLista() {
  const e = estado, foco = document.activeElement?.dataset?.id, l = filtrar(e.dispositivos);
  $("#lista").innerHTML = l.length ? `<div class="linha cab" aria-hidden="true"><span>Aparelho</span><span>IP</span><span class="dir">Download</span><span class="dir">Upload</span><span class="dir">Hoje</span></div>` + l.map(d => {
    const etq = (d.roteador && d.nome !== "Roteador" ? '<span class="etq">roteador</span>' : "") + (d.este_pc ? '<span class="etq">este computador</span>' : "") + (d.fora ? '<span class="etq">fora da rede</span>' : "") +
      (d.vigiar ? '<span class="etq">vigiado</span>' : "") + (d.alertas ? `<span class="etq grave s-${d.alertas.pior}">${plural(d.alertas.qtd, "alerta", "alertas")}</span>` : "");
    return `<button class="linha ${d.online ? "" : "fora-do-ar"} ${d.id === escolhido ? "sel" : ""}" data-id="${esc(d.id)}"><span class="quem"><i class="ponto"></i><div><strong>${esc(d.nome)}</strong>${etq}<div class="sub">${esc(d.tipo)}${d.online ? "" : ", visto " + quando(d.ultimo)}</div></div></span>
      <span class="ip num">${esc(d.fora ? d.ip_externo : d.ip)}</span><span class="dir num baixa">${d.down ? taxa(d.down) : "–"}</span><span class="dir num sobe">${d.up ? taxa(d.up) : "–"}</span><span class="hoje dir num">${d.down_hoje + d.up_hoje ? bytes(d.down_hoje + d.up_hoje) : "–"}</span></button>`;
  }).join("") : `<p class="vazio">${e.dispositivos.length ? "Nenhum aparelho corresponde à busca." : "Procurando aparelhos. A primeira busca leva até 1 minuto."}</p>`;
  if (foco) $$("#lista [data-id]").find(b => b.dataset.id === foco)?.focus({preventScroll: true});
}

async function ficha(id, focar) {
  escolhido = id;
  const d = await tentar(() => api(rotaDe(id)));
  if (!d || escolhido !== id) return;
  fichaAberta = d;
  const p = $("#ficha"); p.hidden = false; $("#duas").classList.add("aberta");
  const total = d.dias.reduce((s, x) => [s[0] + x.down, s[1] + x.up], [0, 0]), tipos = $("#tipos").innerHTML;
  p.innerHTML = `<div class="cabeca"><div><h2>${esc(d.nome)}</h2><div class="sub">${esc(d.tipo)}, ${d.online ? "conectado" : "visto " + quando(d.ultimo)}</div></div><button class="bot" id="fecharFicha">Fechar</button></div>
    <div class="mini"><canvas id="mini"></canvas></div>
    <dl><dt>Agora</dt><dd class="num"><span class="baixa" id="fDown">${taxa(d.down)}</span> de download, <span class="sobe" id="fUp">${taxa(d.up)}</span> de upload</dd>
    <dt>Últimos dias</dt><dd class="num">${bytes(total[0])} de download, ${bytes(total[1])} de upload</dd>
    <dt>IP</dt><dd class="num">${esc(d.fora ? d.ip_externo + " (fora da rede)" : d.ip || "–")}</dd><dt>MAC</dt><dd class="num">${esc(d.mac)}${d.mac_aleatorio ? " (aleatório)" : ""}</dd>
    <dt>Fabricante</dt><dd>${esc(d.fabricante || "não identificado")}</dd>${d.nome_original ? `<dt>Nome na rede</dt><dd>${esc(d.nome_original)}</dd>` : ""}${d.usuarios ? `<dt>Usuário</dt><dd>${esc(d.usuarios)}</dd>` : ""}<dt>Primeira vez</dt><dd>${data(d.primeiro)}</dd></dl>
    <form class="ajuste" id="formFicha"><label>Seu nome para ele<input name="apelido" maxlength="60" value="${esc(d.apelido)}" placeholder="TV da sala, Caixa 1"></label>
    <label>Tipo<select name="tipo"><option value="">Automático</option>${tipos}</select></label>
    <label class="caixa"><input type="checkbox" name="confiavel" ${d.confiavel ? "checked" : ""}> Eu conheço este aparelho</label>
    <label class="caixa"><input type="checkbox" name="vigiar" ${d.vigiar ? "checked" : ""}> Avisar quando ele sair da rede</label>
    <div class="botoes"><button class="principal">Salvar</button><button type="button" class="bot apagar" id="esquecer">Esquecer aparelho</button></div></form>
    ${d.programas.length ? `<h3>Programas usando a internet</h3>${d.programas.map(x => `<div class="item"><span>${esc(x.app)}</span><span class="num">${plural(x.conexoes, "conexão", "conexões")}</span>${x.destinos.length ? `<span class="sub">${esc(x.destinos.join(", "))}</span>` : ""}</div>`).join("")}` : ""}
    ${d.trafego_sites.length ? `<h3>Para onde vai o tráfego</h3>${d.trafego_sites.map(s => `<div class="item"><span>${esc(s.site)}</span><span class="num">${bytes(s.bytes)}</span></div>`).join("")}` : ""}
    ${d.sites.length ? `<h3>Sites mais acessados</h3>${d.sites.map(s => `<div class="item"><span>${esc(s.site)}${s.categoria ? `<span class="etq">${esc(s.categoria)}</span>` : ""}</span><span class="num">${nf(s.acessos)}</span></div>`).join("")}` : ""}
    ${d.recentes.length ? `<details><summary>Últimos acessos</summary>${d.recentes.map(r => `<div class="item"><span>${esc(r.endereco)}</span><span class="sub">${data(r.ts)}</span></div>`).join("")}</details>` : ""}`;
  $("#formFicha").tipo.value = d.tipo_manual;
  espelho($("#mini"), d.hist, 60);
  desenharLista();
  if (focar) { p.focus({preventScroll: true}); if (innerWidth < 1000) p.scrollIntoView({block: "start"}); }
}
function fecharFicha() { const id = escolhido; escolhido = fichaAberta = null; $("#ficha").hidden = true; $("#duas").classList.remove("aberta"); desenharLista(); $$("#lista [data-id]").find(b => b.dataset.id === id)?.focus(); }

function desenharAlertas() {
  const a = estado.alertas, l = a[listaAlertas];
  $("#aprendendo").hidden = !a.aprendendo;
  const html = l.length ? l.map(x => `<article class="alerta s-${x.sev}"><span class="gravidade">${SEV[x.sev]}</span><div><strong>${esc(x.titulo)}</strong><div class="sub">${esc(x.nome)}, ${quando(x.ultimo)}${x.contagem > 1 ? `, ${nf(x.contagem)} vezes` : ""}${x.status === "aberto" ? "" : ", " + x.status}</div><p>${esc(x.detalhe)}</p><p><b>O que fazer:</b> ${esc(x.recomendacao)}</p></div>
    <div class="botoes">${x.status === "aberto" ? `<button class="bot" data-acao="resolver" data-al="${x.id}">Resolvido</button>${x.permitivel ? `<button class="bot" data-acao="permitir" data-al="${x.id}">Permitir</button>` : ""}` : `<button class="bot" data-acao="reabrir" data-al="${x.id}">Reabrir</button>`}</div></article>`).join("")
    : `<p class="vazio">${listaAlertas === "abertos" ? "Nenhum alerta aberto. O monitor continua de olho." : "Nada resolvido ainda."}</p>`;
  const caixa = $("#listaAlertas");
  if (caixa.dataset.html !== html) { const f = document.activeElement?.dataset, k = f?.al && f.al + f.acao; caixa.innerHTML = html; caixa.dataset.html = html; if (k) $$("#listaAlertas button").find(b => b.dataset.al + b.dataset.acao === k)?.focus(); }
}

async function desenharInternet() {
  const d = await tentar(() => api("/api/internet?dias=" + dias)); if (!d) return;
  $("#linkRelatorio").href = "/relatorio?dias=" + dias;
  $("#conteudoInternet").innerHTML = `<div class="numeros"><div><b class="num">${d.disponibilidade == null ? "–" : nf(d.disponibilidade, 2) + "%"}</b><span>do tempo no ar</span></div><div><b class="num">${d.quedas.length}</b><span>${d.quedas.length === 1 ? "queda" : "quedas"}</span></div><div><b class="num">${duracao(d.fora)}</b><span>fora do ar</span></div><div><b class="num">${d.latencia == null ? "–" : nf(d.latencia) + " ms"}</b><span>resposta média</span></div></div>
    <div class="quadro"><h3>Tempo de resposta por hora</h3><p class="sub">Quanto menor, melhor. Horas em vermelho tiveram falhas de conexão.</p><div class="horas"><canvas id="horas" role="img" aria-label="Tempo de resposta por hora"></canvas></div></div>
    <div class="quadro"><h3>Quedas</h3>${d.quedas.length ? d.quedas.slice(0, 50).map(q => `<div class="item"><span>${data(q.inicio)}</span><span class="num">${duracao(q.fim - q.inicio)}</span><span class="sub">Origem provável: ${esc(q.origem.toLowerCase())}</span></div>`).join("") : '<p class="sub">Nenhuma queda registrada no período.</p>'}</div>
    <p class="sub">A medição usa conexões curtas a três servidores públicos e gasta pouco tráfego. Com o computador desligado, não há medição (${duracao(d.medido)} medidos no período).</p>`;
  barras($("#horas"), d.horas);
}
function barras(canvas, horas) {
  const t = tela(canvas); if (!t || !horas.length) return;
  const {g, w, h} = t, fim = horas.at(-1).hora, n = dias * 24, larg = w / n, max = Math.max(50, ...horas.map(x => x.latencia || 0));
  horas.forEach(x => { const ruim = x.falhas / x.testes > .02, alt = Math.max(2, (x.latencia || max) / max * (h - 22)), px = w - (fim - x.hora) / 3600 * larg - larg; g.fillStyle = css(ruim ? "--perigo" : "--baixa"); g.fillRect(px, h - 4 - alt, Math.max(1, larg - 1), alt); });
  g.fillStyle = css("--fraco"); g.font = "12px system-ui"; g.fillText(`escala de ${nf(max)} ms`, 2, 12);
}

async function desenharAgentes() {
  const d = await tentar(() => api("/api/agentes")); if (!d) return;
  const lista = d.agentes.length ? `<div class="quadro">${d.agentes.map(a => `<div class="item"><span><strong>${esc(a.nome)}</strong> <span class="etq">${a.online ? "enviando" : a.ultimo ? "visto " + quando(a.ultimo) : "aguardando instalação"}</span></span><button class="bot apagar" data-remover="${esc(a.id)}">Remover</button></div>`).join("")}</div>` : "";
  $("#conteudoAgentes").innerHTML = lista + (d.acesso_rede || demo ? `<div class="quadro"><h3>Adicionar um computador</h3><form class="lado ajuste" id="formAgente"><label>Nome do computador<input name="nome" maxlength="60" placeholder="Caixa, Financeiro" required></label><button class="principal">Gerar arquivo</button></form>
    <ol><li>Baixe o <code>AgenteRede-windows.zip</code> na página de versões do projeto e extraia.</li><li>Coloque nessa pasta o arquivo <code>agente.json</code> gerado aqui. Cada computador precisa do seu.</li><li>No computador, clique com o botão direito em <code>INSTALAR.bat</code> e escolha Executar como administrador.</li></ol><p class="sub">O arquivo contém uma chave. Apague a cópia depois de instalar.</p></div>`
    : `<div class="quadro"><h3>Ligue o acesso pela rede</h3><p>Os agentes precisam alcançar este computador. A ligação usa HTTPS e cada computador recebe uma chave própria.</p><div class="botoes"><button class="principal" id="ligarRede">Ligar acesso pela rede</button></div></div>`);
}

async function desenharAjustes() {
  const c = await tentar(() => api("/api/ajustes")); if (!c) return;
  const marca = (n, t, s) => `<label class="caixa"><input type="checkbox" name="${n}" ${c[n] ? "checked" : ""}> <span>${t}${s ? `<br><span class="sub">${s}</span>` : ""}</span></label>`;
  $("#conteudoAjustes").innerHTML = `<div class="barra"><h2>Ajustes</h2></div>
  <form class="quadro ajuste" data-ajuste><h3>Rede</h3><div class="lado"><label>Nome da rede<input name="nome_rede" maxlength="40" value="${esc(c.nome_rede)}"></label><label>Uso<select name="perfil"><option value="casa">Casa</option><option value="empresa">Empresa</option></select></label></div>
    ${marca("acesso_rede", "Abrir o portal em outros aparelhos da rede", c.endereco ? `Endereço: <code>${esc(c.endereco)}</code>. O navegador mostra um aviso na primeira vez porque o certificado é deste computador.` : "Permite abrir pelo celular e usar agentes. Sempre com senha e HTTPS.")}${c.erro_rede ? `<p class="falha">${esc(c.erro_rede)}</p>` : ""}
    <label>Endereço externo para agentes fora da rede (opcional)<input name="url_externa" value="${esc(c.url_externa)}" placeholder="https://monitor.exemplo.com.br"></label><button class="principal">Salvar</button></form>
  <form class="quadro ajuste" data-ajuste><h3>Avisos no celular</h3><p class="sub">No Telegram, crie um bot com o @BotFather, envie uma mensagem para ele e informe o token e o ID da conversa. O nome da rede e o texto do aviso passam pelo Telegram.</p>
    <label>Token do bot<input name="telegram_token" type="password" autocomplete="off" placeholder="${c.telegram_token ? "Já configurado. Preencha só para trocar" : "123456789:AAE…"}"></label><label>ID da conversa<input name="telegram_chat" inputmode="numeric" value="${esc(c.telegram_chat)}"></label>
    <label>Avisar alertas a partir de<select name="avisar_gravidade"><option value="critica">Crítico</option><option value="alta">Alto</option><option value="media">Médio</option><option value="baixa">Baixo</option></select></label>
    ${marca("avisar_novos", "Avisar sobre aparelho novo")}${marca("avisar_quedas", "Avisar sobre quedas, quando a internet voltar")}<div class="botoes"><button class="principal">Salvar</button><button type="button" class="bot" id="testeTelegram" ${c.telegram_token ? "" : "disabled"}>Enviar teste</button>${c.telegram_token ? '<button type="button" class="bot apagar" id="removerTelegram">Remover</button>' : ""}</div></form>
  <form class="quadro ajuste" data-ajuste><h3>Privacidade</h3>${marca("registrar_sites", "Registrar os sites acessados", "Desligado por padrão. Ao desligar, os registros existentes são apagados.")}
    <label class="caixa" id="linhaCiente" hidden><input type="checkbox" name="ciente"> <span>Avisei as pessoas que usam esta rede.<br><span class="sub">Em empresa, faça isso por escrito e com orientação jurídica: a LGPD se aplica.</span></span></label>
    <div class="lado"><label>Guardar sites por (dias)<input name="dias_sites" type="number" min="1" max="180" value="${c.dias_sites}"></label><label>Guardar histórico por (dias)<input name="dias_historico" type="number" min="30" max="1825" value="${c.dias_historico}"></label></div>
    <div class="botoes"><button class="principal">Salvar</button><button type="button" class="bot apagar" id="apagarSites">Apagar sites registrados</button><a class="bot link" href="/planilhas/sites.csv">Baixar sites</a></div></form>
  <form class="quadro ajuste" data-ajuste><h3>Lista de sites perigosos</h3>${marca("listas_ativas", "Baixar a lista e alertar quando um endereço dela aparecer", c.lista_erro ? "Última tentativa falhou: " + esc(c.lista_erro) : c.lista_total ? `${plural(c.lista_total, "endereço", "endereços")}, atualizada ${quando(c.lista_quando)}.` : "A primeira atualização ainda não terminou.")}
    <label>Endereço da lista<input name="url_lista" value="${esc(c.url_lista)}"></label><button class="principal">Salvar</button></form>
  <form class="quadro ajuste" id="formSenha"><h3>Senha do portal</h3><label>Senha atual<input name="atual" type="password" autocomplete="current-password" required></label><label>Nova senha<input name="nova" type="password" minlength="10" maxlength="200" autocomplete="new-password" required></label><button class="principal">Trocar senha</button><p class="sub">Trocar a senha encerra o acesso nos outros aparelhos.</p></form>`;
  const f = $$("[data-ajuste]"); f[0].perfil.value = c.perfil || "casa"; f[1].avisar_gravidade.value = c.avisar_gravidade;
  f[2].registrar_sites.addEventListener("change", ev => { $("#linhaCiente").hidden = !ev.target.checked || c.registrar_sites; });
}

const DESENHO = {alertas: desenharAlertas, internet: desenharInternet, agentes: desenharAgentes, ajustes: desenharAjustes};
function trocarAba(nova) {
  aba = nova;
  $$("nav button").forEach(b => b.dataset.aba === aba ? b.setAttribute("aria-current", "page") : b.removeAttribute("aria-current"));
  $$("main > section").forEach(s => { s.hidden = s.id !== "aba-" + aba; });
  history.replaceState(null, "", "#" + aba);
  if (estado) aba === "aparelhos" ? desenhar() : DESENHO[aba]();
}
function desenhar() {
  const e = estado, n = e.alertas.total;
  $("#nomeRede").textContent = e.nome_rede; $("#ligacao").textContent = `Rede ${e.rede}, ao vivo`;
  $("#contaAlertas").hidden = !n; $("#contaAlertas").textContent = n;
  if (aba === "alertas") desenharAlertas();
  if (aba !== "aparelhos") return;
  frase(e); nota(e); desenharLista();
  const [d, u] = e.hist.at(-1) || [0, 0]; $("#tDown").textContent = taxa(d); $("#tUp").textContent = taxa(u); espelho($("#grafico"), e.hist, 120, true);
  const s = fichaAberta && e.dispositivos.find(x => x.id === fichaAberta.id);
  if (s) { fichaAberta.hist.push([s.down, s.up]); espelho($("#mini"), fichaAberta.hist, 60); $("#fDown").textContent = taxa(s.down); $("#fUp").textContent = taxa(s.up); }
}
async function atualizar() {
  if (!document.hidden) {
    try { const primeira = !estado; estado = await api("/api/estado"); desenhar(); if (primeira && aba !== "aparelhos") DESENHO[aba](); }
    catch { $("#ligacao").textContent = "Sem resposta do monitor. Tentando de novo…"; }
  }
  setTimeout(atualizar, 2000);
}

$("nav").addEventListener("click", e => e.target.closest("[data-aba]") && trocarAba(e.target.closest("[data-aba]").dataset.aba));
$("#lista").addEventListener("click", e => { const b = e.target.closest("[data-id]"); if (b) ficha(b.dataset.id, true); });
["#busca", "#ordem", "#ausentes"].forEach(s => $(s).addEventListener("input", () => estado && desenharLista()));
$("#ficha").addEventListener("click", async e => {
  if (e.target.id === "fecharFicha") fecharFicha();
  if (e.target.id === "esquecer") {
    if (!e.target.dataset.certeza) { e.target.dataset.certeza = 1; e.target.textContent = "Apagar histórico dele?"; return; }
    const id = escolhido; if (await tentar(() => api(rotaDe(id), "DELETE"), "Aparelho esquecido.")) { estado.dispositivos = estado.dispositivos.filter(d => d.id !== id); fecharFicha(); }
  }
});
$("#ficha").addEventListener("submit", async e => {
  e.preventDefault(); const f = e.target, id = escolhido;
  if (await tentar(() => api(rotaDe(id), "POST", {apelido: f.apelido.value, tipo: f.tipo.value, confiavel: f.confiavel.checked, vigiar: f.vigiar.checked}), "Aparelho salvo.")) { estado = await api("/api/estado"); desenhar(); ficha(id); }
});
$("#aba-alertas").addEventListener("click", async e => {
  const l = e.target.closest("[data-lista]"), b = e.target.closest("[data-acao]");
  if (l) { listaAlertas = l.dataset.lista; $$("[data-lista]").forEach(x => x.setAttribute("aria-pressed", x === l)); desenharAlertas(); }
  if (b) { b.disabled = true; const ok = {resolver: "Alerta resolvido.", permitir: "Permitido. Não vai alertar de novo sobre isso.", reabrir: "Alerta reaberto."}[b.dataset.acao]; if (await tentar(() => api("/api/alertas/" + b.dataset.al, "POST", {acao: b.dataset.acao}), ok)) { estado = await api("/api/estado"); desenhar(); } else b.disabled = false; }
});
$("#aba-internet").addEventListener("click", e => { const b = e.target.closest("[data-dias]"); if (b) { dias = +b.dataset.dias; $$("[data-dias]").forEach(x => x.setAttribute("aria-pressed", x === b)); desenharInternet(); } });
$("#aba-agentes").addEventListener("click", async e => {
  const b = e.target.closest("[data-remover]");
  if (b) { if (!b.dataset.certeza) { b.dataset.certeza = 1; b.textContent = "Confirmar?"; return; } if (await tentar(() => api("/api/agentes/" + b.dataset.remover, "DELETE"), "Chave cancelada. Desinstale o agente no computador.")) desenharAgentes(); }
  if (e.target.id === "ligarRede" && await tentar(() => api("/api/ajustes", "POST", {acesso_rede: true}), "Acesso pela rede ligado.")) desenharAgentes();
});
$("#aba-agentes").addEventListener("submit", async e => {
  e.preventDefault();
  const c = await tentar(() => api("/api/agentes", "POST", {nome: e.target.nome.value}), "Arquivo gerado.");
  if (c) { const a = document.createElement("a"); a.href = URL.createObjectURL(new Blob([JSON.stringify(c, null, 2)], {type: "application/json"})); a.download = "agente.json"; a.click(); setTimeout(() => URL.revokeObjectURL(a.href), 5000); desenharAgentes(); }
});
$("#aba-ajustes").addEventListener("submit", async e => {
  e.preventDefault(); const f = e.target;
  if (f.id === "formSenha") { if (await tentar(() => api("/api/senha", "POST", {atual: f.atual.value, nova: f.nova.value}), "Senha trocada.")) f.reset(); return; }
  const j = {}; [...f.elements].forEach(x => { if (x.name) j[x.name] = x.type === "checkbox" ? x.checked : x.type === "number" ? +x.value : x.value; });
  if (await tentar(() => api("/api/ajustes", "POST", j), "Ajustes salvos.")) desenharAjustes();
});
$("#aba-ajustes").addEventListener("click", async e => {
  if (e.target.id === "testeTelegram") tentar(() => api("/api/telegram", "POST"), "Teste enviado. Confira o Telegram.");
  if (e.target.id === "removerTelegram" && await tentar(() => api("/api/ajustes", "POST", {telegram_remover: true}), "Telegram removido.")) desenharAjustes();
  if (e.target.id === "apagarSites") { if (!e.target.dataset.certeza) { e.target.dataset.certeza = 1; e.target.textContent = "Apagar tudo?"; return; } if (await tentar(() => api("/api/sites", "DELETE"), "Sites apagados.")) desenharAjustes(); }
});
$("#sair")?.addEventListener("click", async () => { await tentar(() => api("/api/sair", "POST")); location.reload(); });
addEventListener("resize", () => { if (estado) { desenhar(); if (aba === "internet") desenharInternet(); } });
addEventListener("keydown", e => { if (e.key === "Escape" && escolhido) fecharFicha(); });
document.addEventListener("visibilitychange", () => { if (!document.hidden && estado) api("/api/estado").then(e => { estado = e; desenhar(); }, () => {}); });
if (location.hash && $("#aba-" + location.hash.slice(1))) trocarAba(location.hash.slice(1));
atualizar();
