// Modificador de cor das análises: componente Cores → paleta da malha colorida e da legenda.
// Paletas: Ladybug (padrão) e as 294 do jifto (menu do botão direito, por grupo, com amostra);
// modificadores: cores próprias, n faixas ou contínua, inverter. A lógica fica em Paletas.cs
// (Arara.Cliente, testada no Arara.Testes).
using System;
using System.Collections.Generic;
using System.Drawing;
using System.Linq;
using System.Windows.Forms;
using GH_IO.Serialization;
using Grasshopper.Kernel;
using Grasshopper.Kernel.Types;
using Arara.Cliente;

namespace Arara.GH
{
    public sealed class PaletaGoo : GH_Goo<Paleta>
    {
        public PaletaGoo() { }
        public PaletaGoo(Paleta p) { Value = p; }
        public override bool IsValid => Value != null;
        public override string TypeName => "Paleta";
        public override string TypeDescription => "paleta de cores da malha das análises (componente Cores)";
        public override IGH_Goo Duplicate() => new PaletaGoo(Value);
        public override string ToString() => Value?.ToString() ?? "paleta vazia";
        public override object ScriptVariable() => Value;
    }

    public class CoresComponent : GH_Component
    {
        string escolhida = Paleta.Padrao.Id;

        public CoresComponent()
            : base("Cores", "Cores",
                   "Modificador de cor das análises: paleta da malha colorida e da legenda. Clique com o botão " +
                   "direito para escolher a paleta (Ladybug ou uma das 294 do jifto); inverta, divida em faixas ou " +
                   "use as suas próprias cores. Ligue a saída na entrada 'paleta' de Sol e luz ou Térmico.",
                   "Arara", "Análise") { }

        public override Guid ComponentGuid => new Guid("5e0c7a3d-91b2-4f6e-a8d4-2c7b1e9f0a63");
        public override GH_Exposure Exposure => GH_Exposure.secondary;

        protected override void RegisterInputParams(GH_InputParamManager p)
        {
            p[p.AddTextParameter("paleta", "paleta", "nome ou 'grupo / nome' (vazio = a escolhida no menu do botão direito)",
                                 GH_ParamAccess.item)].Optional = true;
            p[p.AddColourParameter("cores", "cores", "cores próprias, do mínimo ao máximo (substituem a paleta)",
                                   GH_ParamAccess.list)].Optional = true;
            p[p.AddIntegerParameter("faixas", "faixas", "0 = gradiente contínuo; n ≥ 2 = n faixas iguais; vazio = como a paleta",
                                    GH_ParamAccess.item)].Optional = true;
            p[p.AddBooleanParameter("inverter", "inverter", "do máximo para o mínimo", GH_ParamAccess.item, false)].Optional = true;
        }

        protected override void RegisterOutputParams(GH_OutputParamManager p)
        {
            p.AddGenericParameter("paleta", "paleta", "ligue na entrada 'paleta' dos componentes de análise", GH_ParamAccess.item);
            p.AddColourParameter("cores", "cores", "cores das paradas da paleta (do mínimo ao máximo)", GH_ParamAccess.list);
            p.AddTextParameter("nomes", "nomes", "todas as paletas ('grupo / nome'), para usar na entrada 'paleta'", GH_ParamAccess.list);
        }

        protected override void SolveInstance(IGH_DataAccess DA)
        {
            string? nome = null;
            DA.GetData("paleta", ref nome);
            var cores = new List<Color>();
            DA.GetDataList("cores", cores);
            int faixas = -1;
            bool temFaixas = DA.GetData("faixas", ref faixas);
            bool inverter = false;
            DA.GetData("inverter", ref inverter);
            Paleta pal;
            try
            {
                pal = cores.Count > 0 ? Paleta.Personalizada(cores.Select(c => new[] { (int)c.R, c.G, c.B }).ToList())
                                      : Paleta.Achar(string.IsNullOrWhiteSpace(nome) ? escolhida : nome);
            }
            catch (Exception ex)
            {
                AddRuntimeMessage(GH_RuntimeMessageLevel.Error, ex.Message);
                return;
            }
            if (temFaixas)
            {
                if (faixas < 0) AddRuntimeMessage(GH_RuntimeMessageLevel.Warning, "faixas < 0: ignorado");
                else pal = pal.ComFaixas(faixas);
            }
            if (inverter) pal = pal.Invertida();
            Message = pal.Nome;
            DA.SetData("paleta", new PaletaGoo(pal));
            DA.SetDataList("cores", pal.Cores.Select(c => Color.FromArgb(c[0], c[1], c[2])));
            DA.SetDataList("nomes", Paleta.Todas.Select(p => p.Id));
        }

        // ------------------------------------------------------------ menu: grupo → paleta (com amostra)
        protected override void AppendAdditionalComponentMenuItems(ToolStripDropDown menu)
        {
            Menu_AppendSeparator(menu);
            var raiz = Menu_AppendItem(menu, "Paleta: " + escolhida);
            foreach (var g in Paleta.Todas.GroupBy(p => p.Grupo))
            {
                var sub = new ToolStripMenuItem(g.Key) { Checked = g.Any(p => p.Id == escolhida) };
                foreach (var p in g)
                {
                    var id = p.Id;
                    sub.DropDownItems.Add(new ToolStripMenuItem(p.Nome + (p.Degraus ? $"  ({p.Cores.Length - 1} faixas)" : ""),
                                                                Amostra(p), (s, e) => Escolher(id))
                    { Checked = id == escolhida, ImageScaling = ToolStripItemImageScaling.None });
                }
                raiz.DropDownItems.Add(sub);
            }
        }

        void Escolher(string id)
        {
            RecordUndoEvent("Paleta");
            escolhida = id;
            ExpireSolution(true);
        }

        static readonly Dictionary<string, Bitmap> amostras = new Dictionary<string, Bitmap>();

        static Bitmap Amostra(Paleta p)
        {
            if (amostras.TryGetValue(p.Id, out var b)) return b;
            b = new Bitmap(72, 12);
            for (int x = 0; x < b.Width; x++)
            {
                var c = p.CorT((x + 0.5) / b.Width);
                for (int y = 0; y < b.Height; y++) b.SetPixel(x, y, Color.FromArgb(c[0], c[1], c[2]));
            }
            return amostras[p.Id] = b;
        }

        public override bool Write(GH_IWriter writer)
        {
            writer.SetString("arara.paleta", escolhida);
            return base.Write(writer);
        }

        public override bool Read(GH_IReader reader)
        {
            if (reader.ItemExists("arara.paleta")) escolhida = reader.GetString("arara.paleta");
            else if (reader.ItemExists("otimiza.paleta")) escolhida = reader.GetString("otimiza.paleta");   // antes do nome Arara
            return base.Read(reader);
        }
    }
}
