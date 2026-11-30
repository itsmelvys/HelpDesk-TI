// Tela do HelpDesk. Todo texto vindo da API passa por esc() antes de ir para o HTML,
// para impedir que um título como <script> seja executado (XSS).
"use strict";
const $ = (id) => document.getElementById(id);
const esc = (v) => String(v ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const fmt = (s) => new Date(s).toLocaleString("pt-BR", { day: "2-digit", month: "2-digit", hour: "2-digit", minute: "2-digit" });
const STATUS = { aberto: "Aberto", em_atendimento: "Em atendimento", resolvido: "Resolvido", fechado: "Fechado" };
const PRIORIDADE = { baixa: "Baixa", media: "Média", alta: "Alta", critica: "Crítica" };
const PERFIL = { solicitante: "Solicitante", tecnico: "Técnico", admin: "Administrador" };
const EVENTO = { ChamadoAberto: "Chamado aberto", ChamadoAtribuido: "Chamado atribuído", ChamadoResolvido: "Chamado resolvido" };

const guardar = (chave, valor) => { try { valor == null ? sessionStorage.removeItem(chave) : sessionStorage.setItem(chave, JSON.stringify(valor)); } catch (e) {} };
const lerGuardado = (chave) => { try { return JSON.parse(sessionStorage.getItem(chave)); } catch (e) { return null; } };

// usuarios e ativos ficam guardados: se o serviço deles cair, a tela usa a última lista conhecida
let token = lerGuardado("token"), eu = lerGuardado("eu"), usuarios = lerGuardado("usuarios") || [], ativos = lerGuardado("ativos") || [];
let chamados = [], filtro = "todos", aberto = null, htmlLista = "", htmlKpis = "";

async function req(metodo, caminho, corpo) {
  const cab = { "Content-Type": "application/json" };
  if (token) cab.Authorization = "Bearer " + token;
  let r;
  try {
    r = await fetch(caminho, { method: metodo, headers: cab, body: corpo ? JSON.stringify(corpo) : undefined });
  } catch (e) { throw new Error("Sem conexão com o HelpDesk."); }
  const dados = await r.json().catch(() => ({}));
  if (r.status === 401 && caminho !== "/auth/login") { sair(); throw new Error("Sessão expirada. Entre novamente."); }
  if (!r.ok) throw new Error(typeof dados.detail === "string" ? dados.detail : "Dados inválidos (" + r.status + ").");
  return dados;
}

function mostrar(logado) { $("tela-login").hidden = logado; $("tela-sistema").hidden = !logado; }
function sair() {
  token = eu = null; usuarios = []; ativos = []; chamados = []; filtro = "todos"; htmlLista = htmlKpis = "";
  ["token", "eu", "usuarios", "ativos"].forEach((c) => guardar(c, null));
  ["lista", "kpis", "avisos"].forEach((id) => { $(id).innerHTML = ""; });
  $("busca").value = ""; $("novo").reset();
  $("detalhe").close();
  mostrar(false);
}
const nome = (id) => (usuarios.find((u) => u.id === id) || {}).nome || "Usuário " + id;
const equipe = () => eu && (eu.perfil === "tecnico" || eu.perfil === "admin");
const emAndamento = (c) => c.status === "aberto" || c.status === "em_atendimento";
const atrasado = (c) => emAndamento(c) && new Date(c.prazo_sla) < new Date();

function toast(texto, falha = false) {
  const d = document.createElement("div");
  d.className = "toast" + (falha ? " falha" : "");
  d.textContent = texto;
  $("toasts").append(d);
  setTimeout(() => d.remove(), 5000);
}

// ---------- saúde dos serviços ----------

async function saude() {
  let servicos;
  try { servicos = (await req("GET", "/saude")).servicos; }
  catch (e) { servicos = { gateway: { rotulo: "Gateway", no_ar: false } }; }
  const html = Object.values(servicos).map((s) => {
    if (!s.no_ar) return `<span class="svc fora">${esc(s.rotulo)} fora do ar</span>`;
    const n = s.eventos_pendentes || 0;
    return `<span class="svc">${esc(s.rotulo)}</span>` +
      (n ? `<span class="svc espera">${esc(n)} ${n === 1 ? "evento esperando" : "eventos esperando"} a fila</span>` : "") +
      (s.disjuntores_abertos || []).map((d) => `<span class="svc espera">Disjuntor de ${esc(d)} aberto</span>`).join("");
  }).join("");
  for (const id of ["servicos", "servicos-login"]) if ($(id).innerHTML !== html) $(id).innerHTML = html;
}

// ---------- carregar e desenhar ----------

async function carregar() {
  const falhas = [], meuToken = token;
  // Cada parte da tela carrega separada: se um serviço cair, o resto continua aparecendo
  const tentar = (caminho) => req("GET", caminho).catch((e) => { falhas.push(e.message); return null; });
  const [quem, lista, equipamentos, meus, avisos] = await Promise.all(
    ["/auth/eu", "/usuarios", "/ativos", "/chamados", "/notificacoes"].map(tentar));
  if (!token || token !== meuToken) return;  // saiu ou trocou de conta enquanto carregava
  if (quem) guardar("eu", eu = quem);
  if (lista) guardar("usuarios", usuarios = lista);
  if (equipamentos) guardar("ativos", ativos = equipamentos);
  if (meus) chamados = meus;
  if (!eu) throw new Error(falhas[0]);

  $("quem").textContent = eu.nome + " · " + PERFIL[eu.perfil];
  $("avatar").textContent = eu.nome[0];
  $("aviso-falha").textContent = [...new Set(falhas)].join(" ");
  $("aviso-falha").hidden = !falhas.length;
  desenharEquipamentos();
  if (avisos) desenharAvisos(avisos);
  desenhar();
}

function desenharEquipamentos() {
  const campo = $("ativo");
  if (document.activeElement === campo) return;
  const escolhido = campo.value;
  campo.innerHTML = `<option value="">Nenhum</option>` + ativos.map((a) => `<option value="${esc(a.id)}">${esc(a.patrimonio)} · ${esc(a.descricao)}</option>`).join("");
  campo.value = escolhido;
  if (campo.selectedIndex < 0) campo.value = "";
}

function desenharAvisos(avisos) {
  $("avisos").innerHTML = avisos.slice().reverse().slice(0, 6).map((a) =>
    `<div class="aviso"><b>${esc(EVENTO[a.tipo] || a.tipo)}</b>${esc(a.mensagem)}<small>${esc(fmt(a.criada_em))}</small></div>`).join("") || "<small>Nenhuma notificação ainda.</small>";
}

const FILTROS = [
  ["todos", "Total", () => true], ["aberto", "Abertos", (c) => c.status === "aberto"],
  ["em_atendimento", "Atendendo", (c) => c.status === "em_atendimento"],
  ["prontos", "Resolvidos", (c) => !emAndamento(c)], ["atrasados", "Atrasados", atrasado],
];

function sla(c) {
  if (!emAndamento(c)) return `<div class="sla"><small>Prazo era ${esc(fmt(c.prazo_sla))}</small></div>`;
  const inicio = new Date(c.criado_em), fim = new Date(c.prazo_sla), falta = fim - Date.now();
  const usado = Math.min(100, Math.max(2, Math.round(100 * (Date.now() - inicio) / (fim - inicio))));
  const min = Math.abs(Math.round(falta / 60000));
  const tempo = min < 60 ? min + " min" : Math.floor(min / 60) + " h" + (min % 60 ? " " + (min % 60) + " min" : "");
  const classe = falta < 0 ? "atrasado" : usado >= 75 ? "perto" : "";
  return `<div class="sla ${classe}"><b>${falta < 0 ? "Atrasado há " : "Faltam "}${esc(tempo)}</b><br><small>Prazo ${esc(fmt(c.prazo_sla))}</small>
    <progress max="100" value="${usado}" aria-label="Prazo usado"></progress></div>`;
}

function acoes(c) {
  const botao = (acao, texto, extra = "") => `<button type="button" data-acao="${acao}" data-id="${esc(c.id)}" ${extra}>${esc(texto)}</button>`;
  if (equipe() && c.status === "aberto") {
    const tecnicos = usuarios.filter((u) => u.perfil === "tecnico");
    return `<select aria-label="Técnico para o chamado ${esc(c.id)}">${tecnicos.map((t) =>
      `<option value="${esc(t.id)}"${t.id === eu.id ? " selected" : ""}>${esc(t.nome)}</option>`).join("")}</select>` + botao("atribuir", "Atribuir");
  }
  if (equipe() && c.status === "em_atendimento") return botao("resolvido", "Resolver");
  if (c.status === "resolvido" && (equipe() || c.solicitante_id === eu.id))
    return botao("em_atendimento", "Reabrir", 'class="sec"') + botao("fechado", "Fechar");
  return "";
}

function desenhar() {
  const kpis = FILTROS.map(([id, rotulo, teste]) => {
    const n = chamados.filter(teste).length;
    return `<button type="button" class="kpi${id === "atrasados" && n ? " perigo" : ""}" data-filtro="${id}" aria-pressed="${id === filtro}"><small>${esc(rotulo)}</small><b>${n}</b></button>`;
  }).join("");
  if (kpis !== htmlKpis) {
    const foco = document.activeElement.dataset.filtro;
    $("kpis").innerHTML = htmlKpis = kpis;
    if (foco) $("kpis").querySelector(`[data-filtro="${foco}"]`).focus();
  }
  const teste = FILTROS.find((f) => f[0] === filtro)[2];
  const termo = $("busca").value.trim().toLowerCase();
  const visiveis = chamados.filter((c) => teste(c) && (!termo || `#${c.id} ${c.titulo} ${nome(c.solicitante_id)} ${c.tecnico_id ? nome(c.tecnico_id) : ""}`.toLowerCase().includes(termo)));
  const html = visiveis.slice().reverse().map((c) => `<article class="chamado">
    <div><button type="button" class="nome" data-acao="detalhe" data-id="${esc(c.id)}">#${esc(c.id)} ${esc(c.titulo)}</button>
      <div class="etiquetas"><span class="pill s-${esc(c.status)}">${esc(STATUS[c.status])}</span><span class="pill p-${esc(c.prioridade)}">${esc(PRIORIDADE[c.prioridade])}</span></div>
      <small>${esc(nome(c.solicitante_id))}${c.tecnico_id ? " · técnico: " + esc(nome(c.tecnico_id)) : " · sem técnico"}</small></div>
    ${sla(c)}<div class="acoes">${acoes(c)}</div></article>`).join("") ||
    `<div class="vazio">${chamados.length ? "Nenhum chamado com esse filtro." : "Nenhum chamado por aqui. Abra o primeiro no formulário."}</div>`;
  // Só redesenha se mudou e se ninguém está escolhendo um técnico
  const escolhendo = document.activeElement.matches("#lista select");
  if (html !== htmlLista && !escolhendo) $("lista").innerHTML = htmlLista = html;
}

async function acao(f, mensagem) {
  try {
    await f();
    if (mensagem) toast(mensagem);
    if (document.activeElement.matches("#lista select")) document.activeElement.blur();
    await carregar();
    setTimeout(atualizar, 1500);  // a notificação chega por evento, instantes depois
    return true;
  } catch (e) { toast(e.message, true); saude(); return false; }
}

// ---------- detalhe e comentários ----------

async function detalhar(id) {
  let c;
  try { c = await req("GET", "/chamados/" + id); } catch (e) { toast(e.message, true); return; }
  if (aberto !== id) $("d-texto").value = "";
  aberto = id;
  const eq = ativos.find((a) => a.id === c.ativo_id);
  $("d-titulo").textContent = `#${c.id} ${c.titulo}`;
  $("d-corpo").innerHTML = `<div class="etiquetas"><span class="pill s-${esc(c.status)}">${esc(STATUS[c.status])}</span><span class="pill p-${esc(c.prioridade)}">${esc(PRIORIDADE[c.prioridade])}</span></div>
    <p>${esc(c.descricao)}</p><dl><dt>Solicitante</dt><dd>${esc(nome(c.solicitante_id))}</dd>
    <dt>Técnico</dt><dd>${c.tecnico_id ? esc(nome(c.tecnico_id)) : "Sem técnico"}</dd>
    <dt>Equipamento</dt><dd>${eq ? esc(eq.patrimonio + " · " + eq.descricao) : c.ativo_id ? "Equipamento " + esc(c.ativo_id) : "Nenhum"}</dd>
    <dt>Aberto em</dt><dd>${esc(fmt(c.criado_em))}</dd><dt>Prazo</dt><dd>${esc(fmt(c.prazo_sla))}</dd></dl>`;
  $("d-comentarios").innerHTML = c.comentarios.map((m) =>
    `<div class="coment">${esc(m.texto)}<br><small>${esc(nome(m.autor_id))} · ${esc(fmt(m.criado_em))}</small></div>`).join("") || "<small>Nenhum comentário.</small>";
  $("d-form").hidden = c.status === "fechado";
  if (!$("detalhe").open) $("detalhe").showModal();
}

$("d-fechar").addEventListener("click", () => $("detalhe").close());
$("d-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  const id = aberto, b = e.submitter;
  if (b) b.disabled = true;
  if (await acao(() => req("POST", `/chamados/${id}/comentarios`, { texto: $("d-texto").value }), "Comentário enviado.")) {
    $("d-texto").value = "";
    if ($("detalhe").open) await detalhar(id);
  }
  if (b) b.disabled = false;
});

// ---------- eventos da tela ----------

$("lista").addEventListener("click", async (e) => {
  const b = e.target.closest("button[data-acao]");
  if (!b) return;
  const id = Number(b.dataset.id), qual = b.dataset.acao;
  if (qual === "detalhe") return detalhar(id);
  b.disabled = true;
  if (qual === "atribuir") {
    const tecnico = Number(b.parentElement.querySelector("select").value);
    await acao(() => req("PATCH", `/chamados/${id}/atribuir`, { tecnico_id: tecnico }), `Chamado #${id} atribuído.`);
  } else await acao(() => req("PATCH", `/chamados/${id}/status`, { status: qual }), `Chamado #${id}: ${STATUS[qual].toLowerCase()}.`);
  b.disabled = false;
});

$("kpis").addEventListener("click", (e) => {
  const b = e.target.closest("[data-filtro]");
  if (b) { filtro = b.dataset.filtro; desenhar(); }
});
$("busca").addEventListener("input", desenhar);

$("novo").addEventListener("submit", async (e) => {
  e.preventDefault();
  const b = e.submitter;
  if (b) b.disabled = true;
  const ok = await acao(() => req("POST", "/chamados", {
    titulo: $("titulo").value, descricao: $("descricao").value, prioridade: $("prioridade").value,
    ativo_id: $("ativo").value ? Number($("ativo").value) : null,
  }), "Chamado aberto.");
  if (ok) $("novo").reset();  // se falhou, mantém o que a pessoa digitou
  if (b) b.disabled = false;
});

$("form-login").addEventListener("submit", async (e) => {
  e.preventDefault();
  $("erro-login").textContent = "";
  try {
    const r = await req("POST", "/auth/login", { email: $("email").value, senha: $("senha").value });
    guardar("token", token = r.access_token); guardar("eu", eu = r.usuario); $("senha").value = "";
    await carregar(); mostrar(true);
  } catch (err) { $("erro-login").textContent = err.message; saude(); }
});
$("tela-login").addEventListener("click", (e) => {
  const b = e.target.closest("[data-email]");
  if (b) { $("email").value = b.dataset.email; $("senha").focus(); }
});
$("sair").addEventListener("click", sair);

async function atualizar() {
  if (document.hidden) return;
  await saude();
  if (token) await carregar().catch((e) => { if (token) toast(e.message, true); });
}

mostrar(Boolean(token));
atualizar();
setInterval(atualizar, 5000);
