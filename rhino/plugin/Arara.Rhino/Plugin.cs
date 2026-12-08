// Plugin Arara do Rhino 8 (4f4): registra o painel e os comandos, liga o desenho na vista e resolve o
// próprio assembly para o Arara.gha (que o referencia e é carregado por bytes pelo Grasshopper).
using System;
using System.Drawing;
using System.Reflection;
using Rhino;
using Rhino.PlugIns;

[assembly: System.Runtime.InteropServices.Guid("a3f05c2e-6d18-4b97-8e41-5c9d2b7f0e63")]
[assembly: PlugInDescription(DescriptionType.Organization, "Arara (TCC)")]
[assembly: PlugInDescription(DescriptionType.WebSite, "https://github.com/arthurlenartowicz-architecture/arara")]

namespace Arara.Plugin
{
    public class AraraPlugin : PlugIn
    {
        public static AraraPlugin? Instancia { get; private set; }
        public static readonly Guid IdPlugin = new Guid("a3f05c2e-6d18-4b97-8e41-5c9d2b7f0e63");

        public AraraPlugin() { Instancia = this; }

        // carrega com o Rhino: o .gha usa este assembly, e o painel liga o desenho dos rótulos
        public override PlugInLoadTime LoadTime => PlugInLoadTime.AtStartup;

        protected override LoadReturnCode OnLoad(ref string errorMessage)
        {
            AppDomain.CurrentDomain.AssemblyResolve += Resolver;
            Rhino.UI.Panels.RegisterPanel(this, typeof(PainelArara), "Arara", Icone());
            EstadoPainel.Ligar();
            return LoadReturnCode.Success;
        }

        /// <summary>O .gha (carregado por bytes) pede "Arara.Rhino": devolve este assembly já carregado.</summary>
        static Assembly? Resolver(object? s, ResolveEventArgs e) =>
            new AssemblyName(e.Name).Name == "Arara.Rhino" ? typeof(AraraPlugin).Assembly : null;

        /// <summary>Ícone do painel: quadrado cinza-escuro com o fio vermelho (sem arquivo).</summary>
        static System.Drawing.Icon Icone()
        {
            using var bmp = new Bitmap(32, 32);
            using (var g = Graphics.FromImage(bmp))
            {
                g.Clear(Color.FromArgb(30, 30, 30));
                using var b = new SolidBrush(Color.FromArgb(227, 6, 19));
                g.FillRectangle(b, 6, 22, 20, 4);
                using var p = new Pen(Color.FromArgb(244, 242, 238), 2.5f);
                g.DrawEllipse(p, 8, 5, 15, 15);
            }
            return System.Drawing.Icon.FromHandle(bmp.GetHicon());
        }
    }
}
