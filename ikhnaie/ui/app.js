// A janela só mostra o que o daemon envia e manda pedidos de volta.
// Textos de cards e do Claude entram sempre como texto, nunca como HTML.
"use strict";

const $ = (s) => document.querySelector(s);
const ICONES = {
  sol: "M12 4V2M12 22v-2M4 12H2M22 12h-2M6.3 6.3 4.9 4.9M19.1 19.1l-1.4-1.4M6.3 17.7l-1.4 1.4M19.1 4.9l-1.4 1.4M16 12a4 4 0 1 1-8 0 4 4 0 0 1 8 0Z",
  lua: "M20 14.5A8.5 8.5 0 0 1 9.5 4 8.5 8.5 0 1 0 20 14.5Z",
  fechar: "M6 6l12 12M18 6 6 18",
  enviar: "M12 19V5M6 11l6-6 6 6",
  parar: "M9 9h6v6H9Z",
  imagem: "M4 5h16v14H4ZM4 16l5-5 4 4 2-2 5 5M15.5 9.5h.01",
  pasta: "M3 6.5h6l2 2.5h10v10H3Z",
};

const IMAGENS_MAX = 5, LADO_MAX = 1568; // acima desse tamanho o Claude reduz a imagem de qualquer forma
let uso = {};
let estado = null, conversas = [], logs = [], aberta = null, cardAberto = null, encerrado = false;
const rascunhos = new Map(), anexos = new Map();
const recolhidos = new Map(); // o que quem usa abriu ou fechou, para não voltar ao redesenhar

function el(tag, props = {}, ...filhos) {
  const no = document.createElement(tag);
  for (const [k, v] of Object.entries(props)) {
    if (v === undefined || v === null || v === false) continue;
    if (k.startsWith("on")) no.addEventListener(k.slice(2), v);
    else if (k === "classe") no.className = v;
    else no.setAttribute(k, v === true ? "" : v);
  }
  no.append(...filhos.flat().filter((f) => f !== null && f !== undefined && f !== false));
  return no;
}

function desenho(tag, props, ...filhos) {
  const no = document.createElementNS("http://www.w3.org/2000/svg", tag);
  for (const [k, v] of Object.entries(props)) no.setAttribute(k, v);
  no.append(...filhos);
  return no;
}

const icone = (nome) => desenho("svg", { viewBox: "0 0 24 24", "aria-hidden": "true" }, desenho("path", { d: ICONES[nome] }));
const porcento = (n) => `${Math.round(n * 100)}%`;

const botao = (texto, acao, classe = "", extra = {}) =>
  el("button", { type: "button", classe: `botao ${classe}`, onclick: acao, ...extra }, texto);

function avisar(texto, erro = false) {
  const p = el("p", { classe: erro ? "erro" : "" }, texto);
  $("#avisos").append(p);
  setTimeout(() => p.remove(), erro ? 8000 : 4000);
}

async function pedir(cmd, dados = {}) {
  try {
    const r = await fetch("/pedir", {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ cmd, ...dados }),
    });
    if (!r.ok) throw new Error(r.status);
    const resposta = await r.json();
    if (resposta.texto) avisar(resposta.texto, resposta.erro);
    return resposta;
  } catch {
    if (!encerrado) avisar("O Ikhnaie não respondeu. Abra de novo pelo ícone.", true);
    return { erro: true };
  }
}

async function confirmar(titulo, texto, acao, perigo) {
  const d = $("#dialogo");
  d.replaceChildren(el("h2", {}, titulo), el("p", {}, texto), el("div", { classe: "botoes" },
    botao("Voltar", () => d.close("")), botao(acao, () => d.close("sim"), perigo ? "perigo" : "principal")));
  d.returnValue = "";
  d.showModal();
  await new Promise((r) => d.addEventListener("close", r, { once: true }));
  return d.returnValue === "sim";
}

// --- dados ---

const todosOsCards = () => estado.boards.flatMap((b) => b.cards);
const cardPorId = (id) => todosOsCards().find((c) => c.id === id);
const quantos = (n, um, varios) => (n === 0 ? `Nenhum ${um}` : n === 1 ? `1 ${um}` : `${n} ${varios}`);
const rota = () => {
  const [nome, alvo] = location.hash.slice(1).split("/");
  return { nome: nome || "board", alvo: alvo || "0" };
};

// --- lateral ---

function desenharLateral() {
  const r = rota();
  $("#boards").replaceChildren(...estado.boards.map((b, i) => el("li", {},
    el("a", { classe: "item", href: `#board/${i}`, "aria-current": r.nome === "board" && +r.alvo === i ? "page" : null },
      el("span", { classe: `marcador ${b.cor}` }), el("span", { classe: "texto" }, b.nome), el("span", { classe: "numero" }, String(b.cards.length))))));
  $("#conversas").replaceChildren(...(conversas.length ? conversas.map((c) => el("li", {},
    el("a", { classe: "item", href: `#conversa/${c.id}`, title: `${c.chave} ${c.titulo}`,
      "aria-current": r.nome === "conversa" && r.alvo === c.id ? "page" : null },
      c.estado === "encerrada" ? null : el("span", { classe: `ponto ${c.estado}`, role: "img",
        "aria-label": c.estado === "aguardando" ? "Esperando você" : "Trabalhando" }),
      el("span", { classe: "texto" }, `${c.chave} ${c.titulo}`))))
    : [el("li", { classe: "vazio" }, "As conversas com o Claude ficam aqui.")]));

  const s = estado.situacao, ok = s === "monitorando", erro = s.startsWith("erro") || s.startsWith("falta");
  const texto = ok ? "Monitorando" : s.charAt(0).toUpperCase() + s.slice(1);
  $("#situacao").replaceChildren(el("span", { classe: `ponto ${ok ? "ok" : erro ? "erro" : ""}` }), el("span", {}, texto));
  $("#situacao").title = estado.pausado ? "Retomar o monitoramento" : "Ver ajustes";
  $("#ir-ajustes").toggleAttribute("aria-current", false);
  if (r.nome === "ajustes") $("#ir-ajustes").setAttribute("aria-current", "page");
  const escuro = estado.tema_em_uso === "escuro";
  $("#trocar-tema").replaceChildren(icone(escuro ? "sol" : "lua"));
  $("#trocar-tema").setAttribute("aria-label", escuro ? "Usar tema claro" : "Usar tema escuro");
  $("#trocar-tema").title = escuro ? "Usar tema claro" : "Usar tema escuro";
}

function desenharUso() {
  const linhas = [["sessao", "Sessão de 5 h"], ["semana", "Semana"]].filter(([k]) => uso[k]);
  const botaoUso = $("#uso");
  botaoUso.hidden = !linhas.length;
  const quando = (v) => (v ? new Date(v * 1000).toLocaleString("pt-BR", { weekday: "short", hour: "2-digit", minute: "2-digit" }) : "");
  botaoUso.title = ["Uso da sua assinatura do Claude. Clique para atualizar.",
    ...linhas.filter(([k]) => uso[k].volta).map(([k, nome]) => `${nome}: renova ${quando(uso[k].volta)}`)].join("\n");
  botaoUso.replaceChildren(...linhas.map(([k, nome]) => el("div", {},
    el("span", {}, nome, el("b", {}, porcento(uso[k].uso))),
    desenho("svg", { class: "trilho", viewBox: "0 0 100 4", preserveAspectRatio: "none", "aria-hidden": "true" },
      desenho("rect", { width: 100, height: 4 }),
      desenho("rect", { width: Math.min(100, uso[k].uso * 100), height: 4, class: `cheio ${uso[k].uso >= 0.8 ? "alto" : ""}` })))));
}

function medidor(m) {
  if (!m?.limite) return null;
  const parte = Math.min(1, m.tokens / m.limite), volta = 2 * Math.PI * 9;
  const mil = (n) => (n >= 1e6 ? `${n / 1e6} milhão` : `${Math.round(n / 1000)} mil`);
  return el("span", { classe: "medida", title: `Contexto desta conversa: ${mil(m.tokens)} de ${mil(m.limite)} de tokens` },
    desenho("svg", { viewBox: "0 0 24 24", "aria-hidden": "true" }, desenho("circle", { cx: 12, cy: 12, r: 9 }),
      desenho("circle", { cx: 12, cy: 12, r: 9, "stroke-dasharray": `${parte * volta} ${volta}`, transform: "rotate(-90 12 12)" })),
    porcento(parte));
}

function aplicarTema() {
  const t = estado.tema_em_uso;
  document.documentElement.dataset.tema = t;
  $("meta[name=theme-color]").content = t === "escuro" ? "#000000" : "#ffffff";
  $("link[rel=icon]").href = `/icone-${t}.ico`;
}

// --- board ---

function desenharBoard(i) {
  if (estado.pendencias.length) return desenharBoasVindas();
  const b = estado.boards[i];
  if (!b) return void (location.hash = "board/0");
  const livres = b.cards.filter((c) => !c.meu).length;
  const colunas = [...b.colunas];
  // Um card que não pôde ser interpretado não tem coluna, mas não pode sumir
  const soltos = b.cards.filter((c) => !colunas.includes(c.coluna));
  const pagina = el("div", { classe: "pagina" },
    el("header", {}, el("h1", {}, el("span", { classe: `marcador ${b.cor}` }), b.nome), el("p", { classe: "sub" },
      `${quantos(b.cards.length, "card", "cards")}${livres ? `, ${livres} para pegar` : ""}. `
      + (b.alerta ? "Cards novos geram alerta." : "Sem alertas: os cards aparecem só aqui."))),
    el("div", { classe: "colunas" },
      [...colunas.map((nome) => [nome, b.cards.filter((c) => c.coluna === nome)]),
        ...(soltos.length ? [["Outros", soltos]] : [])].map(([nome, cards]) =>
        el("section", { classe: "coluna" }, el("h2", {}, nome, el("span", {}, String(cards.length))),
          cards.length ? el("ul", {}, cards.map((c) => el("li", {}, cartao(c))))
            : el("p", { classe: "nada" }, "Nada por aqui.")))));
  trocarPrincipal(pagina);
}

const dono = (c) => el("span", { classe: `dono ${c.cor_dono}` }, c.meu ? "Com você" : c.responsavel || "Sem responsável");
const etiqueta = (c, texto) => el("span", { classe: `prioridade ${c.cor_prioridade}`, title: "Prioridade" }, texto);

function cartao(c) {
  const campo = (nome) => (c.campos.find(([r]) => r === nome) || [])[1];
  return el("button", { type: "button", classe: "card", "aria-expanded": String(cardAberto === c.id),
    onclick: () => abrirCard(cardAberto === c.id ? null : c.id) },
    el("div", { classe: "chave" }, c.chave), el("div", { classe: "resumo" }, c.resumo || c.titulo),
    el("div", { classe: "metas" },
      dono(c), campo("Prioridade") && etiqueta(c, campo("Prioridade")),
      campo("Prazo") && el("span", {}, `Prazo ${campo("Prazo")}`)));
}

function desenharBoasVindas() {
  trocarPrincipal(el("div", { classe: "pagina" }, el("div", { classe: "boas-vindas" },
    el("span", { classe: "medalhao" }), el("h1", {}, "Vamos conectar o seu Jira"),
    el("p", {}, `Falta preencher na configuração: ${estado.pendencias.join(", ")}. Ao salvar o arquivo, os seus boards aparecem aqui.`),
    el("div", { classe: "botoes" }, botao("Abrir configuração", () => pedir("config"), "principal")))));
}

// --- detalhe do card ---

function abrirCard(id) {
  cardAberto = id;
  desenharDetalhe();
  document.querySelectorAll(".card").forEach((n) => n.setAttribute("aria-expanded", "false"));
  if (rota().nome === "board") desenharBoard(+rota().alvo);
  if (id) $("#detalhe button").focus({ preventScroll: true });
}

function desenharDetalhe() {
  const painel = $("#detalhe"), c = cardAberto && rota().nome !== "conversa" && cardPorId(cardAberto);
  painel.hidden = !c;
  if (!c) return painel.replaceChildren();
  const rolagem = painel.dataset.id === c.id ? painel.querySelector(".corpo")?.scrollTop || 0 : 0;
  painel.dataset.id = c.id;
  const conversa = conversas.find((x) => x.id === c.id);
  const semPasta = !estado.resolver;
  const atrelar = async (e) => {
    e.target.disabled = true;
    e.target.textContent = "Atrelando…";
    await pedir("atrelar", { id: c.id });
    desenharDetalhe();
  };
  painel.replaceChildren(
    el("div", { classe: "topo" }, el("span", {}, c.chave),
      el("button", { type: "button", classe: "icone", "aria-label": "Fechar detalhes", onclick: () => abrirCard(null) }, icone("fechar"))),
    el("div", { classe: "corpo" }, el("h2", {}, c.resumo || c.titulo),
      el("dl", {}, [...c.campos, ["Relator", c.autor], ["Criado em", c.quando]].filter(([, v]) => v)
        .flatMap(([r, v]) => [el("dt", {}, r),
          el("dd", {}, r === "Responsável" ? dono(c) : r === "Prioridade" ? etiqueta(c, v) : v)])),
      el("div", { classe: "descricao" }, c.texto || "Sem descrição."),
      el("div", { classe: "ligacoes" }, c.links.map(([rotulo], i) =>
        el("button", { type: "button", classe: "ligacao", onclick: () => pedir("link", { id: c.id, link: i }) }, rotulo)))),
    el("div", { classe: "acoes" },
      conversa && conversa.estado !== "encerrada"
        ? botao("Abrir conversa com o Claude", () => (location.hash = `conversa/${c.id}`), "principal")
        : [botao("Resolver com o Claude", () => pedir("resolver", { id: c.id }), "principal", { disabled: semPasta }),
          botao("Resolver dando contexto", () => pedir("resolver_contexto", { id: c.id }), "", { disabled: semPasta })],
      semPasta && el("p", { classe: "nada" }, "Para usar o Claude, preencha RESOLVER_PASTA na configuração."),
      el("div", { classe: "dupla" }, !c.meu && botao("Atrelar a mim", atrelar),
        botao("Abrir no Jira", () => pedir("abrir", { id: c.id })))));
  painel.querySelector(".corpo").scrollTop = rolagem;
}

// --- conversa ---

async function abrirConversa(id) {
  if (aberta?.id !== id) {
    const nova = (aberta = { id, itens: null, espera: [], nos: [], versao: 0 });
    const r = await pedir("conversa", { id });
    if (aberta !== nova) return;
    if (r.erro) return void (location.hash = "board/0");
    Object.assign(nova, r);
    // O que chegou durante a carga pode já estar nela
    nova.espera.filter((m) => m.versao > r.versao).forEach(aplicar);
  }
  desenharConversa();
}

function desenharConversa() {
  const c = aberta;
  if (!c?.itens) return;
  const mensagens = el("div", { classe: "mensagens" });
  c.nos = c.itens.map((item, n) => desenharItem(item, n));
  c.pensando = el("div", { classe: "pensando" }, el("span", { classe: "logo" }), el("span", {}, "Trabalhando…"));
  mensagens.append(...c.nos, c.pensando);
  c.escrever = el("div", { classe: "escrever" });
  const arrastando = (e) => [...e.dataTransfer.types].includes("Files") && c.pendente?.texto;
  trocarPrincipal(el("section", { classe: "conversa",
    ondragover: (e) => {
      e.preventDefault(); // sem isto, soltar um arquivo trocaria a página por ele
      if (arrastando(e)) e.currentTarget.classList.add("soltar");
    },
    ondragleave: (e) => e.currentTarget.contains(e.relatedTarget) || e.currentTarget.classList.remove("soltar"),
    ondrop: (e) => {
      e.preventDefault();
      e.currentTarget.classList.remove("soltar");
      if (arrastando(e)) anexar(c.id, e.dataTransfer.files);
    } },
    el("header", {}, el("h1", {}, el("span", {}, c.chave), c.titulo),
      cardPorId(c.id) && botao("Abrir no Jira", () => pedir("abrir", { id: c.id })),
      (c.apagar = botao("Apagar conversa", async () => {
        if (await confirmar("Apagar esta conversa?", "Só o histórico é apagado. Cópias de trabalho e branches continuam no lugar.", "Apagar", true))
          if (!(await pedir("conversa_apagar", { id: c.id })).erro) location.hash = "board/0";
      }))),
    mensagens, c.escrever));
  c.mensagens = mensagens;
  desenharEscrever();
}

// Plano e alterações são longos: quem usa precisa ver o começo, e não o fim
function rolarParaOFim() {
  const m = aberta.mensagens, ultimo = aberta.itens.length - 1;
  if (aberta.pendente && ["plano", "diff"].includes(aberta.itens[ultimo]?.tipo))
    m.scrollTop += aberta.nos[ultimo].getBoundingClientRect().top - m.getBoundingClientRect().top - 20;
  else m.scrollTop = m.scrollHeight;
}

const noFim = (m, folga = 120) => m.scrollHeight - m.scrollTop - m.clientHeight < folga;

function aplicar(msg) {
  if (msg.tipo === "item") aberta.itens[msg.n] = msg.item;
  else Object.assign(aberta, { estado: msg.estado, pendente: msg.pendente, pastas: msg.pastas, medida: msg.medida });
}

function receberDaConversa(msg) {
  const c = aberta, { n, item } = msg;
  if (!c.itens) return void c.espera.push(msg);
  if (msg.versao <= c.versao) return;
  aplicar(msg);
  if (!c.mensagens?.isConnected) return;
  if (msg.tipo === "conversa") return desenharEscrever();
  const seguir = noFim(c.mensagens), novo = desenharItem(item, n);
  if (c.nos[n]) c.nos[n].replaceWith(novo);
  else c.pensando.before(novo);
  c.nos[n] = novo;
  if (seguir) c.mensagens.scrollTop = c.mensagens.scrollHeight;
}

function recolhivel(chave, aberto, classe, resumo, ...corpo) {
  const id = `${aberta.id}/${chave}`;
  const d = el("details", { classe, open: recolhidos.get(id) ?? aberto }, resumo, ...corpo);
  d.querySelector("summary").addEventListener("click", () => recolhidos.set(id, !d.open));
  return d;
}

function desenharItem(item, n) {
  switch (item.tipo) {
    case "usuario":
      return el("div", { classe: "usuario" },
        item.imagens?.length > 0 && el("div", { classe: "imagens" }, item.imagens.map((nome) =>
          el("img", { src: `/imagem/${nome}`, alt: "Imagem enviada", onload: () => aberta?.mensagens && noFim(aberta.mensagens, 400) && rolarParaOFim() }))),
        item.texto && el("div", {}, item.texto));
    case "claude":
      return el("div", { classe: "claude md" }, ...markdown(item.texto));
    case "nota":
      return el("div", { classe: `nota ${item.nivel}` }, el("span", {}, item.texto), (item.links || []).map(([rotulo], i) =>
        el("button", { type: "button", classe: "ligacao", onclick: () => pedir("conversa_link", { id: aberta.id, item: n, link: i }) }, rotulo)));
    case "passos": {
      const total = item.passos.length;
      const resumo = item.andando ? `${item.titulo}: ${item.passos[total - 1]}` : `${item.titulo}, ${total} ${total === 1 ? "passo" : "passos"}`;
      return recolhivel(n, false, "passos", el("summary", {}, el("span", { classe: "atual" }, resumo)),
        el("ul", {}, item.passos.map((p) => el("li", {}, p))));
    }
    case "plano":
      return desenharPlano(item.plano);
    case "diff":
      return el("div", {}, item.repos.map((r, i) => desenharDiff(r, `${n}/${i}`)));
  }
  return el("div", {});
}

function desenharPlano(p) {
  const bloco = (titulo, corpo) => [el("h3", {}, titulo), corpo];
  const texto = (t) => el("div", { classe: "md" }, ...markdown(t));
  return el("article", { classe: "plano" }, el("h2", {}, "Plano"), texto(p.diagnostico),
    p.plano.length > 0 && bloco("Passos", el("ol", {}, p.plano.map((t) => el("li", {}, ...emLinha(t.replace(/^\d+[.)]\s+/, "")))))),
    p.riscos && bloco("Riscos", texto(p.riscos)),
    p.como_testar && bloco("Como testar", texto(p.como_testar)),
    p.duvidas.length > 0 && bloco("Dúvidas", el("ul", {}, p.duvidas.map((t) => el("li", {}, ...emLinha(t))))),
    bloco("Repositórios que mudam", el("p", {}, p.repositorios.map((r) => r.nome).join(", ")
      || "Nenhum: este card não se resolve com código.")));
}

function desenharDiff(r, chave) {
  const classe = { "+": "m", "-": "r", "@": "t" };
  return el("div", { classe: "diff" }, el("div", { classe: "cabeca" }, el("strong", {}, r.nome),
    el("span", {}, `${r.branch}, a partir de ${r.base}`),
    !r.arquivos.length && el("span", {}, "Nenhuma alteração")),
    r.arquivos.map((a, i) => recolhivel(`${chave}/${i}`, r.arquivos.length <= 2 && a.linhas.length < 60, "",
      el("summary", {}, el("span", { classe: "arquivo" }, a.nome), el("span", { classe: "mais-n" }, `+${a.mais}`),
        el("span", { classe: "menos-n" }, `−${a.menos}`)),
      el("div", { classe: "linhas" }, el("div", {}, a.linhas.map((l) => el("p", { classe: classe[l[0]] || "" }, l)),
        a.cortado && el("p", { classe: "t" }, "O restante aparece no repositório."))))));
}

// --- imagens ---

async function anexar(id, arquivos) {
  const lista = anexos.get(id) || [];
  for (const arquivo of arquivos) {
    if (lista.length >= IMAGENS_MAX) {
      avisar(`Cada mensagem leva até ${IMAGENS_MAX} imagens.`, true);
      break;
    }
    try {
      const imagem = await createImageBitmap(arquivo);
      const escala = Math.min(1, LADO_MAX / Math.max(imagem.width, imagem.height));
      const tela = el("canvas", { width: Math.round(imagem.width * escala), height: Math.round(imagem.height * escala) });
      const pincel = tela.getContext("2d");
      pincel.drawImage(imagem, 0, 0, tela.width, tela.height);
      let dados = tela.toDataURL("image/png");
      if (dados.length > 2e6) { // foto: em PNG ficaria pesada demais
        pincel.globalCompositeOperation = "destination-over";
        pincel.fillStyle = "#ffffff";
        pincel.fillRect(0, 0, tela.width, tela.height);
        dados = tela.toDataURL("image/jpeg", 0.88);
      }
      lista.push({ tela, dados: dados.split(",")[1] });
    } catch {
      avisar(`${arquivo.name || "O arquivo"} não é uma imagem que eu consiga abrir.`, true);
    }
  }
  anexos.set(id, lista);
  if (aberta?.id === id && aberta.escrever) desenharEscrever();
}

function desenharEscrever() {
  const c = aberta, p = c.pendente, trabalhando = c.estado === "trabalhando", fim = c.estado === "encerrada";
  c.pensando.hidden = !trabalhando;
  c.apagar.hidden = !fim;
  const partes = [];
  const entradas = {};
  const responder = async (dados) => {
    c.escrever.querySelectorAll("button, input, textarea").forEach((x) => (x.disabled = true));
    const r = await pedir("conversa_responder", { id: c.id, pergunta: p.n, ...dados });
    if (r.erro && aberta === c) desenharEscrever();
    return !r.erro;
  };
  if (fim) {
    partes.push(el("div", { classe: "pergunta botoes" },
      botao("Continuar este card", () => pedir("conversa_continuar", { id: c.id }), "principal", { disabled: !estado.resolver })));
  } else if (p) {
    const enviarCampos = (b) => responder({ botao: b.id, campos: Object.fromEntries(Object.entries(entradas).map(([k, i]) => [k, i.value])) });
    const grupos = [...new Set(p.campos.map((x) => x.grupo))];
    const formulario = el("form", { classe: "pergunta", onsubmit: (e) => {
      e.preventDefault();
      const principal = p.botoes.find((b) => b.estilo === "principal");
      if (principal) enviarCampos(principal);
    } },
      p.campos.length > 0 && el("div", { classe: "campos" }, grupos.map((g) => el("fieldset", {}, g && el("legend", {}, g),
        p.campos.filter((x) => x.grupo === g).map((x) => {
          const lista = `lista-${x.id}`, erro = `erro-${x.id}`;
          entradas[x.id] = el("input", { value: x.valor, list: x.opcoes.length ? lista : null, spellcheck: "false", autocomplete: "off",
            "aria-invalid": x.erro ? "true" : null, "aria-describedby": x.erro ? erro : null });
          return el("label", {}, x.rotulo, entradas[x.id],
            x.opcoes.length > 0 && el("datalist", { id: lista }, x.opcoes.map((o) => el("option", { value: o }))),
            x.erro && el("span", { classe: "problema", id: erro }, x.erro));
        })))),
      el("div", { classe: "botoes" }, p.botoes.map((b) => botao(b.texto, () => enviarCampos(b), b.estilo))));
    partes.push(formulario);
  }
  if (!fim && (trabalhando || p?.texto)) {
    const podeEscrever = !trabalhando;
    const caixa = el("textarea", { rows: "1", "aria-label": "Mensagem para o Claude",
      placeholder: podeEscrever ? p.texto : "Espere o Claude terminar ou interrompa" });
    caixa.value = rascunhos.get(c.id) || "";
    const acao = podeEscrever
      ? el("button", { type: "button", classe: "enviar", "aria-label": "Enviar", title: "Enviar" }, icone("enviar"))
      : el("button", { type: "button", classe: "enviar", "aria-label": "Interromper o Claude", title: "Interromper",
        onclick: () => pedir("conversa_parar", { id: c.id }) }, icone("parar"));
    const imagens = anexos.get(c.id) || [];
    const arquivo = el("input", { type: "file", accept: "image/*", multiple: true, hidden: true, onchange: (e) => anexar(c.id, e.target.files) });
    const ferramenta = (nome, rotulo, aoClicar) => el("button", { type: "button", classe: "icone", "aria-label": rotulo, title: rotulo, disabled: !podeEscrever, onclick: aoClicar }, icone(nome));
    const escolher = async (e) => {
      e.currentTarget.disabled = true;
      await pedir("conversa_pasta", { id: c.id });
      if (aberta === c) desenharEscrever();
    };
    const barra = el("div", { classe: "barra" }, arquivo,
      ferramenta("imagem", "Enviar imagem", () => arquivo.click()),
      ferramenta("pasta", "Dar uma pasta como contexto", escolher),
      el("div", { classe: "fichas" }, (c.pastas || []).map((p) => el("div", { classe: "ficha", title: `${p}\nO Claude só pode ler.` },
        el("span", {}, p.split(/[\\/]/).filter(Boolean).pop()),
        el("button", { type: "button", "aria-label": `Tirar ${p}`, disabled: !podeEscrever, onclick: () => pedir("conversa_tirar_pasta", { id: c.id, pasta: p }) }, icone("fechar"))))),
      medidor(c.medida), acao);
    const ajustar = () => {
      caixa.style.height = "auto";
      caixa.style.height = `${caixa.scrollHeight}px`;
      rascunhos.set(c.id, caixa.value);
      if (podeEscrever) acao.disabled = !caixa.value.trim() && !imagens.length;
    };
    const enviar = async () => {
      const texto = caixa.value.trim();
      if (!podeEscrever || (!texto && !imagens.length)) return;
      rascunhos.delete(c.id);
      anexos.delete(c.id);
      if (await responder({ texto, imagens: imagens.map((i) => i.dados) })) return;
      rascunhos.set(c.id, texto);
      anexos.set(c.id, imagens);
      if (aberta === c) desenharEscrever();
    };
    if (podeEscrever) acao.addEventListener("click", enviar);
    caixa.addEventListener("input", ajustar);
    caixa.addEventListener("paste", (e) => {
      if (!podeEscrever || !e.clipboardData.files.length) return;
      e.preventDefault();
      anexar(c.id, e.clipboardData.files);
    });
    caixa.addEventListener("keydown", (e) => {
      if (e.key === "Enter" && !e.shiftKey && !e.isComposing) { e.preventDefault(); enviar(); }
    });
    partes.push(el("div", { classe: "caixa" },
      imagens.length > 0 && el("div", { classe: "miniaturas" }, imagens.map((i) => el("div", { classe: "miniatura" }, i.tela,
        el("button", { type: "button", "aria-label": "Tirar imagem", disabled: !podeEscrever, onclick: () => {
          anexos.set(c.id, imagens.filter((x) => x !== i));
          desenharEscrever();
        } }, icone("fechar"))))),
      caixa, barra));
    c.escrever.replaceChildren(...partes, el("p", { classe: "dica" }, "O Claude pode errar. Confira o plano e as alterações antes de enviar."));
    ajustar();
    if (podeEscrever && !document.querySelector("dialog[open]")) caixa.focus({ preventScroll: true });
  } else c.escrever.replaceChildren(...partes);
  if (c.mensagens) rolarParaOFim();
}

// --- markdown: só o que o Claude costuma usar ---

function emLinha(texto) {
  return texto.split(/(`[^`\n]+`|\*\*[^*\n]+\*\*)/).filter(Boolean).map((t) =>
    t.length > 2 && t.startsWith("`") && t.endsWith("`") ? el("code", {}, t.slice(1, -1))
      : t.length > 4 && t.startsWith("**") && t.endsWith("**") ? el("strong", {}, t.slice(2, -2)) : t);
}

function markdown(texto) {
  const saida = [], linhas = texto.split("\n");
  let paragrafo = [];
  const fechar = () => {
    if (paragrafo.length) saida.push(el("p", {}, ...paragrafo.flatMap((l, i) => [i ? el("br") : null, ...emLinha(l)])));
    paragrafo = [];
  };
  for (let i = 0; i < linhas.length; i++) {
    const l = linhas[i];
    if (l.trimStart().startsWith("```")) {
      fechar();
      const codigo = [];
      while (++i < linhas.length && !linhas[i].trimStart().startsWith("```")) codigo.push(linhas[i]);
      saida.push(el("pre", {}, el("code", {}, codigo.join("\n"))));
    } else if (/^#{1,6}\s/.test(l)) {
      fechar();
      saida.push(el("h3", {}, ...emLinha(l.replace(/^#+\s+/, ""))));
    } else if (/^\s*([-*•]|\d+[.)])\s/.test(l)) {
      fechar();
      const numerada = /^\s*\d/.test(l), lista = el(numerada ? "ol" : "ul", numerada ? { start: parseInt(l, 10) } : {});
      const item = /^\s*([-*•]|\d+[.)])\s+(.*)$/;
      for (; i < linhas.length && item.test(linhas[i]) && /^\s*\d/.test(linhas[i]) === numerada; i++)
        lista.append(el("li", {}, ...emLinha(linhas[i].match(item)[2])));
      i--;
      saida.push(lista);
    } else if (!l.trim()) fechar();
    else paragrafo.push(l);
  }
  fechar();
  return saida;
}

// --- ajustes ---

function desenharAjustes() {
  const tema = (id, nome, ...cores) => el("button", { type: "button", "aria-pressed": String(estado.tema === id),
    onclick: () => pedir("tema", { tema: id }) },
    el("span", { classe: "amostra", "aria-hidden": "true" }, cores.map((c) => el("i", { classe: c }))), nome);
  trocarPrincipal(el("div", { classe: "pagina" }, el("div", { classe: "ajustes" },
    el("header", {}, el("h1", {}, "Ajustes"), el("p", { classe: "sub" }, `Ikhnaie ${estado.versao}`)),
    el("section", {}, el("h2", {}, "Aparência"), el("p", {}, "Vale para esta janela, os popups e o ícone."),
      el("div", { classe: "temas" }, tema("claro", "Claro", "c"), tema("escuro", "Escuro", "e"), tema("sistema", "Igual ao Windows", "c", "e"))),
    el("section", {}, el("h2", {}, "Monitoramento"), el("p", {}, estado.pausado
      ? "Está pausado: você não recebe avisos. Os cards que chegarem aparecem quando retomar."
      : "O Jira é consultado em segundo plano, mesmo com esta janela fechada."),
      el("div", { classe: "botoes" },
        botao(estado.pausado ? "Retomar" : "Pausar", () => pedir(estado.pausado ? "retomar" : "pausar"), estado.pausado ? "principal" : ""),
        botao("Testar popup", () => pedir("testar")))),
    el("section", {}, el("h2", {}, "Configuração"), el("p", {}, "Acesso ao Jira, boards, alertas e pasta dos repositórios. As mudanças valem ao salvar o arquivo."),
      el("div", { classe: "botoes" }, botao("Abrir configuração", () => pedir("config")), botao("Aplicar agora", () => pedir("recarregar")))),
    el("section", {}, el("h2", {}, "Atividade"), el("p", {}, "O que aconteceu nesta sessão."),
      el("ul", { classe: "eventos", id: "eventos" }, logs.map(linhaDeLog)),
      el("div", { classe: "botoes" }, botao("Abrir pasta de logs", () => pedir("logs")))),
    el("section", {}, el("h2", {}, "Encerrar"), el("p", {}, "Fechar a janela não encerra o Ikhnaie: ele continua na bandeja do Windows."),
      el("div", { classe: "botoes" }, botao("Encerrar o Ikhnaie", async () => {
        const ativa = conversas.some((c) => c.estado === "trabalhando");
        if (await confirmar("Encerrar o Ikhnaie?", ativa ? "O Claude está trabalhando e será interrompido. Você também deixa de receber avisos."
          : "Você deixa de receber avisos de cards até abrir de novo.", "Encerrar", true)) pedir("encerrar");
      }, "perigo"))))));
  const eventos = $("#eventos");
  eventos.scrollTop = eventos.scrollHeight;
}

const linhaDeLog = (l) => el("li", { classe: l.nivel }, el("time", {}, l.hora), el("span", {}, l.texto));

// --- navegação ---

function trocarPrincipal(novo) {
  const antes = $("#principal .pagina"), rolagem = antes && $("#principal").dataset.rota === location.hash ? antes.scrollTop : 0;
  $("#principal").dataset.rota = location.hash;
  $("#principal").replaceChildren(novo);
  if (rolagem && novo.classList.contains("pagina")) novo.scrollTop = rolagem;
}

function navegar() {
  if (!estado) return;
  const r = rota();
  if (r.nome !== "conversa") aberta = null;
  desenharLateral();
  desenharDetalhe();
  if (r.nome === "conversa") abrirConversa(r.alvo);
  else if (r.nome === "ajustes") desenharAjustes();
  else desenharBoard(+r.alvo);
}

function receber(msg) {
  switch (msg.tipo) {
    case "estado": {
      const anterior = estado && JSON.stringify(estado);
      estado = msg;
      if (anterior === JSON.stringify(msg)) return;
      aplicarTema();
      // A conversa não depende dos boards: redesenhar apagaria o que está sendo escrito
      if (rota().nome === "conversa" && aberta) desenharLateral();
      else navegar();
      break;
    }
    case "uso":
      uso = msg;
      desenharUso();
      break;
    case "conversas":
      conversas = msg.conversas;
      if (estado) desenharLateral();
      break;
    case "conversa": {
      const { tipo, pendente, versao, ...resumo } = msg;
      conversas = [resumo, ...conversas.filter((c) => c.id !== msg.id)].sort((a, b) => b.quando - a.quando);
      desenharLateral();
      desenharDetalhe();
      if (aberta?.id === msg.id) receberDaConversa(msg);
      break;
    }
    case "item":
      if (aberta?.id === msg.id) receberDaConversa(msg);
      break;
    case "log":
      logs = [...logs, msg].slice(-200);
      if ($("#eventos")) {
        $("#eventos").append(linhaDeLog(msg));
        $("#eventos").scrollTop = $("#eventos").scrollHeight;
      }
      break;
    case "ir":
      location.hash = msg.rota;
      break;
    case "fim":
      encerrado = true;
      fonte.close();
      trocarPrincipal(el("div", { classe: "pagina" }, el("div", { classe: "boas-vindas" }, el("span", { classe: "medalhao" }),
        el("h1", {}, "O Ikhnaie foi encerrado"), el("p", {}, "Para voltar a receber avisos, abra de novo pelo ícone."))));
      window.close();
  }
}

$("#trocar-tema").addEventListener("click", () => pedir("tema", { tema: estado.tema_em_uso === "escuro" ? "claro" : "escuro" }));
$("#uso").addEventListener("click", () => pedir("uso"));
$("#situacao").addEventListener("click", () => (estado.pausado ? pedir("retomar") : (location.hash = "ajustes")));
addEventListener("hashchange", navegar);
addEventListener("keydown", (e) => {
  if (e.key === "Escape" && cardAberto && !$("dialog[open]")) abrirCard(null);
});

const fonte = new EventSource("/eventos");
let primeira = true;
fonte.onopen = () => {
  logs = [];
  if (!primeira) aberta = null; // reconectou: a conversa é carregada de novo
  primeira = false;
};
fonte.onmessage = (e) => receber(JSON.parse(e.data));
