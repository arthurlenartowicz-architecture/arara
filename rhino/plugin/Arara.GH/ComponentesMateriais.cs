// 4g6 · Componente Construção: escolhe uma construção, um vidro ou um acabamento da biblioteca de materiais
// (GET /materiais) e mostra U, CT e atraso calculados pelo servidor. Sai (1) a linha "chave = valor" para o
// painel opcoes das análises e do Otimizar (vale para o edifício todo) e (2), se ligar geometria, as mesmas
// superfícies com a construção só delas (Pele), para as entradas fachada/cobertura do Edifício ou entorno do
// Entorno. Nada na geometria muda.
using System;
using System.Collections.Generic;
using System.Linq;
using System.Text.Json.Nodes;
using System.Threading.Tasks;
using Grasshopper.Kernel;
using Grasshopper.Kernel.Types;
using Arara.Cliente;
using Arara.Plugin;
using Rhino;
using Rhino.Geometry;

namespace Arara.GH
{
    public class PeleGoo : GH_Goo<Pele>, IGH_PreviewData
    {
        public PeleGoo() { }
        public PeleGoo(Pele p) : base(p) { }
        public override bool IsValid => Value != null && Value.Geometria.IsValid;
        public override string TypeName => "Pele";
        public override string TypeDescription => "superfície com construção/acabamento da biblioteca (4g6)";
        public override IGH_Goo Duplicate() => new PeleGoo(Value);
        public override string ToString() => Value?.ToString() ?? "Pele vazia";
        public override object ScriptVariable() => Value;   // Edifício, Entorno e Otimizar recebem a Pele

        public BoundingBox ClippingBox => Value?.Geometria.GetBoundingBox(false) ?? BoundingBox.Empty;

        public void DrawViewportWires(GH_PreviewWireArgs args)
        {
            if (Value == null) return;
            switch (Value.Geometria)
            {
                case Brep b: args.Pipeline.DrawBrepWires(b, args.Color, 0); break;
                case Mesh m: args.Pipeline.DrawMeshWires(m, args.Color); break;
            }
        }

        public void DrawViewportMeshes(GH_PreviewMeshArgs args)
        {
            if (Value == null) return;
            switch (Value.Geometria)
            {
                case Brep b: args.Pipeline.DrawBrepShaded(b, args.Material); break;
                case Mesh m: args.Pipeline.DrawMeshShaded(m, args.Material); break;
            }
        }
    }

    public class ConstrucaoComponent : GH_Component
    {
        static JsonObject? catalogo;           // GET /materiais (um por sessão do Rhino)
        static string? erroCatalogo;
        static bool buscando;

        public ConstrucaoComponent()
            : base("Construção", "Construção",
                   "Construção, vidro ou acabamento da biblioteca de materiais (NBR 15220, LabEEE, CB3E), com U, CT e atraso " +
                   "calculados pelo servidor.\n'opcoes' = linha para o painel opcoes das análises e do Otimizar (edifício todo). " +
                   "Com 'geometria', sai a mesma geometria com a construção só dela: ligue em fachada/cobertura do Edifício " +
                   "(ou o acabamento no entorno do Entorno).",
                   "Arara", "Cena")
        { }

        public override Guid ComponentGuid => new Guid("3e8b5d17-9a42-4c6f-b0d3-7f1e2a6c9d84");

        protected override void RegisterInputParams(GH_InputParamManager p)
        {
            p[p.AddTextParameter("elemento", "elemento", "parede, cobertura, piso_solo, piso_interno, vidro ou acabamento",
                                 GH_ParamAccess.item, "parede")].Optional = true;
            p[p.AddTextParameter("id", "id", "id da biblioteca (vazio = o padrão; veja a saída 'ids')", GH_ParamAccess.item)].Optional = true;
            p[p.AddGenericParameter("geometria", "geometria", "superfícies que levam esta construção (só parede, cobertura e acabamento)",
                                    GH_ParamAccess.list)].Optional = true;
            p[p.AddTextParameter("rotulo", "rotulo", "acabamento: rótulo de todo o conjunto na linha opcoes (padrão entorno)",
                                 GH_ParamAccess.item, "entorno")].Optional = true;
            p[p.AddTextParameter("opcoes", "opcoes", "porta / raiz (como nos outros componentes)", GH_ParamAccess.list)].Optional = true;
        }

        protected override void RegisterOutputParams(GH_OutputParamManager p)
        {
            p.AddTextParameter("opcoes", "opcoes", "linha 'chave = valor' (ligue no painel opcoes das análises/Otimizar)", GH_ParamAccess.item);
            p.AddGenericParameter("geometria", "geometria", "a geometria com a construção só dela (Pele)", GH_ParamAccess.list);
            p.AddNumberParameter("U", "U", "transmitância térmica (W/m²K)", GH_ParamAccess.item);
            p.AddNumberParameter("CT", "CT", "capacidade térmica (kJ/m²K; vidro e acabamento: vazio)", GH_ParamAccess.item);
            p.AddNumberParameter("atraso", "atraso", "atraso térmico pela NBR 15220-2 (h)", GH_ParamAccess.item);
            p.AddTextParameter("resumo", "resumo", "propriedades e camadas", GH_ParamAccess.list);
            p.AddTextParameter("ids", "ids", "todos os ids deste elemento (ligue num Value List ou Panel para escolher)", GH_ParamAccess.list);
        }

        void Buscar(Opcoes op)
        {
            if (buscando) return;
            buscando = true;
            int porta = op.Int("porta", 8765);
            string raiz = ServidorGH.Raiz(this, op);
            Task.Run(() =>
            {
                try
                {
                    using var cli = new ClienteProtocolo(porta);
                    Servidor.Garantir(cli, raiz, porta);
                    catalogo = cli.Materiais();
                    erroCatalogo = null;
                }
                catch (Exception ex) { erroCatalogo = ex.Message; }
                finally { buscando = false; }
                RhinoApp.InvokeOnUiThread((Action)(() => { if (OnPingDocument() != null) ExpireSolution(true); }));
            });
        }

        protected override void SolveInstance(IGH_DataAccess DA)
        {
            string el = "parede", id = "", rotulo = "entorno";
            DA.GetData(0, ref el);
            DA.GetData(1, ref id);
            DA.GetData(3, ref rotulo);
            var linhas = new List<string>();
            DA.GetDataList(4, linhas);
            var op = Opcoes.De(linhas);
            el = (el ?? "parede").Trim().ToLowerInvariant();
            id = (id ?? "").Trim();
            if (id.ToLowerInvariant() == "padrao") id = "";
            if (!Biblioteca.Elementos.Contains(el) && el != "acabamento")
                throw new ArgumentException("elemento '" + el + "'? use " + string.Join(", ", Biblioteca.Elementos) + " ou acabamento");

            // linha do painel opcoes (edifício todo)
            if (id != "")
                DA.SetData(0, el == "acabamento" ? Biblioteca.LinhaAcabamento(rotulo ?? "entorno", id) : Biblioteca.Linha(el, id));

            // geometria com a construção só dela
            var geo = new List<IGH_Goo>();
            DA.GetDataList(2, geo);
            if (geo.Count > 0)
            {
                if (!Biblioteca.PorObjeto.Contains(el) && el != "acabamento")
                    throw new ArgumentException("por superfície só parede, cobertura ou acabamento (pisos e vidro: pela linha opcoes)");
                if (id == "") AddRuntimeMessage(GH_RuntimeMessageLevel.Remark, "sem id: a geometria sai sem construção própria");
                var saida = new List<PeleGoo>();
                foreach (var g in geo)
                {
                    GeometryBase gb = g?.ScriptVariable() switch
                    {
                        Brep b => b, Mesh m => m, Extrusion e => e.ToBrep(), BrepFace f => f.DuplicateFace(false),
                        Surface s => s.ToBrep(), Pele pe => pe.Geometria,
                        object o => throw new ArgumentException("geometria não suportada: " + o.GetType().Name),
                        null => throw new ArgumentException("geometria vazia"),
                    };
                    var antiga = g?.ScriptVariable() as Pele;     // encadear: parede de um componente, acabamento de outro
                    saida.Add(new PeleGoo(el == "acabamento"
                        ? new Pele(gb, antiga?.Construcao, id == "" ? null : id)
                        : new Pele(gb, id == "" ? null : id, antiga?.Acabamento)));
                }
                DA.SetDataList(1, saida);
            }

            // propriedades (do servidor)
            if (catalogo == null)
            {
                Buscar(op);
                AddRuntimeMessage(GH_RuntimeMessageLevel.Remark, erroCatalogo != null
                    ? "biblioteca: " + erroCatalogo : "buscando a biblioteca no servidor (liga sozinho)…");
                return;
            }
            var idUsado = id != "" ? id : (el == "acabamento" ? "" : Biblioteca.Padrao(catalogo, el) ?? "");
            var lista = el == "acabamento" ? catalogo["acabamentos"] as JsonArray : catalogo["elementos"]?[el] as JsonArray;
            DA.SetDataList(6, (lista ?? new JsonArray()).OfType<JsonObject>().Select(x => J.Texto(x["id"])));
            if (idUsado == "") return;
            var item = Biblioteca.Achar(catalogo, el, idUsado);
            if (item == null)
            {
                AddRuntimeMessage(GH_RuntimeMessageLevel.Error, "'" + idUsado + "' não é " + Biblioteca.Nome(el).ToLowerInvariant() +
                                  " da biblioteca (veja a saída 'ids')");
                return;
            }
            if (item["U"] != null) DA.SetData(2, J.Num(item["U"]));
            if (item["CT"] != null) DA.SetData(3, J.Num(item["CT"]));
            if (item["atraso"] != null) DA.SetData(4, J.Num(item["atraso"]));
            var resumo = Biblioteca.Resumo(item, el);
            if (id == "") resumo.Insert(0, "(padrão da biblioteca)");
            DA.SetDataList(5, resumo);
        }
    }
}
