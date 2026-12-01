// Aba Otimização do painel (4f4): até a 4f5 (parâmetros nativos) quem gera os projetos é um componente
// Otimizar aberto no Grasshopper. Ele se registra aqui (o .rhp não depende do Grasshopper) e o painel
// mexe na mesma configuração que a janela da 4f2 (salva no .gh).
using System;
using System.Collections.Generic;
using System.Linq;
using System.Text.Json.Nodes;
using Otimiza.UI;

namespace Otimiza.Plugin
{
    public interface IHospedeiroPainel : IAnfitriao
    {
        /// <summary>InstanceGuid do componente.</summary>
        string Id { get; }
        /// <summary>Ainda está num documento do Grasshopper aberto?</summary>
        bool Vivo { get; }
        /// <summary>Sliders e Value Lists ligados: [{id, nome, tipo, min, max, valor, usar, opcoes?}].</summary>
        JsonArray Genes();
        /// <summary>Muda um gene: "usar" (entra ou não no genoma) e, nos sliders, mínimo e máximo.</summary>
        void MudarGene(JsonObject gene);
    }

    public static class Hospedeiros
    {
        static readonly List<IHospedeiroPainel> lista = new List<IHospedeiroPainel>();
        public static event Action? Mudou;

        public static IReadOnlyList<IHospedeiroPainel> Todos
        {
            get { lock (lista) { lista.RemoveAll(h => !h.Vivo); return lista.ToList(); } }
        }

        public static void Registrar(IHospedeiroPainel h)
        {
            lock (lista) { if (!lista.Contains(h)) lista.Add(h); }
            Mudou?.Invoke();
        }

        public static void Remover(IHospedeiroPainel h)
        {
            lock (lista) lista.Remove(h);
            Mudou?.Invoke();
        }

        public static IHospedeiroPainel? Achar(string? id) => Todos.FirstOrDefault(h => h.Id == id) ?? Todos.FirstOrDefault();
    }
}
