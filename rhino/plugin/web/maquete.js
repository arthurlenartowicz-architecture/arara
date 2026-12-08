// Maquete do painel fora do Rhino (painel.html?maquete): faz o papel do C# com dados de
// exemplo, para conferir a página no navegador. Não é usada no Rhino.
"use strict";
(() => {
  const cena = {
    epw: "C:\\Users\\PC\\Documents\\plugin-otimizacao\\data\\epw\\BRA_PR_Curitiba.838420_INMET.epw",
    local: { cidade: "Curitiba", estado: "PR", pais: "BRA", lat: -25.43, lon: -49.27, fuso: -3, alt: 908 },
    unidades: "m", mostrar: true, selecionados: 0,
    rotulos: { fachada: { n: 4, area: 76.8 }, vidro: { n: 4, area: 7.2 }, cobertura: { n: 1, area: 48 }, piso: { n: 1, area: 48 },
      entorno: { n: 1, area: 1600 }, contexto: { n: 3, area: 940.5 } },
    lote: { area: 600, descricao: "20 × 30 m, 4 lados" },
  };
  const usos = [
    { nome: "sala", area: 28, cor: "#2E5EAA" }, { nome: "cozinha", area: 12, cor: "#E0782F" },
    { nome: "quarto", area: 14, cor: "#3E8E5E" }, { nome: "banheiro", area: 5, cor: "#F0B400" },
    { nome: "corredor", area: 8, cor: "#8C8A85" },
  ];
  const config = {
    sol_luz: { nivel: "rapido", campo: "radiacao", paleta: { nome: "Otimiza / Ladybug", faixas: 0 } },
    termico: { nivel: "rapido", campo: "utci_conforto", paleta: { nome: "Microclima (UTCI) · vivas / UTCI", faixas: 0 } },
    vento: { nivel: "rapido", terreno: "cidade", campo: "velocidade_pedestre" },
    programa: { usos, adjacencias: [{ a: "sala", b: "cozinha", peso: 2 }, { a: "quarto", b: "banheiro", peso: 1 },
      { a: "sala", b: "corredor", peso: 1 }, { a: "corredor", b: "quarto", peso: 1 }],
      parede_max: 0.4, comprimento_min: 0.8, limites: { ca: ["<=", 1], taxa_ocupacao: ["<=", 50], recuo_min: [">=", 3] } },
    otimizacao: { objetivos: [{ chave: "sol_luz.da", sentido: "max" }, { chave: "sol_luz.ase", sentido: "min" }, { chave: "sol_luz.udi", sentido: "max" }],
      restricoes: [{ chave: "termico.wwr", operador: "<=", valor: 60 }], populacao: 48, geracoes: 20 },
  };
  const genes = [
    { nome: "janela N", tipo: "contínuo · 2 casas", min: 0.1, max: 0.8, valor: 0.37, usar: true },
    { nome: "janela L", tipo: "contínuo · 2 casas", min: 0.1, max: 0.8, valor: 0.37, usar: true },
    { nome: "janela S", tipo: "contínuo · 2 casas", min: 0.1, max: 0.8, valor: 0.11, usar: true },
    { nome: "janela O", tipo: "contínuo · 2 casas", min: 0.1, max: 0.8, valor: 0.2, usar: true },
    { nome: "rotação", tipo: "inteiro", min: -45, max: 45, valor: -9, usar: true },
    { nome: "material", tipo: "Value List", opcoes: ["concreto", "tijolo", "madeira"], valor: "tijolo", usar: false },
  ];
  const otimizacao = { hospedeiros: [{ id: "a", titulo: "conferir_cena.gh · Otimizar (sala)" }], escolhido: "a", genes, rodando: false, progresso: null, sel: null };

  const resultados = {
    sol_luz: { valores: { "sol_luz.radiacao_fachada": 512.4, "sol_luz.radiacao_cobertura": 1489.7, "sol_luz.fv": 9541, "sol_luz.perda_sol_entorno": 12.8,
      "sol_luz.da": 87.2, "sol_luz.sda": 96.5, "sol_luz.udi": 71.3, "sol_luz.ase": 21.5, "sol_luz.df": 3.42 }, legenda: { nome: "radiacao", unidade: "kWh/m²·ano", min: 212, max: 1520 } },
    termico: { valores: { "termico.compacidade": 0.6, "termico.wwr": 22.5, "termico.ganho_solar": 1830, "termico.utci_conforto": 78.4, "termico.utci_calor": 13.7,
      "termico.utci_frio": 7.9, "termico.carga_aquecimento": 252, "termico.carga_resfriamento": 2437, "termico.eui": 61.8, "termico.ppd": 9.4 }, legenda: { nome: "utci_conforto", unidade: "%", min: 64, max: 82 } },
    vento: { valores: { "vento.delta_cp": 0.52, "vento.lawson_desconforto": 0, "vento.lawson_inseguro": 0, "vento.lawson_sentar": 64.2,
      "vento.razao_velocidade": 0.71, "vento.velocidade_pedestre": 1.38, "vento.ventilacao_cruzada": 12.4 }, legenda: { nome: "velocidade_pedestre", unidade: "m/s", min: 0.4, max: 2.6 },
      rosa: window.MAQUETE_ROSA },
    carbono_custo: { valores: { "carbono_custo.carbono_incorporado": 12480, "carbono_custo.carbono_incorporado_m2": 260, "carbono_custo.carbono_operacional": 114,
      "carbono_custo.carbono_total": 18180, "carbono_custo.custo_construcao": 61400, "carbono_custo.custo_ciclo_vida": 116300 } },
    programa: { valores: { "programa.area_construida": 70.2, "programa.ca": 0.117, "programa.taxa_ocupacao": 11.7, "programa.altura": 3, "programa.recuo_min": 5,
      "programa.atendimento_programa": 0.93, "programa.desvio_programa": 0.11, "programa.eficiencia_planta": 0.89, "programa.adjacencia": 80, "programa.distancia_ponderada": 4.1 },
      areas: { sala: 27.4, cozinha: 10.1, quarto: 14.6, banheiro: 4.2, corredor: 7.8 }, pares: { "sala|cozinha": true, "quarto|banheiro": true, "sala|corredor": true, "corredor|quarto": false } },
    estrutura: { valores: { "estrutura.deslocamento_max": 1.84, "estrutura.energia": 0.412, "estrutura.massa": 143.5, "estrutura.utilizacao": 71.2, "estrutura.flambagem": 3.6 } },
  };

  function responder(msg) { setTimeout(() => otimiza.receber(msg), 0); }
  let timer = null;
  window.maquete = {
    receber(m) {
      switch (m.tipo) {
        case "rotular":
          if (m.rotulo === "lote") return;
          cena.rotulos[m.rotulo] = cena.rotulos[m.rotulo] || { n: 0, area: 0 };
          cena.rotulos[m.rotulo].n += 1; cena.rotulos[m.rotulo].area += 12.5;
          responder({ tipo: "cena", cena, redesenhar: true }); break;
        case "calcular":
          responder({ tipo: "calculando", modulo: m.modulo });
          setTimeout(() => otimiza.receber({ tipo: "resultado", modulo: m.modulo,
            resultado: Object.assign({ tempo: 0.4 + Math.random(), nivel: (otimiza.estado.config[m.modulo] || {}).nivel || "rapido" }, resultados[m.modulo]) }), 900);
          break;
        case "iniciar": iniciar(); break;
        case "parar": clearInterval(timer); otimizacao.rodando = false; responder({ tipo: "progresso", progresso: otimizacao.progresso, rodando: false }); break;
      }
    },
  };

  function iniciar() {
    const hist = [], ger = 20; let g = 0;
    const objetivos = (otimiza.estado.config.otimizacao.objetivos || []).map(o => o.chave);
    clearInterval(timer);
    timer = setInterval(() => {
      g++;
      const F = [];
      for (let i = 0; i < 30; i++) { const t = i / 29; F.push([80 + 14 * Math.sqrt(t) + Math.random() * (6 / g), 5 + 30 * t * t + Math.random() * (8 / g), 60 + 15 * (1 - t) + Math.random() * 3]); }
      hist.push({ geracao: g, avaliacoes: 48 * g, n_frente: 10 + Math.min(20, g), hipervolume: 0.55 + 0.4 * (1 - Math.exp(-g / 5)), melhor: [80 + 14 * (1 - Math.exp(-g / 4))] });
      const p = { historico: hist, geracoes: ger, objetivos, frente: { F, clusters: F.map((_, i) => Math.floor(i / 6)),
        parametros: F.map((_, i) => ({ "janela N": +(0.1 + 0.7 * i / 29).toFixed(2), "janela S": 0.11, "rotação": -9 + i })) } };
      otimizacao.progresso = p; otimizacao.rodando = g < ger;
      otimiza.receber({ tipo: "progresso", progresso: p, rodando: g < ger });
      if (g >= ger) clearInterval(timer);
    }, 350);
  }

  otimiza.receber({ tipo: "estado", estado: {
    servidor: { ok: true, texto: "servidor 127.0.0.1:8765 · conectado · RTX 5070" },
    catalogo: window.MAQUETE_CATALOGO, paletas: window.MAQUETE_PALETAS,
    cena, config, otimizacao, resultados: { sol_luz: Object.assign({ tempo: 0.84, nivel: "rapido" }, resultados.sol_luz) },
  } });
})();
