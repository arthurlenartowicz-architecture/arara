// Componentes da cena (4f3): Clima, Edifício, Entorno e Genes.
// A cena é só uma etiqueta (rótulo) sobre a geometria do usuário: nada é copiado para o Rhino,
// apagado, movido nem alterado. Ligue as saídas em 'cena'/'clima'/'genes' do Otimizar ou dos
// componentes de análise (ComponentesAnalise.cs).
using System;
using System.Collections.Generic;
using System.Drawing;
using System.IO;
using System.Linq;
using Grasshopper.Kernel;
using Grasshopper.Kernel.Types;
using Arara.Cliente;
using Arara.Plugin;
using Rhino.Display;
using Rhino.Geometry;

namespace Arara.GH
{
    /// <summary>Parte da cena: geometria por rótulo (fachada, vidro… ou entorno, contexto).</summary>
    public sealed class ParteCena
    {
        public string Tipo { get; }
        public Dictionary<string, List<object>> Geometria { get; } = new Dictionary<string, List<object>>();
        internal readonly List<(GeometryBase g, string rotulo)> Desenho = new List<(GeometryBase, string)>();

        public ParteCena(string tipo) { Tipo = tipo; }

        public void Adicionar(string rotulo, object? o)
        {
            if (o == null) return;
            GeometryBase? g = o switch
            {
                Ambiente a => a.Geometria,
                Pele pe => pe.Geometria,              // 4g6: componente Construção
                Mesh m => m,
                Brep b => b,
                Extrusion e => e.ToBrep(),
                BrepFace f => f.DuplicateFace(false),
                Surface s => s.ToBrep(),
                _ => throw new ArgumentException("'" + rotulo + "': geometria não suportada (" + o.GetType().Name +
                                                 "); use Brep, Surface, Extrusion ou Mesh"),
            };
            if (!Geometria.TryGetValue(rotulo, out var l)) Geometria[rotulo] = l = new List<object>();
            l.Add(o);
            if (g != null) Desenho.Add((g, rotulo));
        }

        public override string ToString() =>
            Tipo + ": " + string.Join(", ", Geometria.Select(kv => kv.Key + " " + kv.Value.Count));

        /// <summary>Junta as partes ligadas (Edifício, Entorno…) nas listas por rótulo.</summary>
        public static void Juntar(IEnumerable<object?> partes, IDictionary<string, List<object?>> destino)
        {
            foreach (var o in partes)
            {
                if (o == null) continue;
                if (!(o is ParteCena p))
                    throw new ArgumentException("'cena' recebe as saídas de Edifício/Entorno, não " + o.GetType().Name);
                foreach (var kv in p.Geometria)
                {
                    if (!destino.TryGetValue(kv.Key, out var l)) destino[kv.Key] = l = new List<object?>();
                    l.AddRange(kv.Value);
                }
            }
        }
    }

    public class ParteCenaGoo : GH_Goo<ParteCena>, IGH_PreviewData
    {
        static readonly Dictionary<string, (Color cor, double transp)> Cores = new Dictionary<string, (Color, double)>
        {
            ["fachada"] = (Color.FromArgb(225, 220, 205), 0), ["vidro"] = (Color.FromArgb(110, 170, 230), 0.6),
            ["cobertura"] = (Color.FromArgb(190, 120, 90), 0), ["piso"] = (Color.FromArgb(170, 170, 170), 0),
            ["interno"] = (Color.FromArgb(230, 230, 230), 0.3), ["contexto"] = (Color.FromArgb(150, 150, 155), 0),
            ["entorno"] = (Color.FromArgb(150, 195, 125), 0),
        };

        public ParteCenaGoo() { }
        public ParteCenaGoo(ParteCena p) : base(p) { }
        public override bool IsValid => Value != null;
        public override string TypeName => "Cena";
        public override string TypeDescription => "geometria etiquetada (Edifício ou Entorno)";
        public override IGH_Goo Duplicate() => new ParteCenaGoo(Value);
        public override string ToString() => Value?.ToString() ?? "Cena vazia";
        public override object ScriptVariable() => Value;

        public BoundingBox ClippingBox
        {
            get
            {
                var bb = BoundingBox.Empty;
                if (Value != null) foreach (var (g, _) in Value.Desenho) bb.Union(g.GetBoundingBox(false));
                return bb;
            }
        }

        public void DrawViewportWires(GH_PreviewWireArgs args)
        {
            if (Value == null) return;
            foreach (var (g, _) in Value.Desenho)
            {
                if (g is Brep b) args.Pipeline.DrawBrepWires(b, args.Color, 0);
                else if (g is Mesh m) args.Pipeline.DrawMeshWires(m, args.Color);
            }
        }

        public void DrawViewportMeshes(GH_PreviewMeshArgs args)
        {
            if (Value == null) return;
            foreach (var (g, r) in Value.Desenho)
            {
                var (cor, tr) = Cores.TryGetValue(r, out var c) ? c : (Color.Gray, 0.0);
                var mat = new DisplayMaterial(cor, tr);
                if (g is Brep b) args.Pipeline.DrawBrepShaded(b, mat);
                else if (g is Mesh m) args.Pipeline.DrawMeshShaded(m, mat);
            }
        }
    }

    /// <summary>EPW + o local do cabeçalho.</summary>
    public sealed class ClimaEpw
    {
        public string Caminho { get; }
        public CabecalhoEpw Local { get; }
        public ClimaEpw(string caminho, CabecalhoEpw local) { Caminho = caminho; Local = local; }
        public override string ToString() => "Clima " + Path.GetFileName(Caminho) + " — " + Local;
    }

    public class ClimaGoo : GH_Goo<ClimaEpw>
    {
        public ClimaGoo() { }
        public ClimaGoo(ClimaEpw c) : base(c) { }
        public override bool IsValid => Value != null;
        public override string TypeName => "Clima";
        public override string TypeDescription => "arquivo EPW";
        public override IGH_Goo Duplicate() => new ClimaGoo(Value);
        public override string ToString() => Value?.ToString() ?? "Clima vazio";
        public override object ScriptVariable() => Value;
    }

    /// <summary>Referência ao componente Genes (o Otimizar lê os sliders ligados nele).</summary>
    public sealed class GenesRef
    {
        public Guid Componente { get; }
        public int Quantos { get; }
        public GenesRef(Guid componente, int quantos) { Componente = componente; Quantos = quantos; }
        public override string ToString() => "Genes (" + Quantos + ")";
    }

    public class GenesGoo : GH_Goo<GenesRef>
    {
        public GenesGoo() { }
        public GenesGoo(GenesRef g) : base(g) { }
        public override bool IsValid => Value != null;
        public override string TypeName => "Genes";
        public override string TypeDescription => "sliders e Value Lists que o otimizador mexe";
        public override IGH_Goo Duplicate() => new GenesGoo(Value);
        public override string ToString() => Value?.ToString() ?? "Genes vazio";
        public override object ScriptVariable() => Value;
    }

    // ---------------------------------------------------------------------------- componentes
    public class ClimaComponent : GH_Component
    {
        public ClimaComponent()
            : base("Clima", "Clima",
                   "Arquivo de clima (EPW) da análise e da otimização. O local (cidade, latitude, longitude, fuso, " +
                   "altitude) vem do cabeçalho do EPW: para mudar o local, troque o arquivo.\n" +
                   "Ligue em 'clima' do Otimizar ou dos componentes de análise.",
                   "Arara", "Cena")
        { }

        public override Guid ComponentGuid => new Guid("cab0fe3f-d865-404d-9f06-863727f31211");

        protected override void RegisterInputParams(GH_InputParamManager p)
        {
            p.AddTextParameter("epw", "epw", "caminho do arquivo .epw (File Path ou Panel)", GH_ParamAccess.item);
        }

        protected override void RegisterOutputParams(GH_OutputParamManager p)
        {
            p.AddGenericParameter("clima", "clima", "clima para o Otimizar e as análises", GH_ParamAccess.item);
            p.AddTextParameter("local", "local", "cidade, latitude, longitude, fuso e altitude do EPW", GH_ParamAccess.item);
        }

        protected override void SolveInstance(IGH_DataAccess DA)
        {
            string? epw = null;
            if (!DA.GetData(0, ref epw) || string.IsNullOrWhiteSpace(epw)) return;
            epw = Path.GetFullPath(epw!.Trim().Trim('"'));
            var c = new ClimaEpw(epw, CabecalhoEpw.Ler(epw));
            DA.SetData(0, new ClimaGoo(c));
            DA.SetData(1, c.Local.ToString());
        }
    }

    public abstract class ParteComponent : GH_Component
    {
        protected ParteComponent(string nome, string desc) : base(nome, nome, desc, "Arara", "Cena") { }

        protected abstract string[] Rotulos { get; }
        protected abstract string Tipo { get; }
        protected abstract string Descricao(string rotulo);

        protected override void RegisterInputParams(GH_InputParamManager p)
        {
            foreach (var r in Rotulos)
                p[p.AddGenericParameter(r, r, Descricao(r), GH_ParamAccess.list)].Optional = true;
        }

        protected override void RegisterOutputParams(GH_OutputParamManager p)
        {
            p.AddGenericParameter("cena", "cena", "ligue em 'cena' do Otimizar ou de uma análise", GH_ParamAccess.item);
            p.AddTextParameter("resumo", "resumo", "quantas geometrias por rótulo", GH_ParamAccess.item);
        }

        protected override void SolveInstance(IGH_DataAccess DA)
        {
            var parte = new ParteCena(Tipo);
            for (int i = 0; i < Rotulos.Length; i++)
            {
                var l = new List<IGH_Goo>();
                DA.GetDataList(i, l);
                foreach (var g in l) parte.Adicionar(Rotulos[i], g?.ScriptVariable());
            }
            if (parte.Geometria.Count == 0) AddRuntimeMessage(GH_RuntimeMessageLevel.Warning, "nenhuma geometria ligada");
            DA.SetData(0, new ParteCenaGoo(parte));
            DA.SetData(1, parte.ToString());
        }
    }

    public class EdificioComponent : ParteComponent
    {
        public EdificioComponent()
            : base("Edifício",
                   "Edifício analisado: a geometria de cada entrada recebe o rótulo dela (fachada, vidro, cobertura, " +
                   "piso, interno). Aceita geometria do Grasshopper ou do Rhino (Set Multiple Breps), sem bake; nada é " +
                   "alterado. 'piso' aceita o componente Ambiente (pisos com nome de uso).")
        { }

        public override Guid ComponentGuid => new Guid("23fd1480-a8f4-4354-ba33-e93a19287100");
        protected override string[] Rotulos => Geometria.Projeto;
        protected override string Tipo => "Edifício";

        protected override string Descricao(string r) => r switch
        {
            "fachada" => "paredes externas opacas",
            "vidro" => "janelas e fachadas de vidro",
            "cobertura" => "telhados (radiação, FV)",
            "piso" => "pisos internos (luz natural a 0,8 m; aceita Ambiente)",
            _ => "outras superfícies internas (só refletem luz)",
        };
    }

    public class EntornoComponent : ParteComponent
    {
        public EntornoComponent()
            : base("Entorno",
                   "Entorno do edifício: 'entorno' = chão, praças e vizinhos avaliados (pessoas do UTCI, perda de sol); " +
                   "'contexto' = só faz sombra. É fixo: vai uma vez só ao servidor na otimização.")
        { }

        public override Guid ComponentGuid => new Guid("e897c79b-8cdd-4ed8-b977-949732f5a115");
        protected override string[] Rotulos => Geometria.Fixos;
        protected override string Tipo => "Entorno";

        protected override string Descricao(string r) => r == "entorno"
            ? "entorno avaliado (chão, praças: UTCI e perda de sol)" : "contexto (só obstrução)";
    }

    public class GenesComponent : GH_Component
    {
        public GenesComponent()
            : base("Genes", "Genes",
                   "Diz ao otimizador o que ele pode mexer: ligue aqui os sliders (contínuo/inteiro; Even/Odd = categórico) " +
                   "e Value Lists (categórico). O nome do gene é o NickName. Ligue 'genes' no Otimizar (no lugar de 'genoma').",
                   "Arara", "Cena")
        { }

        public override Guid ComponentGuid => new Guid("260186e4-696c-4587-8786-dbcb91b8c2b6");

        protected override void RegisterInputParams(GH_InputParamManager p)
        {
            p[p.AddGenericParameter("genoma", "genoma", "sliders e Value Lists", GH_ParamAccess.list)].Optional = true;
        }

        protected override void RegisterOutputParams(GH_OutputParamManager p)
        {
            p.AddGenericParameter("genes", "genes", "ligue em 'genes' do Otimizar", GH_ParamAccess.item);
            p.AddTextParameter("parametros", "parametros", "um gene por linha: nome, tipo e faixa (como vai ao servidor)",
                               GH_ParamAccess.list);
        }

        protected override void SolveInstance(IGH_DataAccess DA)
        {
            var genes = Genoma.De(this);
            DA.SetData(0, new GenesGoo(new GenesRef(InstanceGuid, genes.Count)));
            DA.SetDataList(1, genes.Select(g => g.Protocolo.ToJsonString()));
        }
    }
}
