// Painel Arara no Rhino (4f4): uma página só, com um trilho de ícones (como o jifto) e uma
// página por tema: Cena, um por módulo e Otimização. O C# manda o estado inteiro
// (arara.receber({tipo: "estado", ...})) e depois só o que mudou; a página manda as ações
// (rotular, calcular, mudar um ajuste…) por arara.enviar(tipo, dados). Os ajustes ficam no
// .3dm (o C# guarda a config que a página manda). Nada aqui toca a geometria do Rhino.
"use strict";
const arara = (() => {
  // ---------------------------------------------------------------- temas (ordem do trilho)
  const TEMAS = [
    { id: "cena", nome: "Cena", sub: "Clima, local e o que é edifício, entorno e contexto. Só etiquetas: a geometria nunca é alterada." },
    { id: "materiais", nome: "Materiais", sub: "Biblioteca de construções, vidros e acabamentos (NBR 15220, LabEEE, CB3E). U, CT e atraso calculados pelo servidor; escolha para o edifício todo ou objeto a objeto." },
    { id: "sol_luz", nome: "Sol e luz", sub: "Radiação, fotovoltaico, horas de sol, luz natural (DA, sDA, UDI, ASE, DF) e ofuscamento." },
    { id: "termico", nome: "Térmico", sub: "Compacidade, WWR, ganho solar, UTCI, cargas, consumo, conforto." },
    { id: "vento", nome: "Vento", sub: "Vento de pedestre (K, Lawson), Cp das janelas e ventilação cruzada; LBM na GPU, leva minutos." },
    { id: "vistas", nome: "Vistas", sub: "Céu visível (SVF), vista para fora pelas janelas e linha de visada até pontos-alvo." },
    { id: "carbono_custo", nome: "Carbono e custo", sub: "Carbono incorporado e operacional, custo de construção, operação e ciclo de vida." },
    { id: "programa", nome: "Programa", sub: "Lote, índices urbanísticos e o programa de necessidades: áreas, adjacências e distâncias." },
    { id: "estrutura", nome: "Estrutura", sub: "FEM de barras: deslocamento, utilização, massa, energia e flambagem." },
    { id: "otimizacao", nome: "Otimização", sub: "Objetivos, restrições e genes; quem gera os projetos é o Grasshopper ou o próprio servidor (nativo), e a GPU avalia." },
  ];
  const ICONES = {
    cena: '<path d="M3 17l9 4 9-4M3 17V8l9-4 9 4v9M3 8l9 4 9-4M12 12v9"/>',
    materiais: '<path d="M4 3v18M8 3v18M16 3v18M20 3v18"/><path d="M8 7.5h8M8 12h8M8 16.5h8"/>',
    sol_luz: '<circle cx="12" cy="12" r="4"/><path d="M12 2v3M12 19v3M2 12h3M19 12h3M4.9 4.9l2.1 2.1M17 17l2.1 2.1M4.9 19.1L7 17M17 7l2.1-2.1"/>',
    termico: '<path d="M10 4a2 2 0 014 0v10a4 4 0 11-4 0z"/><path d="M12 9v7"/>',
    vento: '<path d="M3 8h11a3 3 0 10-3-3"/><path d="M3 12h16a3 3 0 11-3 3"/><path d="M3 16h7"/>',
    carbono_custo: '<path d="M5 19C5 9 11 4 20 4c0 9-5 15-15 15z"/><path d="M5 19L13 11"/>',
    programa: '<circle cx="7" cy="8" r="4"/><circle cx="17" cy="7" r="3"/><circle cx="14" cy="17" r="4"/><path d="M10.5 10l1.5 3.5M15.5 9.8L15 13"/>',
    estrutura: '<path d="M2 18h20M2 18l5-10 5 10 5-10 5 10M7 8h10"/>',
    vistas: '<path d="M2 12s4-7 10-7 10 7 10 7-4 7-10 7S2 12 2 12z"/><circle cx="12" cy="12" r="3"/>',
    otimizacao: '<path d="M4 4v16h16"/><path d="M7 7c1 6 5 9 11 10"/><circle cx="8.5" cy="11" r="1.3"/><circle cx="12" cy="14.5" r="1.3"/><circle cx="16" cy="16.3" r="1.3"/>',
  };
  const ROTULOS = {
    automatico: { nome: "Automático", cor: "#E1DCCD", dica: "faces pela normal: parede, cobertura, piso" },
    fachada: { nome: "Fachada", cor: "#E1DCCD" }, vidro: { nome: "Vidro", cor: "#6EAAE6" },
    cobertura: { nome: "Cobertura", cor: "#BE785A" }, piso: { nome: "Piso", cor: "#AAAAAA" },
    interno: { nome: "Interno", cor: "#E6E6E6" },
    entorno: { nome: "Entorno", cor: "#96C37D", dica: "chão e praças: UTCI e perda de sol" },
    contexto: { nome: "Contexto", cor: "#96969B", dica: "só faz sombra" },
    lote: { nome: "Lote", cor: "#E30613" }, barra: { nome: "Barra", cor: "#6D5F8A" },
    apoio: { nome: "Apoio", cor: "#1E1E1E" }, carga: { nome: "Carga", cor: "#E0782F" },
  };
  const NIVEIS = [["rapido", "Rápido"], ["padrao", "Padrão"], ["validacao", "Validação"]];
  const LENTAS = ["sol_luz.ga", "sol_luz.medi_horas", "termico.utci_conforto_local", "termico.utci_calor_local", "termico.utci_frio_local"];
  const SECOES = ["RO48.3/3.2", "RO60.3/3.2", "RO76.1/3.2", "RO88.9/4", "RO114.3/4", "RO139.7/5", "RO168.3/6"];
  const CORES_USO = ["#2E5EAA", "#E0782F", "#3E8E5E", "#F0B400", "#6D5F8A", "#C8553D", "#5BA3B5", "#8C8A85", "#B5179E", "#7A9A3A"];

  // ---------------------------------------------------------------- estado (vem do C#)
  const estado = {
    pagina: "cena",
    servidor: { ok: false, texto: "servidor desligado" },
    catalogo: { metricas: {}, campos: {} },
    paletas: [],
    cena: { epw: "", local: null, unidades: "m", rotulos: {}, mostrar: true, selecionados: 0 },
    config: {},
    resultados: {},
    calculando: {},
    otimizacao: { hospedeiros: [], escolhido: null, genes: [], rodando: false, progresso: null, sel: null,
                  modo: "gh", geradores: [], fixas: {}, solucao: null },
    materiais: null,       // 4g6: GET /materiais (o C# busca quando a aba Materiais abre)
  };
  const ui = { graf: "conv", paletaAberta: null, modoDiagrama: "mover", origem: null, ligSel: null, rolagem: {} };

  // ---------------------------------------------------------------- ponte com o C#
  let contador = 0;
  function enviar(tipo, dados) {
    const txt = JSON.stringify(Object.assign({ tipo }, dados || {}));
    if (window.eto && typeof window.eto.postMessage === "function") window.eto.postMessage(txt);
    else if (window.maquete) window.maquete.receber(JSON.parse(txt));
    else document.title = "arara:" + (++contador) + ":" + txt;   // alternativa (DocumentTitleChanged)
  }

  function receber(msg) {
    if (typeof msg === "string") msg = JSON.parse(msg);
    switch (msg.tipo) {
      case "estado": Object.assign(estado, msg.estado); desenhar(); break;
      case "cena": estado.cena = msg.cena; if (estado.pagina === "cena" || msg.redesenhar) desenhar(); else barra(); break;
      case "servidor": estado.servidor = msg.servidor; barra(); break;
      case "calculando": estado.calculando[msg.modulo] = true; desenhar(); break;
      case "resultado":
        delete estado.calculando[msg.modulo];
        estado.resultados[msg.modulo] = msg.resultado;
        desenhar(); break;
      case "otimizacao": Object.assign(estado.otimizacao, msg.otimizacao); if (estado.pagina === "otimizacao") desenhar(); break;
      case "progresso":
        estado.otimizacao.progresso = msg.progresso; estado.otimizacao.rodando = !!msg.rodando;
        if (estado.pagina === "otimizacao") { grafico(); barraOtim(); } barra(); break;
      case "config": estado.config[msg.modulo] = msg.config; desenhar(); break;
      case "erro": estado.erro = msg.texto; barra(); break;
      case "aviso": estado.erro = null; estado.servidor = Object.assign({}, estado.servidor, { texto: msg.texto }); barra(); break;
      case "materiais": estado.materiais = msg.materiais; if (estado.pagina === "materiais" || estado.pagina === "otimizacao") desenhar(); break;
      case "solucao_nativa": estado.otimizacao.solucao = msg.nome; if (estado.pagina === "otimizacao") solucao(); break;
    }
  }

  // ---------------------------------------------------------------- utilidades
  function h(tag, props, ...filhos) {
    const e = document.createElement(tag);
    for (const [k, v] of Object.entries(props || {})) {
      if (v === undefined || v === null || v === false) continue;
      if (k.startsWith("on")) e.addEventListener(k.slice(2), v);
      else if (k === "html") e.innerHTML = v;
      else if (k === "style" && typeof v === "object") Object.assign(e.style, v);
      else if (k === "valor") e.value = v;
      else if (k === "marcado") e.checked = !!v;
      else e.setAttribute(k, v === true ? "" : v);
    }
    for (const f of filhos.flat(9)) if (f !== null && f !== undefined && f !== false)
      e.append(f instanceof Node ? f : document.createTextNode(String(f)));
    return e;
  }
  const svgNS = "http://www.w3.org/2000/svg";
  function s(tag, props, ...filhos) {
    const e = document.createElementNS(svgNS, tag);
    for (const [k, v] of Object.entries(props || {})) {
      if (v === undefined || v === null) continue;
      if (k.startsWith("on")) e.addEventListener(k.slice(2), v); else e.setAttribute(k, v);
    }
    for (const f of filhos.flat()) if (f !== null && f !== undefined) e.append(f instanceof Node ? f : document.createTextNode(String(f)));
    return e;
  }
  const fmt = (x, casas) => {
    if (x === null || x === undefined || Number.isNaN(x)) return "—";
    const a = Math.abs(x);
    const c = casas !== undefined ? casas : a >= 1000 ? 0 : a >= 100 ? 1 : a >= 10 ? 2 : 3;
    return x.toLocaleString("pt-BR", { minimumFractionDigits: 0, maximumFractionDigits: c });
  };
  const tema = () => TEMAS.find(t => t.id === estado.pagina);
  function cfg(mod) {
    if (!estado.config[mod]) estado.config[mod] = {};
    return estado.config[mod];
  }
  /** muda um ajuste e avisa o C# (que guarda no .3dm) */
  function mudar(mod, chave, valor, redesenhar) {
    cfg(mod)[chave] = valor;
    enviar("config", { modulo: mod, chave, valor });
    if (redesenhar) desenhar();
  }
  function metricasDe(mod) {
    return Object.entries(estado.catalogo.metricas[mod] || {}).map(([k, m]) => Object.assign({ chave: mod + "." + k, nome: k }, m));
  }
  function secao(titulo, conteudo, acoes) {
    return h("section", {}, h("h2", {}, titulo, acoes ? h("span", { class: "acoes" }, acoes) : null), conteudo);
  }
  function dobravel(titulo, conteudo, aberto, chave) {
    const d = h("details", { open: (chave && ui.rolagem["d:" + chave] !== undefined ? ui.rolagem["d:" + chave] : aberto) || null },
      h("summary", {}, h("h2", {}, titulo)), conteudo);
    if (chave) d.addEventListener("toggle", () => { ui.rolagem["d:" + chave] = d.open; });
    return h("section", {}, d);
  }
  function segmentado(opcoes, atual, aoMudar) {
    return h("div", { class: "seg" }, opcoes.map(([v, t]) =>
      h("button", { class: v === atual ? "ativo" : null, onclick: () => aoMudar(v) }, t)));
  }
  function campoNum(valor, aoMudar, props) {
    return h("input", Object.assign({ type: "number", valor: valor ?? "", step: "any",
      onchange: e => aoMudar(e.target.value === "" ? null : Number(e.target.value)) }, props || {}));
  }
  function campoTxt(valor, aoMudar, props) {
    return h("input", Object.assign({ type: "text", valor: valor ?? "", onchange: e => aoMudar(e.target.value) }, props || {}));
  }

  // ---------------------------------------------------------------- paletas
  function achaPaleta(id) {
    if (id && id.startsWith("Otimiza / ")) id = "Arara / " + id.slice(10);   // nome antigo do grupo
    for (const g of estado.paletas) for (const p of g.paletas) if (g.grupo + " / " + p.nome === id) return p;
    return estado.paletas[0] && estado.paletas[0].paletas[0];
  }
  const hex = c => [1, 3, 5].map(i => parseInt(c.slice(i, i + 2), 16));
  const css = c => "rgb(" + c.join(",") + ")";
  /** cor em t ∈ [0, 1], com faixas e inverter (mesma regra do Paletas.cs, aproximada para a tela) */
  function corT(p, t, pc) {
    pc = pc || {};
    if (pc.inverter) t = 1 - t;
    let paradas = p.cores.map(([x, c]) => [x, hex(c)]);
    if (pc.cores && pc.cores.length >= 2) paradas = pc.cores.map((c, i) => [i / (pc.cores.length - 1), hex(c)]);
    const degraus = p.degraus && !(pc.cores && pc.cores.length);
    if (pc.faixas > 1) t = Math.min(Math.floor(t * pc.faixas), pc.faixas - 1) / (pc.faixas - 1);
    t = Math.max(0, Math.min(1, t));
    for (let i = 1; i < paradas.length; i++) {
      const [x0, c0] = paradas[i - 1], [x1, c1] = paradas[i];
      if (t <= x1 || i === paradas.length - 1) {
        if (degraus && !(pc.faixas > 1)) return c0;
        const f = x1 > x0 ? Math.max(0, Math.min(1, (t - x0) / (x1 - x0))) : 0;
        return c0.map((a, k) => Math.round(a + (c1[k] - a) * f));
      }
    }
    return paradas[paradas.length - 1][1];
  }
  function gradienteCss(p, pc) {
    const n = 48, partes = [];
    for (let i = 0; i <= n; i++) partes.push(css(corT(p, i / n, pc)) + " " + (100 * i / n).toFixed(1) + "%");
    return "linear-gradient(90deg," + partes.join(",") + ")";
  }

  // ---------------------------------------------------------------- trilho
  function trilho() {
    const nav = document.getElementById("trilho");
    nav.innerHTML = "";
    TEMAS.forEach((t, i) => {
      const b = h("button", { class: t.id === estado.pagina ? "ativo" : null, title: t.nome,
        onclick: () => { ui.rolagem[estado.pagina] = document.getElementById("pagina").scrollTop;
          estado.pagina = t.id; enviar("pagina", { pagina: t.id }); desenhar(); } });
      b.innerHTML = '<span class="cor" style="background:var(--t-' + t.id + ')"></span><svg viewBox="0 0 24 24">' + ICONES[t.id] + "</svg>";
      b.append(h("span", { class: "n" }, String(i).padStart(2, "0")));
      nav.append(b);
      if (t.id === "materiais") nav.append(h("div", { style: { height: "1px", background: "#3a3a3a", margin: "4px 10px" } }));
      if (i === TEMAS.length - 2) nav.append(h("div", { class: "espaco" }));
    });
  }

  function barra() {
    const e = document.getElementById("estado");
    const ponto = e.querySelector(".ponto");
    const ocupado = Object.keys(estado.calculando).length > 0 || estado.otimizacao.rodando;
    ponto.className = "ponto" + (ocupado ? " ocupado" : estado.servidor.ok ? " ok" : "");
    let t = estado.erro ? "Erro: " + estado.erro : estado.servidor.texto;
    if (Object.keys(estado.calculando).length) t = "calculando " + Object.keys(estado.calculando).map(m => TEMAS.find(x => x.id === m).nome).join(", ") + "…";
    document.getElementById("estado-texto").textContent = t;
    document.getElementById("estado-dir").textContent = estado.cena.selecionados ? estado.cena.selecionados + " selecionado(s)" : "";
  }

  // ---------------------------------------------------------------- página
  function desenhar() {
    trilho();
    const t = tema();
    const pag = document.getElementById("pagina");
    const rol = pag.scrollTop;
    pag.innerHTML = "";
    document.documentElement.style.setProperty("--tema", "var(--t-" + t.id + ")");
    pag.append(h("div", { class: "cab" },
      h("div", { class: "indice" }, String(TEMAS.indexOf(t)).padStart(2, "0") + " / " + String(TEMAS.length - 1).padStart(2, "0")),
      h("h1", {}, t.nome), h("div", { class: "fio" }), h("p", {}, t.sub)));
    const especial = { cena: paginaCena, materiais: paginaMateriais, programa: paginaPrograma, otimizacao: paginaOtimizacao }[t.id];
    if (especial) especial(pag); else paginaModulo(pag, t.id);
    pag.scrollTop = rol;
    barra();
  }

  // ================================================================ CENA
  function paginaCena(pag) {
    const c = estado.cena, l = c.local;
    pag.append(secao("Clima", [
      l ? h("div", {}, h("div", { style: { fontSize: "23px", fontWeight: 700, letterSpacing: "-.01em" } }, l.cidade),
            h("div", { class: "nota", style: { marginTop: "2px" } }, [l.estado, l.pais].filter(Boolean).join(" · ") + " · lat " + fmt(l.lat, 3) + "° · lon " +
              fmt(l.lon, 3) + "° · UTC" + (l.fuso >= 0 ? "+" : "") + fmt(l.fuso, 1) + " · " + fmt(l.alt, 0) + " m"))
        : h("div", { class: "nota" }, "Nenhum EPW escolhido."),
      h("div", { class: "nota", style: { wordBreak: "break-all" } }, c.epw || ""),
      h("div", { class: "acoes-linha" }, h("button", { class: "btn", onclick: () => enviar("escolher_epw") }, "Escolher EPW…")),
    ]));
    const grupo = (titulo, chaves) => [h("div", { class: "rotulo", style: { marginTop: "8px" } }, titulo),
      h("div", { class: "rotulos" }, chaves.map(k => h("button", { title: ROTULOS[k].dica || "", onclick: () => enviar("rotular", { rotulo: k }) },
        h("span", { class: "amostra", style: { background: ROTULOS[k].cor } }), ROTULOS[k].nome)))];
    pag.append(secao("Marcar a seleção como", [
      h("p", { class: "nota", style: { marginTop: 0 } }, "Selecione objetos no Rhino e clique num rótulo. Fica só uma etiqueta no objeto (",
        h("b", {}, "arara.rotulo"), "); Ctrl+Z desfaz."),
      grupo("Edifício analisado", ["automatico", "fachada", "vidro", "cobertura", "piso", "interno"]),
      grupo("Arredores", ["entorno", "contexto"]),
      h("div", { class: "acoes-linha" },
        h("button", { class: "btn", onclick: () => enviar("limpar_rotulo") }, "Tirar o rótulo da seleção")),
    ]));
    const linhas = Object.entries(ROTULOS).filter(([k]) => c.rotulos[k]).map(([k, r]) => {
      const x = c.rotulos[k];
      return h("tr", {}, h("td", {}, h("span", { class: "amostra", style: { background: r.cor, marginRight: "7px" } }), r.nome),
        h("td", { class: "num" }, x.n), h("td", { class: "num" }, fmt(x.area, 1)),
        h("td", { class: "num" }, h("button", { class: "icone-btn", title: "selecionar no Rhino", onclick: () => enviar("selecionar", { rotulo: k }) }, "⌖")));
    });
    const tot = Object.values(c.rotulos).reduce((a, x) => [a[0] + x.n, a[1] + x.area], [0, 0]);
    pag.append(secao("Cena", [
      linhas.length ? h("table", {}, h("tr", {}, h("th", {}, "rótulo"), h("th", { class: "num" }, "objetos"), h("th", { class: "num" }, "área m²"), h("th", {})),
          linhas, h("tr", { class: "total" }, h("td", {}, "Total"), h("td", { class: "num" }, tot[0]), h("td", { class: "num" }, fmt(tot[1], 1)), h("td", {})))
        : h("div", { class: "nota" }, "Nenhum objeto marcado ainda."),
      h("label", { class: "marca", style: { marginTop: "10px" } },
        h("input", { type: "checkbox", marcado: c.mostrar, onchange: e => enviar("mostrar_rotulos", { sim: e.target.checked }) }),
        "Mostrar os rótulos na vista (cores acima)"),
      (c.avisos || []).map(a => h("div", { class: "aviso" }, a)),
      h("p", { class: "nota" }, "Objetos escondidos, trancados ou em layer desligada ", h("b", {}, "continuam"),
        " na cena: a cena é lida pelas etiquetas, não pela visibilidade. Unidades do modelo: " + c.unidades + "."),
    ]));
    pag.append(geral());
  }

  /** ajustes comuns a todos os temas (opcoes do GH: porta, malha, caso) */
  function geral() {
    const g = cfg("geral");
    return dobravel("Servidor e malha", h("div", { class: "campos" },
      h("label", {}, "Porta"), campoNum(g.porta ?? 8765, v => mudar("geral", "porta", v)),
      h("label", {}, "Malha dos Breps"), h("select", { onchange: e => mudar("geral", "malha", e.target.value) },
        [["minima", "mínima (faces planas inteiras)"], ["rapida", "rápida"], ["padrao", "padrão"], ["qualidade", "qualidade"]]
          .map(([v, t]) => h("option", { value: v, selected: (g.malha || "minima") === v || null }, t))),
      h("label", {}, "Caso (gravar)"), campoTxt(g.caso, v => mudar("geral", "caso", v), { placeholder: "vazio = não grava" }),
      h("label", {}, "Pasta do projeto"), campoTxt(g.raiz, v => mudar("geral", "raiz", v), { placeholder: "automática" })), false, "geral");
  }

  // ================================================================ MATERIAIS (4g6)
  const ELEMENTOS = [["parede", "Parede"], ["cobertura", "Cobertura"], ["piso_solo", "Piso solo"], ["piso_interno", "Piso int."],
                     ["vidro", "Vidro"], ["acabamento", "Chão"]];
  const POR_OBJETO = { parede: "fachada", cobertura: "cobertura" };
  // cor de cada categoria de material na miniatura (corte da parede, de fora para dentro)
  const CORES_CAT = { argamassas: "#CFC6B8", ceramica: "#B5654A", concreto: "#9C9A94", fibrocimento: "#B9B4AA", gesso: "#ECE8E0",
    isolantes: "#E8C547", madeiras: "#A87B4F", metais: "#7F8C99", plasticos: "#6EA0B8", vidros: "#9CC6E0", ashrae: "#8C8A85", outro: "#777" };
  const GRUPOS = { brasileira: "Brasileiras · padrão (NBR 15220-2, LabEEE)", honeybee: "Honeybee · genéricas (as da validação 4b)",
    ashrae: "ASHRAE · EUA (sem α nem fator de carbono: ficam fora do gene)", cb3e: "CB3E/ABIVIDRO · vidros do mercado brasileiro",
    energyplus: "EnergyPlus/LBNL", chao: "Chão · entra no UTCI do entorno (refletância do solo)",
    pele: "Pele · α e ε da NBR 15220-2 (as construções já levam a sua)" };
  ui.matEl = ui.matEl || "parede"; ui.matSel = ui.matSel || {}; ui.matBusca = ui.matBusca || "";

  function itensMat(el) {
    const m = estado.materiais;
    if (!m) return [];
    return el === "acabamento" ? m.acabamentos : (m.elementos[el] || []);
  }
  function achaMat(el, id) { return itensMat(el).find(x => x.id === id); }
  /** nome de um id da biblioteca em qualquer elemento (genes, resumo) */
  function nomeMat(id) {
    if (id === "padrao") return "padrão da biblioteca";
    for (const [el] of ELEMENTOS) { const x = achaMat(el, id); if (x) return x.nome; }
    return id;
  }
  /** escolha do edifício todo: a da aba (seção "materiais") ou o padrão */
  function escolhaMat(el) {
    const c = cfg("materiais");
    if (el === "acabamento") return (c.acabamentos || {}).entorno || null;
    return (c.construcoes || {})[el] || (estado.materiais ? estado.materiais.padroes[el] : null);
  }
  function miniatura(x, W, H) {
    const svg = s("svg", { width: W, height: H, viewBox: "0 0 " + W + " " + H, style: "display:block;flex:none" });
    if (x.camadas) {
      const tot = x.camadas.reduce((a, k) => a + Math.max(k.e, 0.004), 0);
      let px = 0;
      for (const k of x.camadas) {
        const w = Math.max(1.5, W * Math.max(k.e, 0.004) / tot);
        const ar = k.categoria === "ar";
        svg.append(s("rect", { x: px, y: 0, width: w, height: H, fill: ar ? "#2b2b2b" : (CORES_CAT[k.categoria] || CORES_CAT.outro),
          stroke: "#3B3B3A", "stroke-width": 0.5 }, s("title", {}, k.nome + " · " + fmt(100 * k.e, 1) + " cm")));
        px += w;
      }
    } else if (x.tau_vis !== undefined) {
      svg.append(s("rect", { x: 0, y: 0, width: W, height: H, fill: "#6EAAE6", "fill-opacity": 0.25 + 0.6 * (1 - x.tau_vis), stroke: "#9CC6E0" }));
    } else {
      const g = Math.round(255 * (x.grupo === "chao" ? x.rho_solo : 1 - x.alfa));
      svg.append(s("rect", { x: 0, y: 0, width: W, height: H, fill: "rgb(" + g + "," + g + "," + g + ")", stroke: "#595957" }));
    }
    return svg;
  }

  function paginaMateriais(pag) {
    const m = estado.materiais;
    if (!m) {
      if (!ui.matPedido) { ui.matPedido = true; enviar("materiais_catalogo"); }
      pag.append(secao("Biblioteca", [h("div", { class: "nota" }, "Carregando a biblioteca do servidor (liga sozinho)…"),
        h("div", { class: "acoes-linha" }, h("button", { class: "btn", onclick: () => enviar("materiais_catalogo") }, "Tentar de novo"))]));
      return;
    }
    const c = cfg("materiais"), peles = estado.cena.peles || {};
    // resumo: o que o edifício usa hoje
    const linhas = ELEMENTOS.map(([el, nome]) => {
      const id = escolhaMat(el), x = id ? achaMat(el, id) : null;
      const proprio = el === "acabamento" ? !!id : !!(c.construcoes || {})[el];
      const n = Object.entries(peles).filter(([k]) => k.startsWith((el === "acabamento" ? "acabamento" : el) + ":")).reduce((a, [, v]) => a + v, 0);
      return h("tr", { style: { cursor: "pointer" }, onclick: () => { ui.matEl = el; desenhar(); } },
        h("td", {}, nome), h("td", {}, x ? x.nome : (el === "acabamento" ? "padrão (ρ 0,25)" : "—"),
          proprio ? null : h("span", { class: "nota", style: { marginLeft: "6px" } }, "padrão")),
        h("td", { class: "num" }, n ? n + " obj." : ""));
    });
    pag.append(secao("O edifício usa", [h("table", {}, h("tr", {}, h("th", {}, "elemento"), h("th", {}, "construção"), h("th", { class: "num" }, "por objeto")), linhas),
      h("p", { class: "nota" }, "Vale para todo o edifício; a etiqueta de um objeto (fachada ou cobertura) manda sobre isto. Recalcule o Térmico e o Carbono para ver o efeito.")]));
    // lista do elemento
    const el = ui.matEl;
    const busca = ui.matBusca.trim().toLowerCase();
    let lista = itensMat(el).filter(x => !busca || (x.nome + " " + x.id + " " + (x.fonte || "")).toLowerCase().includes(busca));
    const total = lista.length, MAX = 80, mostrar = ui.matTodos ? lista : lista.slice(0, MAX);
    const escolha = escolhaMat(el), padrao = el === "acabamento" ? null : m.padroes[el];
    if (!ui.matSel[el]) ui.matSel[el] = escolha || (lista[0] && lista[0].id);
    const linha = x => {
      const sel = ui.matSel[el] === x.id;
      const cols = x.camadas || x.CT !== undefined ? [fmt(x.U, 2), fmt(x.CT, 0), fmt(x.atraso, 1)]
        : x.tau_vis !== undefined ? [fmt(x.U, 2), fmt(x.FS, 2), fmt(x.tau_vis, 2)] : [fmt(x.alfa, 2), fmt(x.epsilon, 2), fmt(x.rho_solo, 2)];
      return h("tr", { style: { cursor: "pointer", background: sel ? "var(--realce)" : null,
          boxShadow: x.id === escolha ? "inset 3px 0 0 var(--vermelho)" : null }, onclick: () => { ui.matSel[el] = x.id; desenhar(); } },
        h("td", { style: { width: "58px" } }, miniatura(x, 52, 12)),
        h("td", {}, x.nome, x.id === padrao ? h("span", { class: "tag", style: { marginLeft: "6px", fontSize: "10px", color: "var(--cinza)" } }, "PADRÃO") : null),
        cols.map(v => h("td", { class: "num" }, v)));
    };
    const cab = el === "vidro" ? ["U", "FS", "τ vis."] : el === "acabamento" ? ["α", "ε", "ρ chão"] : ["U", "CT", "atraso h"];
    const corpo = [];
    let grupo = null;
    for (const x of mostrar) {
      if (x.grupo !== grupo) { grupo = x.grupo; corpo.push(h("tr", {}, h("td", { colspan: 5, class: "rotulo", style: { paddingTop: "8px" } }, GRUPOS[grupo] || grupo))); }
      corpo.push(linha(x));
    }
    pag.append(secao("Biblioteca", [
      segmentado(ELEMENTOS, el, v => { ui.matEl = v; desenhar(); }),
      h("div", { style: { margin: "8px 0" } }, campoTxt(ui.matBusca, v => { ui.matBusca = v; desenhar(); }, { placeholder: "buscar (nome, id, fonte)…", style: { width: "100%" } })),
      h("table", {}, h("tr", {}, h("th", {}), h("th", {}, "nome"), cab.map(t => h("th", { class: "num" }, t))), corpo),
      total > mostrar.length ? h("div", { class: "acoes-linha" }, h("button", { class: "btn", onclick: () => { ui.matTodos = true; desenhar(); } },
        "Mostrar todos (" + total + ")")) : null,
      h("p", { class: "nota" }, m.materiais + " materiais na biblioteca. U em W/m²K, CT em kJ/m²K (NBR 15220-2); miniatura = corte, de fora (esquerda) para dentro."),
    ]));
    // detalhe do escolhido
    const x = achaMat(el, ui.matSel[el]);
    if (!x) return;
    const prop = (nome, v) => [h("label", {}, nome), h("div", { class: "num" }, v)];
    let campos;
    if (x.camadas) campos = [prop("U", fmt(x.U, 3) + " W/m²K"), prop("CT", fmt(x.CT, 0) + " kJ/m²K"), prop("Rt", fmt(x.Rt, 3) + " m²K/W"),
      prop("Atraso (NBR)", fmt(x.atraso, 1) + " h"), prop("Atraso (ISO 13786)", fmt(x.atraso_iso, 1) + " h"),
      prop("Amortecimento", fmt(x.decremento, 3)), prop("α externo", fmt(x.alfa_ext, 2)), prop("FSo", x.FSo === null ? "—" : fmt(x.FSo, 1) + " %"),
      prop("Espessura", fmt(100 * x.espessura, 1) + " cm")];
    else if (x.tau_vis !== undefined) campos = [prop("U", fmt(x.U, 2) + " W/m²K"), prop("Fator solar", fmt(x.FS, 3)),
      prop("τ visível", fmt(x.tau_vis, 3)), prop("ρ visível", fmt(x.rho_vis, 3))];
    else campos = [prop("α (absortância)", fmt(x.alfa, 2)), prop("ε (emissividade)", fmt(x.epsilon, 2)), prop("ρ do chão", fmt(x.rho_solo, 2))];
    const usar = el === "acabamento"
      ? () => mudar("materiais", "acabamentos", Object.assign({}, c.acabamentos || {}, { entorno: x.id }), true)
      : () => { const n = Object.assign({}, c.construcoes || {}); if (x.id === padrao) delete n[el]; else n[el] = x.id; mudar("materiais", "construcoes", n, true); };
    const voltar = el === "acabamento"
      ? () => { const n = Object.assign({}, c.acabamentos || {}); delete n.entorno; mudar("materiais", "acabamentos", n, true); }
      : () => { const n = Object.assign({}, c.construcoes || {}); delete n[el]; mudar("materiais", "construcoes", n, true); };
    const chave = (el === "acabamento" ? "acabamento" : el) + ":" + x.id, nObj = peles[chave] || 0;
    const porObjeto = el === "acabamento" || POR_OBJETO[el];
    pag.append(secao(x.nome, [
      x.camadas ? h("div", { style: { margin: "2px 0 8px" } }, miniatura(x, 300, 34)) : h("div", { style: { margin: "2px 0 8px" } }, miniatura(x, 300, 18)),
      h("div", { class: "campos" }, campos),
      x.camadas ? h("table", { style: { marginTop: "8px" } }, h("tr", {}, h("th", {}), h("th", {}, "camada (de fora para dentro)"), h("th", { class: "num" }, "e cm"),
          h("th", { class: "num" }, "λ"), h("th", { class: "num" }, "ρ"), h("th", { class: "num" }, "c")),
        x.camadas.map(k => h("tr", {}, h("td", {}, h("span", { class: "amostra", style: { background: k.categoria === "ar" ? "#2b2b2b" : (CORES_CAT[k.categoria] || CORES_CAT.outro) } })),
          h("td", {}, k.nome), h("td", { class: "num" }, fmt(100 * k.e, 1)),
          k.R !== undefined ? h("td", { class: "num", colspan: 3 }, "R " + fmt(k.R, 3)) :
            [h("td", { class: "num" }, fmt(k.lambda, 3)), h("td", { class: "num" }, fmt(k.rho, 0)), h("td", { class: "num" }, fmt(k.c, 0))]))) : null,
      h("p", { class: "nota" }, "id ", h("b", {}, x.id), x.fonte ? " · " + x.fonte : ""),
      h("div", { class: "acoes-linha" },
        h("button", { class: "btn" + (x.id === escolha ? "" : " destaque"), onclick: usar },
          el === "acabamento" ? "Usar em todo o entorno" : "Usar em todo o edifício"),
        (el === "acabamento" ? (c.acabamentos || {}).entorno : (c.construcoes || {})[el]) ? h("button", { class: "btn", onclick: voltar }, "Voltar ao padrão") : null),
      porObjeto ? h("div", { class: "acoes-linha" },
        h("button", { class: "btn", onclick: () => enviar(el === "acabamento" ? "atribuir_acabamento" : "atribuir_construcao", { elemento: el, id: x.id }) }, "Aplicar à seleção"),
        h("button", { class: "btn", onclick: () => enviar(el === "acabamento" ? "atribuir_acabamento" : "atribuir_construcao", { elemento: el, id: null }) }, "Tirar da seleção"),
        nObj ? h("button", { class: "btn", title: "selecionar no Rhino", onclick: () => enviar("selecionar_pele", { chave }) }, "⌖ " + nObj + " objeto(s)") : null) : null,
      porObjeto ? h("p", { class: "nota" }, el === "acabamento"
        ? "Por objeto: marque o chão do entorno (grama aqui, asfalto ali). Só a etiqueta arara.acabamento muda; Ctrl+Z desfaz."
        : "Por objeto: vale nas faces de " + POR_OBJETO[el] + " dos objetos escolhidos (num objeto Automático, nas faces daquele tipo). Só a etiqueta muda; Ctrl+Z desfaz.")
        : h("p", { class: "nota" }, el === "vidro" ? "O vidro muda o fator solar e a transmitância visível de todas as janelas (o Sol e luz usa a τ visível)."
          : "Pisos: só para o edifício todo (o RC tem um piso por zona)."),
    ]));
  }

  // ================================================================ MÓDULO (sol_luz, termico, carbono_custo, estrutura)
  function paginaModulo(pag, mod) {
    const c = cfg(mod);
    if (mod === "estrutura") pag.append(secao("Marcar a seleção como", [
      h("div", { class: "rotulos" }, ["barra", "apoio", "carga"].map(k => h("button", { onclick: () => enviar("rotular", { rotulo: k }) },
        h("span", { class: "amostra", style: { background: ROTULOS[k].cor } }), ROTULOS[k].nome))),
      h("p", { class: "nota" }, "Barras: linhas ou curvas (polilinhas viram segmentos). Apoios e cargas: pontos."),
    ]));
    pag.append(secaoMetricas(mod));
    pag.append(secao("Precisão", segmentado(NIVEIS, c.nivel || "rapido", v => mudar(mod, "nivel", v, true))));
    if (mod === "sol_luz" || mod === "termico") pag.append(secaoMateriais(mod));
    if (mod === "sol_luz") pag.append(secao("Período e céu", [
      h("div", { class: "campos" },
        h("label", {}, "Período"), campoTxt(c.periodo, v => mudar(mod, "periodo", v), { placeholder: "ano todo · ex.: 12-21 ou 12-21/03-19" }),
        h("label", {}, "Horas do dia"), campoTxt(c.horas, v => mudar(mod, "horas", v), { placeholder: "todas · ex.: 8-18" }),
        h("label", {}, "Céu (radiação)"), segmentado([["epw", "EPW"], ["limpo", "Limpo"], ["difuso", "Difuso"]], c.ceu || "epw", v => mudar(mod, "ceu", v, true)),
        h("label", {}, "Iluminância: hora"), campoTxt(c.hora_luz, v => mudar(mod, "hora_luz", v), { placeholder: "dd/mm hh · ex.: 21/03 12" }),
        h("label", {}, "Iluminância: céu"), segmentado([["epw", "EPW"], ["cie_encoberto", "CIE encoberto"]], c.ceu_luz || "epw", v => mudar(mod, "ceu_luz", v, true))),
      h("p", { class: "nota" }, "Período e horas valem para horas de sol e radiação (as datas são mm-dd). Um dia só também escolhe o dia das classes de plantio."),
    ]));
    if (mod === "termico") pag.append(secao("UTCI numa hora", [
      h("div", { class: "campos" },
        h("label", {}, "Hora"), campoTxt(c.utci_hora, v => mudar(mod, "utci_hora", v), { placeholder: "dd/mm hh · ex.: 15/01 15" })),
      h("p", { class: "nota" }, "Hora do campo utci_hora e da temperatura do chão (hh = início da hora: 09/12 12 = das 12h às 13h)."),
    ]));
    if (mod === "vistas") pag.append(secao("Alvos e alcance", [
      h("div", { class: "campos" },
        h("label", {}, "Alvos (m)"), campoTxt(c.alvos, v => mudar(mod, "alvos", v), { placeholder: "x,y,z; x,y,z" }),
        h("label", {}, "Alcance da vista (m)"), campoNum(c.distancia, v => mudar(mod, "distancia", v), { min: 1, step: 10, placeholder: "padrão do servidor" })),
      h("p", { class: "nota" }, "Alvos em metros, nos eixos do Rhino (x leste, y norte). A linha de visada conta de onde cada alvo é visto; o vidro é transparente."),
    ]));
    if (mod === "vento") pag.append(secao("Local", [
      h("div", { class: "campos" },
        h("label", {}, "Terreno"), segmentado([["campo", "Campo"], ["suburbio", "Subúrbio"], ["cidade", "Cidade"]], c.terreno || "cidade", v => mudar(mod, "terreno", v, true)),
        h("label", {}, "Direções"), campoNum(c.setores, v => mudar(mod, "setores", v), { min: 1, max: 36, step: 1, placeholder: "pelo nível: 4 · 8 · 16" }),
        h("label", {}, "Fração que abre"), campoNum(c.fracao_operavel, v => mudar(mod, "fracao_operavel", v), { min: 0.05, max: 1, step: 0.05, placeholder: "0,5" })),
      h("p", { class: "nota" }, "Terreno: rugosidade em volta do lote (leva o vento do aeroporto do EPW ao local). Uma simulação LBM por direção: no rápido, alguns minutos."),
    ]));
    if (mod === "vento") pag.append(secao("Visualização", [
      h("div", { class: "campos" },
        h("label", {}, "Direção (°)"), campoNum(c.visual_direcao, v => mudar(mod, "visual_direcao", v), { min: 0, max: 360, step: 1, placeholder: "a mais frequente" }),
        h("label", {}, "Altura do corte (m)"), campoNum(c.corte_z, v => mudar(mod, "corte_z", v), { min: 0.1, step: 0.5, placeholder: "1,5" }),
        h("label", {}, "Espessura das linhas (m)"), campoNum(c.linhas_espessura, v => mudar(mod, "linhas_espessura", v), { min: 0.01, step: 0.05, placeholder: "0,3 célula" }),
        h("label", {}, "Cortes"), segmentado([["media", "Média"], ["instante", "Instante"]], c.instantaneo ? "instante" : "media",
          v => mudar(mod, "instantaneo", v === "instante", true))),
      h("p", { class: "nota" }, "Setas, linhas de corrente e cortes (escolha no Campo) mostram UMA direção, de onde o vento vem: vai para o centro de setor mais próximo. Pedem uma simulação a mais."),
    ]));
    if (mod === "carbono_custo") pag.append(secao("Fatores", [
      h("div", { class: "campos" }, h("label", {}, "Tabela"), campoTxt(c.fatores, v => mudar(mod, "fatores", v), { placeholder: "padrão (fatores.json)" })),
      h("div", { class: "acoes-linha" }, h("button", { class: "btn", onclick: () => enviar("escolher_arquivo", { modulo: mod, chave: "fatores" }) }, "Escolher…"),
        h("button", { class: "btn", onclick: () => enviar("copiar_fatores") }, "Copiar o padrão para editar")),
      h("p", { class: "nota" }, "Carbono ICE v3.0 e custos em ordem de grandeza (ver fatores.json). Sem GPU: os três níveis dão o mesmo valor."),
    ]));
    if (mod === "estrutura") pag.append(secao("Barras e cargas", h("div", { class: "campos" },
      h("label", {}, "Seção"), h("select", { onchange: e => mudar(mod, "secao", e.target.value) },
        SECOES.map(x => h("option", { selected: (c.secao || "RO114.3/4") === x || null }, x))),
      h("label", {}, "Tipo"), segmentado([["portico", "Pórtico"], ["trelica", "Treliça"]], c.trelica ? "trelica" : "portico", v => mudar(mod, "trelica", v === "trelica", true)),
      h("label", {}, "Apoios"), segmentado([["articulado", "Articulado"], ["engastado", "Engastado"]], c.apoio || "articulado", v => mudar(mod, "apoio", v, true)),
      h("label", {}, "Força kN (x, y, z)"), h("div", { class: "linha3" }, [0, 1, 2].map(i => campoNum((c.forca || [0, 0, -10])[i], v => {
        const f = (c.forca || [0, 0, -10]).slice(); f[i] = v ?? 0; mudar(mod, "forca", f);
      }))),
      h("label", {}, "Gravidade m/s²"), campoNum(c.gravidade ?? 9.81, v => mudar(mod, "gravidade", v), { title: "0 = sem peso próprio" }))));
    if (estado.catalogo.campos[mod]) pag.append(secaoCampo(mod));
    pag.append(secaoCalcular(mod));
    pag.append(secaoResultado(mod));
    pag.append(dobravel("Opções avançadas", [
      h("div", { class: "rotulo" }, "chave = valor (as mesmas do painel opcoes do Grasshopper)"),
      h("textarea", { valor: c.opcoes || "", placeholder: "ex.: rho_entorno = 0.2", onchange: e => mudar(mod, "opcoes", e.target.value) }),
    ], false, mod + ":av"));
  }

  function secaoMetricas(mod) {
    const c = cfg(mod), lista = metricasDe(mod);
    const padrao = lista.filter(m => !LENTAS.includes(m.chave)).map(m => m.chave);
    const marcadas = c.metricas || padrao;
    return dobravel("Métricas · " + marcadas.length + " de " + lista.length, [
      h("div", { class: "acoes-linha", style: { marginTop: 0, marginBottom: "6px" } },
        h("button", { class: "btn", onclick: () => mudar(mod, "metricas", lista.map(m => m.chave), true) }, "Todas"),
        h("button", { class: "btn", onclick: () => mudar(mod, "metricas", padrao, true) }, "Padrão"),
        h("button", { class: "btn", onclick: () => mudar(mod, "metricas", [], true) }, "Nenhuma")),
      h("div", { class: "metricas" }, lista.map(m => h("label", { class: "m", title: m.descricao },
        h("input", { type: "checkbox", marcado: marcadas.includes(m.chave), onchange: e => {
          const nova = marcadas.filter(x => x !== m.chave); if (e.target.checked) nova.push(m.chave); mudar(mod, "metricas", nova, true);
        } }),
        h("span", { class: "nome" }, m.nome, LENTAS.includes(m.chave) ? h("span", { class: "tag" }, "lenta") : null),
        h("span", { class: "un" }, m.unidade + " " + (m.sentido === "max" ? "↑" : "↓"))))),
    ], false, mod + ":m");
  }

  function secaoMateriais(mod) {
    const c = cfg(mod), m = c.materiais || {};
    const ajusta = (k, v) => { const n = Object.assign({}, m); if (v === null) delete n[k]; else n[k] = v; mudar(mod, "materiais", n); };
    const item = (k, nome, ph) => [h("label", {}, nome), campoNum(m[k], v => ajusta(k, v), { placeholder: ph, min: 0, max: 1, step: 0.01 })];
    return dobravel("Materiais", [h("div", { class: "campos" },
      item("rho_fachada", "Refletância fachada", "0,5"), item("rho_interno", "Refletância interno", "0,5"),
      item("rho_piso", "Refletância piso", "0,2"), item("rho_cobertura", "Refletância cobertura", "0,8"),
      item("rho_entorno", "Refletância entorno", "0,2"), item("rho_contexto", "Refletância contexto", "0,35"),
      item("tau_vidro", "Transmitância vidro", "0,64")),
      h("p", { class: "nota" }, "Vazio = o padrão do Honeybee (o mesmo dos componentes).")], false, mod + ":mat");
  }

  function secaoCampo(mod) {
    const c = cfg(mod), campos = Object.entries(estado.catalogo.campos[mod] || {});
    const pc = c.paleta || {}, p = achaPaleta(pc.nome || "Arara / Ladybug");
    const mudaPal = (k, v) => { const n = Object.assign({}, pc); n[k] = v; mudar(mod, "paleta", n, true); };
    const lista = ui.paletaAberta === mod ? h("div", { class: "paletas" }, estado.paletas.map(g => [
      h("div", { class: "g" }, g.grupo),
      g.paletas.map(q => h("div", { class: "p" + (q === p ? " sel" : ""), onclick: () => { ui.paletaAberta = null; mudaPal("nome", g.grupo + " / " + q.nome); } },
        h("span", {}, q.nome + (q.degraus ? " · " + (q.cores.length - 1) + " faixas" : "")),
        h("div", { class: "faixa", style: { background: gradienteCss(q, {}) } })))])) : null;
    const res = estado.resultados[mod] && estado.resultados[mod].legenda;
    // depois de calcular, a faixa mostra as cores que o Rhino usou (paleta com faixas/inverter já aplicados)
    const pReal = res && res.cores ? { cores: res.cores, degraus: res.degraus } : null;
    return secao("Campo sobre o modelo", [
      h("div", { class: "campos" },
        h("label", {}, "Campo"), h("select", { onchange: e => mudar(mod, "campo", e.target.value, true) },
          campos.map(([k, x]) => h("option", { value: k, selected: (c.campo || campos[0][0]) === k || null }, k.replace(/_/g, " ") + " · " + x.unidade)),
          h("option", { value: "nenhum", selected: c.campo === "nenhum" || null }, "nenhum")),
        h("label", {}, "Mínimo · máximo"), h("div", { class: "linha2" },
          campoNum(c.min, v => mudar(mod, "min", v), { placeholder: "auto" }), campoNum(c.max, v => mudar(mod, "max", v), { placeholder: "auto" })),
        h("label", {}, "Paleta"), h("button", { class: "btn", style: { padding: "4px 6px" }, onclick: () => { ui.paletaAberta = ui.paletaAberta === mod ? null : mod; desenhar(); } },
          (pc.nome || "Arara / Ladybug").split(" / ").pop() + "  ▾"),
      ),
      lista,
      h("div", { style: { marginTop: "8px" } }, h("div", { class: "faixa", style: { background: pReal ? gradienteCss(pReal, {}) : gradienteCss(p, pc) } }),
        h("div", { class: "legenda-previa" }, h("span", {}, res ? fmt(res.min) : "mín."), h("span", {}, res ? res.nome + " · " + res.unidade : ""), h("span", {}, res ? fmt(res.max) : "máx."))),
      h("div", { class: "campos", style: { marginTop: "8px" } },
        h("label", {}, "Faixas"), campoNum(pc.faixas, v => mudaPal("faixas", v), { min: 0, step: 1, placeholder: "como a paleta", title: "vazio = como a paleta; 0 = contínua; n = n faixas iguais" }),
        h("label", {}, "Inverter"), h("label", { class: "marca" }, h("input", { type: "checkbox", marcado: pc.inverter, onchange: e => mudaPal("inverter", e.target.checked) }), "do máximo ao mínimo"),
        h("label", {}, "Cores próprias"), h("div", { class: "cores-proprias" },
          (pc.cores || []).map((cor, i) => h("input", { type: "color", valor: cor, title: "clique para mudar; botão direito remove",
            onchange: e => { const n = pc.cores.slice(); n[i] = e.target.value; mudaPal("cores", n); },
            oncontextmenu: e => { e.preventDefault(); mudaPal("cores", pc.cores.filter((_, j) => j !== i)); } })),
          h("button", { class: "btn", style: { padding: "2px 7px" }, onclick: () => mudaPal("cores", (pc.cores || []).concat([(pc.cores || []).length ? "#ffffff" : "#1e1e1e"])) }, "+"),
          (pc.cores || []).length ? h("button", { class: "icone-btn", onclick: () => mudaPal("cores", []) }, "limpar") : null)),
    ]);
  }

  function secaoCalcular(mod) {
    const c = cfg(mod), ocupado = !!estado.calculando[mod];
    return h("section", {},
      h("button", { class: "principal", disabled: ocupado || null, onclick: () => enviar("calcular", { modulo: mod }) },
        ocupado ? "Calculando…" : "Calcular", h("span", { class: "seta" }, "→")),
      h("div", { class: "acoes-linha" },
        h("button", { class: "btn", onclick: () => enviar("limpar_resultado", { modulo: mod }) }, "Limpar a vista"),
        h("label", { class: "marca", style: { flex: 1, alignItems: "center", paddingLeft: "6px" } },
          h("input", { type: "checkbox", marcado: c.ao_vivo, onchange: e => mudar(mod, "ao_vivo", e.target.checked) }), "Recalcular ao mudar a cena")));
  }

  function secaoResultado(mod) {
    const r = estado.resultados[mod];
    const cat = estado.catalogo.metricas[mod] || {};
    if (r && r.erro) return secao("Resultado", h("div", { class: "aviso" }, r.erro));
    if (!r || !r.valores) return secao("Resultado", h("div", { class: "resultado" }, h("div", { class: "vazio" }, "Ainda não calculado.")));
    return secao("Resultado", [
      h("div", { class: "resultado" }, Object.entries(r.valores).map(([k, v]) => {
        const nome = k.split(".")[1], m = cat[nome] || {};
        return h("div", { class: "r", title: m.descricao || "" }, h("div", { class: "nome" }, nome.replace(/_/g, " ")),
          h("div", { class: "val" }, fmt(v), h("small", {}, m.unidade || "")));
      })),
      h("div", { class: "tempo" }, "Calculado em " + fmt(r.tempo, 2) + " s · nível " + (r.nivel || "") + (r.caso ? " · gravado em resultados/" + r.caso : "")),
      r.rosa ? graficoRosa(r.rosa) : null,
    ]);
  }

  /** Rosa dos ventos do EPW (5a5): barras polares empilhadas por faixa de velocidade, % das horas do ano. */
  const CORES_ROSA = ["#DCEBEF", "#A9D0DA", "#5BA3B5", "#2F6F80", "#163B45"];
  function graficoRosa(rosa) {
    const n = rosa.centros.length, R = 92, cx = 120, cy = 112, larg = 360 / n * 0.86;
    const total = rosa.frequencia_faixas.map(f => f.reduce((a, b) => a + b, 0));
    const maxi = Math.max(1e-9, ...total);
    const pt = (r, a) => [cx + r * Math.sin(a * Math.PI / 180), cy - r * Math.cos(a * Math.PI / 180)];
    const fatia = (r0, r1, c) => {
      const a0 = c - larg / 2, a1 = c + larg / 2, g = larg > 180 ? 1 : 0;
      const [x0, y0] = pt(r1, a0), [x1, y1] = pt(r1, a1), [x2, y2] = pt(r0, a1), [x3, y3] = pt(r0, a0);
      return `M${x0} ${y0}A${r1} ${r1} 0 ${g} 1 ${x1} ${y1}L${x2} ${y2}A${r0} ${r0} 0 ${g} 0 ${x3} ${y3}Z`;
    };
    const aneis = [0.25, 0.5, 0.75, 1].map(f => s("circle", { cx, cy, r: R * f, fill: "none", stroke: "var(--fio)", "stroke-width": 0.6 }));
    const barras = [];
    rosa.centros.forEach((c, i) => {
      let acum = 0;
      rosa.frequencia_faixas[i].forEach((f, k) => {
        if (f <= 0) return;
        const r0 = R * acum / maxi; acum += f;
        barras.push(s("path", { d: fatia(r0, R * acum / maxi, c), fill: CORES_ROSA[k % CORES_ROSA.length] },
          s("title", {}, "de " + fmt(c, 0) + "° · " + rotuloFaixa(rosa.faixas, k) + ": " + fmt(100 * f, 1) + "% das horas")));
      });
    });
    const letras = [["N", 0], ["L", 90], ["S", 180], ["O", 270]].map(([t, a]) => {
      const [x, y] = pt(R + 11, a);
      return s("text", { x, y: y + 4, "text-anchor": "middle", fill: "var(--cinza)", "font-size": 10 }, t);
    });
    const escala = s("text", { x: cx + 3, y: cy - R + 10, fill: "var(--claro)", "font-size": 9 }, fmt(100 * maxi, 1) + "%");
    return h("div", { class: "rosa" },
      h("div", { class: "rotulo" }, "Rosa dos ventos do EPW (10 m, aeroporto) · calmaria " + fmt(100 * rosa.calmaria, 1) + "%"),
      s("svg", { viewBox: "0 0 240 224", width: "100%", style: "max-width:260px;display:block" }, aneis, barras, letras, escala),
      h("div", { class: "legenda-rosa" }, rosa.faixas.map((_, k) => h("span", {},
        h("span", { class: "amostra", style: { background: CORES_ROSA[k % CORES_ROSA.length] } }), rotuloFaixa(rosa.faixas, k)))));
  }
  const rotuloFaixa = (fx, k) => k + 1 < fx.length ? fmt(fx[k], 0) + "–" + fmt(fx[k + 1], 0) + " m/s" : "≥ " + fmt(fx[k], 0) + " m/s";

  // ================================================================ PROGRAMA
  function paginaPrograma(pag) {
    const mod = "programa", c = cfg(mod);
    if (!c.usos) c.usos = [];
    if (!c.adjacencias) c.adjacencias = [];
    const res = estado.resultados[mod];
    pag.append(secao("Lote", [
      h("div", { class: "nota", style: { marginTop: 0 } }, estado.cena.lote ? "Lote: " + fmt(estado.cena.lote.area, 1) + " m² · " + estado.cena.lote.descricao : "Nenhuma curva marcada como lote."),
      h("div", { class: "acoes-linha" }, h("button", { class: "btn", onclick: () => enviar("rotular", { rotulo: "lote" }) }, "Marcar a curva selecionada como lote")),
    ]));
    // usos
    const mudaUsos = () => mudar(mod, "usos", c.usos);
    const real = (res && res.areas) || {};
    pag.append(secao("Usos e áreas-meta", [
      h("table", {}, h("tr", {}, h("th", {}), h("th", {}, "uso"), h("th", { class: "num" }, "meta m²"), h("th", { class: "num" }, "real m²"), h("th", {})),
        c.usos.map((u, i) => h("tr", {},
          h("td", { style: { width: "18px" } }, h("input", { type: "color", valor: u.cor, style: { width: "14px", height: "14px", border: 0, padding: 0, background: "none" },
            onchange: e => { u.cor = e.target.value; mudaUsos(); desenhar(); } })),
          h("td", {}, campoTxt(u.nome, v => renomeia(u, v))),
          h("td", { class: "num", style: { width: "64px" } }, campoNum(u.area, v => { u.area = v || 0; mudaUsos(); desenhar(); }, { style: { textAlign: "right" } })),
          h("td", { class: "num", style: { width: "56px", color: real[u.nome] !== undefined && Math.abs(real[u.nome] - u.area) > 0.05 * u.area ? "var(--vermelho)" : null } }, real[u.nome] !== undefined ? fmt(real[u.nome], 1) : "—"),
          h("td", { class: "num", style: { width: "18px" } }, h("button", { class: "icone-btn", title: "remover", onclick: () => {
            c.usos.splice(i, 1); c.adjacencias = c.adjacencias.filter(a => a.a !== u.nome && a.b !== u.nome);
            mudaUsos(); mudar(mod, "adjacencias", c.adjacencias, true); } }, "✕")))),
        h("tr", { class: "total" }, h("td", {}), h("td", {}, "Total"), h("td", { class: "num" }, fmt(c.usos.reduce((a, u) => a + (u.area || 0), 0), 1)),
          h("td", { class: "num" }, Object.keys(real).length ? fmt(Object.values(real).reduce((a, x) => a + x, 0), 1) : "—"), h("td", {}))),
      h("div", { class: "acoes-linha" }, h("button", { class: "btn", onclick: () => {
        let n = 1; while (c.usos.some(u => u.nome === "uso" + n)) n++;
        c.usos.push({ nome: "uso" + n, area: 12, cor: CORES_USO[c.usos.length % CORES_USO.length] }); mudaUsos(); desenhar(); } }, "+ uso")),
    ]));
    function renomeia(u, v) {
      v = v.trim(); if (!v || c.usos.some(x => x !== u && x.nome === v)) { desenhar(); return; }
      for (const a of c.adjacencias) { if (a.a === u.nome) a.a = v; if (a.b === u.nome) a.b = v; }
      enviar("renomear_uso", { de: u.nome, para: v });
      u.nome = v; mudaUsos(); mudar(mod, "adjacencias", c.adjacencias, true);
    }
    // diagrama
    pag.append(secao("Diagrama de adjacências", [diagrama(c, res), editorLigacao(c)],
      [h("a", { onclick: () => { organizar(c, 200); mudaUsos(); desenhar(); } }, "organizar")]));
    // ambientes
    pag.append(secao("Ambientes no modelo", [
      h("p", { class: "nota", style: { marginTop: 0 } }, "Selecione pisos no Rhino e clique no uso: o piso recebe a etiqueta ", h("b", {}, "arara.ambiente"),
        ". Pisos sem uso contam como circulação."),
      h("div", { class: "rotulos" }, c.usos.map(u => h("button", { onclick: () => enviar("nomear_ambiente", { uso: u.nome }) },
        h("span", { class: "amostra", style: { background: u.cor } }), u.nome))),
      h("div", { class: "acoes-linha" }, h("button", { class: "btn", onclick: () => enviar("nomear_ambiente", { uso: null }) }, "Tirar o uso da seleção"),
        h("label", { class: "marca", style: { flex: 1, alignItems: "center", paddingLeft: "6px" } },
          h("input", { type: "checkbox", marcado: c.mostrar_ambientes ?? true, onchange: e => mudar(mod, "mostrar_ambientes", e.target.checked) }), "Cores dos usos na vista")),
    ]));
    // limites
    pag.append(dobravel("Critérios de adjacência", h("div", { class: "campos" },
      h("label", {}, "Parede máx. m"), campoNum(c.parede_max ?? 0.4, v => mudar(mod, "parede_max", v), { title: "maior distância entre as bordas dos pisos" }),
      h("label", {}, "Contato mín. m"), campoNum(c.comprimento_min ?? 0.8, v => mudar(mod, "comprimento_min", v), { title: "trecho comum mínimo (cabe uma porta)" })), false, "prog:crit"));
    pag.append(secaoMetricas(mod));
    pag.append(secao("Precisão", segmentado(NIVEIS, c.nivel || "rapido", v => mudar(mod, "nivel", v, true))));
    pag.append(secaoCalcular(mod));
    // resultado: índices + barras
    if (res && res.valores) {
      const v = res.valores, lim = c.limites || {};
      const card = (k, nome, un, casas, limite) => {
        const x = v["programa." + k]; if (x === undefined) return null;
        const falha = limite && ((limite[0] === "<=" && x > limite[1]) || (limite[0] === ">=" && x < limite[1]));
        return h("div", { class: falha ? "falha" : null }, h("div", { class: "l" }, nome), h("div", { class: "v" }, fmt(x, casas), h("small", { style: { fontSize: "11.5px", fontWeight: 400 } }, " " + un)),
          h("div", { class: "lim" }, limite ? "limite " + limite[0].replace("<=", "≤").replace(">=", "≥") + " " + fmt(limite[1]) : " "));
      };
      pag.append(secao("Índices urbanísticos", h("div", { class: "indices" },
        card("ca", "CA", "", 2, lim.ca), card("taxa_ocupacao", "Taxa de ocupação", "%", 1, lim.taxa_ocupacao),
        card("altura", "Altura", "m", 2, lim.altura), card("recuo_min", "Recuo mínimo", "m", 2, lim.recuo_min),
        card("area_construida", "Área construída", "m²", 1), card("eficiencia_planta", "Eficiência", "", 2))));
      pag.append(secao("Programa atendido", [
        h("div", { class: "barras" }, c.usos.map(u => {
          const r = real[u.nome] || 0, mx = Math.max(...c.usos.map(x => Math.max(x.area, real[x.nome] || 0))) || 1;
          return h("div", { class: "b" }, h("span", {}, u.nome), h("div", { class: "trilha" },
            h("div", { class: "real", style: { width: (100 * r / mx) + "%", background: u.cor } }),
            h("div", { class: "meta", style: { left: (100 * u.area / mx) + "%" } })), h("span", { class: "pct" }, u.area ? fmt(100 * r / u.area, 0) + "%" : "—"));
        })),
        h("p", { class: "nota" }, "Barra = área real; traço = meta."),
        h("div", { class: "resultado" }, ["atendimento_programa", "desvio_programa", "adjacencia", "distancia_ponderada"].filter(k => v["programa." + k] !== undefined).map(k =>
          h("div", { class: "r" }, h("div", { class: "nome" }, k.replace(/_/g, " ")),
            h("div", { class: "val" }, fmt(v["programa." + k]), h("small", {}, ((estado.catalogo.metricas.programa || {})[k] || {}).unidade || ""))))),
        h("div", { class: "tempo" }, "Calculado em " + fmt(res.tempo, 2) + " s"),
      ]));
    } else pag.append(secaoResultado(mod));
    pag.append(dobravel("Arquivo", [
      h("div", { class: "campos" }, h("label", {}, "programa.json"), campoTxt(c.necessidades, v => mudar(mod, "necessidades", v), { placeholder: "nenhum (usa esta aba)" })),
      h("div", { class: "acoes-linha" }, h("button", { class: "btn", onclick: () => enviar("importar_programa") }, "Importar…"),
        h("button", { class: "btn", onclick: () => enviar("exportar_programa") }, "Exportar…")),
      h("p", { class: "nota" }, "O mesmo formato dos componentes Lote e Programa do Grasshopper."),
    ], false, "prog:arq"));
  }

  /** raio da bolha (área da bolha ∝ área-meta) */
  function raios(c, W, H) {
    const tot = c.usos.reduce((a, u) => a + Math.max(u.area || 0, 1), 0) || 1;
    const k = Math.sqrt(0.2 * W * H / (Math.PI * tot));
    return c.usos.map(u => Math.max(13, k * Math.sqrt(Math.max(u.area || 0, 1))));
  }

  function organizar(c, passos) {
    const W = 400, H = 300, r = raios(c, W, H), n = c.usos.length;
    c.usos.forEach((u, i) => { if (u.x === undefined) { u.x = W / 2 + 110 * Math.cos(2 * Math.PI * i / n); u.y = H / 2 + 90 * Math.sin(2 * Math.PI * i / n); } });
    const idx = Object.fromEntries(c.usos.map((u, i) => [u.nome, i]));
    for (let it = 0; it < passos; it++) {
      const f = c.usos.map(() => [0, 0]);
      for (let i = 0; i < n; i++) for (let j = i + 1; j < n; j++) {
        const a = c.usos[i], b = c.usos[j]; let dx = b.x - a.x, dy = b.y - a.y; const d = Math.hypot(dx, dy) || 0.01;
        const sep = r[i] + r[j] + 26;
        if (d < sep) { const p = (sep - d) / d * 0.5; f[i][0] -= dx * p; f[i][1] -= dy * p; f[j][0] += dx * p; f[j][1] += dy * p; }
      }
      for (const l of c.adjacencias) {
        const i = idx[l.a], j = idx[l.b]; if (i === undefined || j === undefined) continue;
        const a = c.usos[i], b = c.usos[j], dx = b.x - a.x, dy = b.y - a.y, d = Math.hypot(dx, dy) || 0.01;
        const alvo = r[i] + r[j] + 34, p = (d - alvo) / d * 0.08 * (l.peso || 1);
        f[i][0] += dx * p; f[i][1] += dy * p; f[j][0] -= dx * p; f[j][1] -= dy * p;
      }
      c.usos.forEach((u, i) => { u.x = Math.max(r[i], Math.min(W - r[i], u.x + f[i][0] + (W / 2 - u.x) * 0.005));
        u.y = Math.max(r[i], Math.min(H - r[i], u.y + f[i][1] + (H / 2 - u.y) * 0.005)); });
    }
    c.usos.forEach(u => { u.x = Math.round(u.x); u.y = Math.round(u.y); });
  }

  function diagrama(c, res) {
    const W = 400, H = 300;
    if (c.usos.some(u => u.x === undefined)) organizar(c, 120);
    const r = raios(c, W, H), idx = Object.fromEntries(c.usos.map((u, i) => [u.nome, i]));
    const pares = (res && res.pares) || {};
    const svg = s("svg", { viewBox: `0 0 ${W} ${H}` });
    const pt = e => { const m = svg.getScreenCTM().inverse(), p = svg.createSVGPoint(); p.x = e.clientX; p.y = e.clientY; return p.matrixTransform(m); };
    // grade suíça de fundo (pontos)
    for (let x = 20; x < W; x += 40) for (let y = 20; y < H; y += 40) svg.append(s("circle", { cx: x, cy: y, r: 0.9, fill: "#6A6A67" }));
    c.adjacencias.forEach((l, k) => {
      const i = idx[l.a], j = idx[l.b]; if (i === undefined || j === undefined) return;
      const a = c.usos[i], b = c.usos[j], st = pares[l.a + "|" + l.b] ?? pares[l.b + "|" + l.a];
      const sel = ui.ligSel === k;
      svg.append(s("line", { x1: a.x, y1: a.y, x2: b.x, y2: b.y, "data-a": l.a, "data-b": l.b, class: "ligacao" + (st === false ? " falha" : ""),
        "stroke-width": 1 + 1.5 * (l.peso || 1) + (sel ? 1.5 : 0), stroke: sel ? "#E30613" : null }));
      svg.append(s("line", { x1: a.x, y1: a.y, x2: b.x, y2: b.y, "data-a": l.a, "data-b": l.b, class: "ligacao-alvo",
        onclick: () => { ui.ligSel = k; desenhar(); } }));
      if ((l.peso || 1) > 1) {
        const mx = (a.x + b.x) / 2, my = (a.y + b.y) / 2;
        svg.append(s("rect", { x: mx - 7, y: my - 7, width: 14, height: 14, class: "peso-fundo" }), s("text", { x: mx, y: my + 3.5, class: "peso" }, l.peso));
      }
    });
    c.usos.forEach((u, i) => {
      const g = s("g", { class: "bolha" + (ui.origem === u.nome ? " sel" : ""), transform: `translate(${u.x},${u.y})` },
        s("circle", { r: r[i], fill: u.cor, "fill-opacity": 0.82 }),
        s("text", { y: -1, fill: claro(u.cor) ? "#1E1E1E" : "#FBFAF7" }, u.nome),
        s("text", { y: 12, class: "a", fill: claro(u.cor) ? "#1E1E1E" : "#FBFAF7" }, fmt(u.area, 0) + " m²"));
      g.querySelectorAll("text").forEach(t => t.style.fill = claro(u.cor) ? "#1E1E1E" : "#FBFAF7");
      g.addEventListener("pointerdown", e => {
        e.preventDefault();
        if (ui.modoDiagrama === "ligar") {
          if (!ui.origem) { ui.origem = u.nome; desenhar(); return; }
          if (ui.origem !== u.nome && !c.adjacencias.some(l => (l.a === ui.origem && l.b === u.nome) || (l.b === ui.origem && l.a === u.nome)))
            c.adjacencias.push({ a: ui.origem, b: u.nome, peso: 1 });
          ui.origem = null; ui.ligSel = c.adjacencias.length - 1; mudar("programa", "adjacencias", c.adjacencias, true); return;
        }
        const p0 = pt(e), x0 = u.x, y0 = u.y;
        g.setPointerCapture(e.pointerId);
        const mover = ev => { const p = pt(ev); u.x = Math.max(r[i], Math.min(W - r[i], x0 + p.x - p0.x)); u.y = Math.max(r[i], Math.min(H - r[i], y0 + p.y - p0.y));
          g.setAttribute("transform", `translate(${u.x},${u.y})`);
          svg.querySelectorAll("line").forEach(ln => {
            if (ln.dataset.a === u.nome) { ln.setAttribute("x1", u.x); ln.setAttribute("y1", u.y); }
            if (ln.dataset.b === u.nome) { ln.setAttribute("x2", u.x); ln.setAttribute("y2", u.y); }
          }); };
        const soltar = () => { g.removeEventListener("pointermove", mover); g.removeEventListener("pointerup", soltar);
          u.x = Math.round(u.x); u.y = Math.round(u.y); mudar("programa", "usos", c.usos, true); };
        g.addEventListener("pointermove", mover); g.addEventListener("pointerup", soltar);
      });
      svg.append(g);
    });
    const caixa = h("div", { class: "diagrama" }, svg,
      h("div", { class: "ferr" },
        h("button", { class: ui.modoDiagrama === "mover" ? "ativo" : null, onclick: () => { ui.modoDiagrama = "mover"; ui.origem = null; desenhar(); } }, "Mover"),
        h("button", { class: ui.modoDiagrama === "ligar" ? "ativo" : null, onclick: () => { ui.modoDiagrama = "ligar"; desenhar(); } }, "Ligar")),
      h("div", { class: "dica" }, ui.modoDiagrama === "ligar" ? (ui.origem ? "agora clique no outro uso" : "clique em dois usos para ligá-los") :
        "arraste as bolhas · clique numa ligação para o peso"));
    return caixa;
  }
  function claro(cor) { const [r, g, b] = hex(cor); return 0.299 * r + 0.587 * g + 0.114 * b > 150; }

  function editorLigacao(c) {
    const l = c.adjacencias[ui.ligSel];
    const lista = h("div", { class: "nota" }, c.adjacencias.length ? c.adjacencias.length + " ligações · " +
      c.adjacencias.map(x => x.a + "–" + x.b + ((x.peso || 1) > 1 ? ":" + x.peso : "")).join(", ") : "Sem ligações: use Ligar.");
    if (!l) return lista;
    return h("div", {}, h("div", { style: { display: "grid", gridTemplateColumns: "1fr auto auto", gap: "8px", alignItems: "center", marginTop: "8px" } },
      h("b", {}, l.a + " — " + l.b),
      segmentado([[1, "peso 1"], [2, "2"], [3, "3"]], l.peso || 1, v => { l.peso = v; mudar("programa", "adjacencias", c.adjacencias, true); }),
      h("button", { class: "btn", onclick: () => { c.adjacencias.splice(ui.ligSel, 1); ui.ligSel = null; mudar("programa", "adjacencias", c.adjacencias, true); } }, "remover")), lista);
  }

  // ================================================================ OTIMIZAÇÃO
  function paginaOtimizacao(pag) {
    const o = estado.otimizacao, c = cfg("otimizacao"), nativo = o.modo === "nativo";
    const fx = o.fixas || {};
    pag.append(secao("Gerador de projetos", [
      h("div", { class: "campos" }, h("label", {}, "Modo"),
        segmentado([["gh", "Grasshopper"], ["nativo", "Nativo"]], nativo ? "nativo" : "gh", v => mudar("otimizacao", "modo_painel", v, true))),
      nativo ? [
        o.geradores.length
          ? h("div", { class: "campos" }, h("label", {}, "Gerador"),
              segmentado(o.geradores.map(g => [g.id, g.titulo || g.id]), c.gerador || "predio", v => mudar("otimizacao", "gerador", v, true)))
          : [h("div", { class: "aviso" }, "Servidor desligado: ligue-o para ver os geradores."),
             h("div", { class: "acoes-linha" }, h("button", { class: "btn", onclick: () => enviar("ligar_servidor") }, "Ligar servidor"))],
        h("p", { class: "nota" }, ((o.geradores.find(g => g.id === (c.gerador || "predio")) || {}).descricao) || ""),
        (c.gerador || "predio") === "predio"
          ? h("p", { class: "nota" }, "Contexto: ", h("b", {}, fx.contexto || 0), " · entorno: ", h("b", {}, fx.entorno || 0),
              " objeto(s) marcados na aba Cena (entram como estão).",
              fx.edificio ? " O edifício marcado na Cena não entra: o servidor gera o prédio." : "")
          : h("p", { class: "nota" }, "Apoios e cargas do protótipo (biapoiada, carga nos nós de baixo)."),
        h("p", { class: "nota" }, "O servidor gera e avalia cada projeto, sem o Grasshopper. O Rhino só mostra a solução escolhida; ",
          h("b", {}, "Criar no Rhino"), " põe numa layer nova, e só quando você pede."),
        o.erro_nativo ? h("div", { class: "aviso" }, o.erro_nativo) : null,
      ] : [
        o.hospedeiros.length ? h("select", { onchange: e => enviar("escolher_otimizar", { id: e.target.value }) },
            o.hospedeiros.map(x => h("option", { value: x.id, selected: x.id === o.escolhido || null }, x.titulo)))
          : h("div", { class: "aviso" }, "Nenhum componente Otimizar aberto no Grasshopper."),
        o.problema_painel ? h("div", { class: "aviso" }, "Um Panel está ligado em 'problema' no Otimizar: ele manda nos objetivos (desligue-o para usar esta aba).") : null,
        o.hospedeiros.length ? h("div", { class: "campos" }, h("label", {}, "Geometria"),
          segmentado([["gh", "GH gera"], ["predio", "servidor · prédio"], ["trelica", "servidor · treliça"]], c.gerador || "gh",
            v => mudar("otimizacao", "gerador", v, true))) : null,
        h("p", { class: "nota" }, (c.gerador || "gh") === "gh"
          ? "O Grasshopper gera cada projeto (sliders → geometria) e a GPU avalia a geração inteira."
          : "Os sliders só definem o genoma (os nomes são os parâmetros do gerador); o servidor gera a geometria. Os outros parâmetros: 'fixo.<nome> = valor' no painel opcoes."),
      ],
    ]));
    const genes = o.genes || [];
    const nomeOpcao = (g, x) => estado.materiais && /^(construcao_|vidro$)/.test(g.nome) ? nomeMat(x) : x;
    const valorFixo = g => g.opcoes
      ? h("select", { onchange: e => { g.valor = e.target.value; enviar("gene", g); } }, (g.todas || g.opcoes).map(x => h("option", { value: x, selected: x === g.valor || null }, nomeOpcao(g, x))))
      : campoNum(g.valor, v => { g.valor = v; enviar("gene", g); }, { style: { textAlign: "right" } });
    /** 4g6: categórico do gerador nativo = escolher quais opções o otimizador usa (ex.: só 3 paredes):
        a célula abre/fecha uma linha inteira com a lista */
    const aberto = g => !!ui.rolagem["op:" + g.nome];
    function escolhaOpcoes(g) {
      const todas = g.todas || g.opcoes;
      if (!nativo || !g.todas) return g.opcoes.length + " opções";
      return h("button", { class: "icone-btn", style: { whiteSpace: "nowrap" }, title: "escolher as opções",
        onclick: () => { ui.rolagem["op:" + g.nome] = !aberto(g); desenhar(); } },
        g.opcoes.length + " de " + todas.length + (aberto(g) ? " ▴" : " ▾"));
    }
    function listaOpcoes(g) {
      if (!nativo || !g.todas || !aberto(g)) return null;
      const todas = g.todas;
      return h("tr", {}, h("td", {}), h("td", { colspan: 4 },
        h("div", { class: "acoes-linha", style: { marginTop: 0, marginBottom: "4px" } },
          h("button", { class: "btn", onclick: () => { g.opcoes = todas.slice(); enviar("gene", g); desenhar(); } }, "Todas"),
          h("button", { class: "btn", onclick: () => { g.opcoes = todas.slice(0, 1); enviar("gene", g); desenhar(); } }, "Só a 1ª")),
        h("div", { style: { maxHeight: "240px", overflowY: "auto" } },
          todas.map(x => h("label", { class: "marca", style: { fontSize: "12px", padding: "2px 0" } },
            h("input", { type: "checkbox", marcado: g.opcoes.includes(x), onchange: e => {
              const n = todas.filter(y => y === x ? e.target.checked : g.opcoes.includes(y));
              g.opcoes = n.length ? n : [x]; enviar("gene", g); desenhar(); } }),
            nomeOpcao(g, x)))),
        g.usar && g.opcoes.length < 2 ? h("div", { class: "aviso" }, "Marque pelo menos 2 (ou desmarque o parâmetro e deixe um valor fixo).") : null));
    }
    if (nativo && !estado.materiais && !ui.matPedido && (o.genes || []).some(g => /^construcao_/.test(g.nome))) { ui.matPedido = true; enviar("materiais_catalogo"); }
    pag.append(dobravel((nativo ? "Parâmetros · " : "Genes · ") + genes.filter(g => g.usar).length + " de " + genes.length, [
      genes.length ? h("table", {}, h("tr", {}, h("th", {}), h("th", {}, nativo ? "parâmetro" : "slider"), h("th", { class: "num" }, "mín."), h("th", { class: "num" }, "máx."), h("th", { class: "num" }, nativo ? "fixo" : "atual")),
        genes.map(g => [h("tr", {}, h("td", { style: { width: "16px" } }, h("input", { type: "checkbox", marcado: g.usar, onchange: e => { g.usar = e.target.checked; enviar("gene", g); desenhar(); } })),
          h("td", { title: g.descricao || null }, g.nome, h("div", { class: "nota", style: { margin: 0, fontSize: "11px" } }, nativo && g.descricao ? g.descricao : g.tipo)),
          g.opcoes ? h("td", { class: "num", colspan: 2 }, escolhaOpcoes(g)) : [
            h("td", { class: "num", style: { width: "56px" } }, campoNum(g.min, v => { g.min = v; enviar("gene", g); }, { style: { textAlign: "right" } })),
            h("td", { class: "num", style: { width: "56px" } }, campoNum(g.max, v => { g.max = v; enviar("gene", g); }, { style: { textAlign: "right" } }))],
          h("td", { class: "num", style: nativo ? { width: "64px" } : null }, nativo ? (g.usar ? "—" : valorFixo(g)) : fmt(g.valor))), listaOpcoes(g)]))
        : h("div", { class: "nota" }, nativo ? "Ligue o servidor para ver os parâmetros do gerador." : "Os sliders e Value Lists ligados no Otimizar (ou no componente Genes)."),
      h("p", { class: "nota" }, nativo
        ? "Marcado = o otimizador mexe, entre mín. e máx. Desmarcado = fica no valor fixo. Medidas em metros."
        : "Desmarcar tira o slider do genoma; mín. e máx. mudam o próprio slider no Grasshopper."),
    ], true, "ot:genes"));
    // objetivos
    const objs = c.objetivos || [];
    const lista = Object.keys(estado.catalogo.metricas).map(mod => [
      h("div", { class: "rotulo", style: { marginTop: "8px", display: "flex", gap: "6px", alignItems: "center" } },
        h("span", { class: "amostra", style: { background: "var(--t-" + mod + ")" } }), (TEMAS.find(t => t.id === mod) || { nome: mod }).nome),
      h("div", { class: "metricas" }, metricasDe(mod).map(m => {
        const ob = objs.find(x => x.chave === m.chave);
        return h("div", { class: "m", style: { gridTemplateColumns: "14px 1fr auto", cursor: "default" }, title: m.descricao },
          h("input", { type: "checkbox", marcado: !!ob, onchange: e => {
            const n = objs.filter(x => x.chave !== m.chave); if (e.target.checked) n.push({ chave: m.chave, sentido: m.sentido });
            mudar("otimizacao", "objetivos", n, true); } }),
          h("span", { class: "nome" }, m.nome, h("span", { class: "un", style: { marginLeft: "6px" } }, m.unidade)),
          ob ? h("div", { class: "seg", style: { fontSize: "11.5px" } }, [["min", "mín"], ["max", "máx"]].map(([v, t]) =>
            h("button", { class: ob.sentido === v ? "ativo" : null, style: { padding: "1px 6px" }, onclick: () => { ob.sentido = v; mudar("otimizacao", "objetivos", objs, true); } }, t)))
            : h("span", { class: "un" }, m.sentido === "max" ? "↑" : "↓"));
      }))]);
    const alg = objs.length <= 1 ? "GA" : objs.length === 2 ? "NSGA-II" : "NSGA-III";
    pag.append(dobravel("Objetivos · " + objs.length + (objs.length ? " → " + alg : ""), [
      objs.length ? h("div", { style: { marginBottom: "6px" } }, objs.map(ob => h("div", { style: { fontWeight: 700 } },
        (ob.sentido === "max" ? "máx. " : "mín. ") + ob.chave))) : h("div", { class: "aviso" }, "Marque pelo menos um objetivo."),
      lista], true, "ot:obj"));
    // restrições
    const rest = c.restricoes || [];
    const todas = Object.keys(estado.catalogo.metricas).flatMap(metricasDe);
    pag.append(secao("Restrições", [
      rest.map((r, i) => h("div", { style: { display: "grid", gridTemplateColumns: "1fr 44px 60px 16px", gap: "6px", marginBottom: "4px" } },
        h("select", { onchange: e => { r.chave = e.target.value; mudar("otimizacao", "restricoes", rest); } }, todas.map(m => h("option", { selected: m.chave === r.chave || null }, m.chave))),
        h("select", { onchange: e => { r.operador = e.target.value; mudar("otimizacao", "restricoes", rest); } }, ["<=", ">="].map(x => h("option", { selected: x === r.operador || null }, x))),
        campoNum(r.valor, v => { r.valor = v ?? 0; mudar("otimizacao", "restricoes", rest); }),
        h("button", { class: "icone-btn", onclick: () => { rest.splice(i, 1); mudar("otimizacao", "restricoes", rest, true); } }, "✕"))),
      h("div", { class: "acoes-linha" }, h("button", { class: "btn", onclick: () => { rest.push({ chave: todas[0].chave, operador: "<=", valor: 0 }); mudar("otimizacao", "restricoes", rest, true); } }, "+ restrição")),
    ]));
    pag.append(secao("Algoritmo", [h("div", { class: "campos" },
      h("label", {}, "Algoritmo"), h("select", { onchange: e => mudar("otimizacao", "algoritmo", e.target.value) },
        [["auto", "automático (" + alg + ")"], ["ga", "GA"], ["cmaes", "CMA-ES (só contínuos)"], ["nsga2", "NSGA-II"], ["nsga3", "NSGA-III"], ["rvea", "RVEA"]]
          .map(([v, t]) => h("option", { value: v, selected: (c.algoritmo || "auto") === v || null }, t))),
      h("label", {}, "População"), campoNum(c.populacao ?? 48, v => mudar("otimizacao", "populacao", v), { min: 2, step: 1 }),
      h("label", {}, "Gerações"), campoNum(c.geracoes ?? 20, v => mudar("otimizacao", "geracoes", v), { min: 1, step: 1 }),
      h("label", {}, "Semente"), campoNum(c.semente ?? 0, v => mudar("otimizacao", "semente", v), { step: 1 }),
      h("label", {}, "Precisão"), segmentado(NIVEIS, c.nivel || "rapido", v => mudar("otimizacao", "nivel", v, true)),
      nativo ? null : [h("label", {}, "Este Rhino"), segmentado([["principal", "Principal"], ["trabalhador", "Trabalhador"]], c.modo || "principal", v => mudar("otimizacao", "modo", v, true))]),
      nativo ? null : h("p", { class: "nota" }, "Trabalhador: este Rhino ajuda outro que já está otimizando (mesmos sliders).")]));
    pag.append(h("section", { id: "sec-iniciar" }));
    pag.append(secao("Gráficos", [
      h("div", { class: "abas-graf" }, [["conv", "Convergência"], ["pareto", "Pareto"], ["paralelas", "Coordenadas"]].map(([v, t]) =>
        h("button", { class: ui.graf === v ? "ativo" : null, onclick: () => { ui.graf = v; desenhar(); } }, t))),
      h("div", { id: "grafico" }), h("div", { id: "sol" })]));
    barraOtim();
    setTimeout(grafico, 0);
  }

  function barraOtim() {
    const sec = document.getElementById("sec-iniciar"); if (!sec) return;
    const o = estado.otimizacao, p = o.progresso;
    sec.innerHTML = "";
    sec.append(o.rodando
      ? h("button", { class: "principal escuro", onclick: () => enviar("parar") }, "Parar", h("span", { class: "seta" }, "■"))
      : h("button", { class: "principal", onclick: () => enviar("iniciar") }, "Iniciar otimização", h("span", { class: "seta" }, "→")));
    if (p && p.historico && p.historico.length) {
      const u = p.historico[p.historico.length - 1];
      if (!u.n_frente && p.frente && p.frente.F) u.n_frente = p.frente.F.length;
      sec.append(h("div", { class: "indices", style: { marginTop: "8px", gridTemplateColumns: "repeat(3,1fr)" } },
        h("div", {}, h("div", { class: "l" }, "Geração"), h("div", { class: "v" }, u.geracao + " / " + (p.geracoes || "?"))),
        h("div", {}, h("div", { class: "l" }, "Avaliações"), h("div", { class: "v" }, fmt(u.avaliacoes, 0))),
        h("div", {}, h("div", { class: "l" }, "Na frente"), h("div", { class: "v" }, fmt(u.n_frente, 0)))));
    }
  }

  const LAYOUT = () => ({
    font: { family: "Mundial, Helvetica Neue, Helvetica, Arial, sans-serif", size: 12.5, color: "#F4F2EE" },
    paper_bgcolor: "#464645", plot_bgcolor: "#464645", margin: { l: 50, r: 12, t: 12, b: 40 }, showlegend: false,
    xaxis: { gridcolor: "#595957", zeroline: false, linecolor: "#F4F2EE", ticks: "outside", tickcolor: "#F4F2EE" },
    yaxis: { gridcolor: "#595957", zeroline: false, linecolor: "#F4F2EE", ticks: "outside", tickcolor: "#F4F2EE" },
  });

  function grafico() {
    const div = document.getElementById("grafico"); if (!div || !window.Plotly) return;
    const p = estado.otimizacao.progresso;
    const temConv = p && p.historico && p.historico.length, temFrente = p && p.frente && p.frente.F && p.frente.F.length;
    if (!(ui.graf === "conv" ? temConv : temFrente)) {
      div.innerHTML = '<div class="nota" style="padding:12px">' + (temFrente ? "Convergência só durante a otimização (mostrando o último resultado.json)." : "Sem otimização ainda.") + "</div>";
      solucao(); return;
    }
    const L = LAYOUT(), nomes = p.objetivos || [];
    let dados;
    if (ui.graf === "conv") {
      const x = p.historico.map(g => g.geracao);
      const y = nomes.length === 1 ? p.historico.map(g => g.melhor[0]) : p.historico.map(g => g.hipervolume);
      dados = [{ x, y, mode: "lines+markers", line: { color: "#E30613", width: 2, shape: "hv" }, marker: { size: 4, color: "#E30613" } }];
      L.xaxis.title = { text: "geração" }; L.yaxis.title = { text: nomes.length === 1 ? nomes[0] : "hipervolume" };
    } else if (ui.graf === "pareto") {
      const F = p.frente.F, sel = estado.otimizacao.sel;
      dados = [{ x: F.map(f => f[0]), y: F.map(f => f[1] ?? 0), mode: "markers", type: "scatter",
        marker: { size: F.map((_, i) => i === sel ? 12 : 8), color: F.map((f, i) => i === sel ? "#E30613" : (p.frente.clusters ? ["#F4F2EE", "#8C8A85", "#5B8BD6", "#F0B400", "#5DB07E"][p.frente.clusters[i] % 5] : "#F4F2EE")),
          line: { width: 0 } }, text: F.map((_, i) => "solução " + (i + 1)), hoverinfo: "text+x+y" }];
      L.xaxis.title = { text: nomes[0] }; L.yaxis.title = { text: nomes[1] || "" };
    } else {
      const F = p.frente.F;
      dados = [{ type: "parcoords", line: { color: F.map(f => f[0]), colorscale: [[0, "#8C8A85"], [1, "#E30613"]] },
        dimensions: nomes.map((n, k) => ({ label: n.split(".")[1], values: F.map(f => f[k]) })) }];
      L.margin = { l: 30, r: 30, t: 30, b: 10 };
    }
    Plotly.react(div, dados, L, { displayModeBar: false, responsive: true });
    if (ui.graf === "pareto" && !div._araraClique) {
      div._araraClique = true;
      div.on("plotly_click", ev => {
        estado.otimizacao.sel = ev.points[0].pointIndex; grafico(); solucao();
        if (estado.otimizacao.modo === "nativo") enviar("mostrar", { indice: estado.otimizacao.sel });
      });
    }
    solucao();
  }

  function solucao() {
    const box = document.getElementById("sol"); if (!box) return;
    const o = estado.otimizacao, p = o.progresso; box.innerHTML = "";
    if (o.sel === null || o.sel === undefined || !p) return;
    const f = p.frente.F[o.sel], par = (p.frente.parametros || [])[o.sel] || {};
    box.append(h("div", { class: "solucao" },
      (p.objetivos || []).map((n, k) => [h("span", { class: "k" }, n), h("b", { class: "num" }, fmt(f[k]))]),
      Object.entries(par).map(([k, v]) => [h("span", { class: "k" }, k), h("span", { class: "num" }, typeof v === "number" ? fmt(v) : v)])),
      o.modo === "nativo" ? h("div", {}, [
        h("div", { class: "acoes-linha", style: { marginTop: "8px" } },
          h("button", { class: "btn", onclick: () => enviar("mostrar", { indice: o.sel }) }, "Mostrar na vista"),
          o.solucao ? h("button", { class: "btn", onclick: () => enviar("limpar_solucao") }, "Limpar a vista") : null),
        o.solucao ? h("p", { class: "nota" }, "Na vista: ", h("b", {}, o.solucao), " (só desenho; nada entrou no documento).") : null,
        h("button", { class: "principal escuro", style: { marginTop: "8px" }, disabled: o.rodando || null,
          onclick: () => enviar("criar", { indice: o.sel }) }, "Criar no Rhino (layer nova)", h("span", { class: "seta" }, "→"))])
      : h("button", { class: "principal escuro", style: { marginTop: "8px" }, disabled: o.rodando || null,
        onclick: () => enviar("aplicar", { indice: o.sel }) }, "Aplicar no Grasshopper", h("span", { class: "seta" }, "→")));
  }

  return { receber, enviar, estado, ROTULOS, TEMAS, corT, achaPaleta };
})();
