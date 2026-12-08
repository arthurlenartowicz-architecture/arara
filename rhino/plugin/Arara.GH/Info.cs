using System;
using System.IO;
using System.Linq;
using System.Reflection;
using Grasshopper.Kernel;

namespace Arara.GH
{
    public class AraraInfo : GH_AssemblyInfo
    {
        public override string Name => "Arara";
        public override string Description =>
            "Arara: A GPU-accelerated, massively parallel, simulation-based and surrogate-assisted multi-objective evolutionary optimization framework for performance-driven architectural design, integrated into Rhino and Grasshopper.";
        public override Guid Id => new Guid("5b0f3c1e-2a47-4f8e-9d36-7c1a9e4b8d21");
        public override string AuthorName => "Arara";
        public override string Version => "0.2.0";
    }

    /// <summary>Desde a 4f4 o .gha depende do Arara.Rhino.rhp (biblioteca comum + painel). O .rhp carrega
    /// com o Rhino e resolve a si mesmo; se não estiver instalado, carrega o .rhp ao lado do .gha (nas pastas
    /// de componentes do Grasshopper) só como biblioteca, para os componentes funcionarem sem o painel.</summary>
    public class PrioridadeArara : GH_AssemblyPriority
    {
        const string Nome = "Arara.Rhino";
        static readonly Guid IdPlugin = new Guid("a3f05c2e-6d18-4b97-8e41-5c9d2b7f0e63");

        public override GH_LoadingInstruction PriorityLoad()
        {
            if (Carregado() != null) return GH_LoadingInstruction.Proceed;
            try { Rhino.PlugIns.PlugIn.LoadPlugIn(IdPlugin); } catch { }
            if (Carregado() != null) return GH_LoadingInstruction.Proceed;
            foreach (var pasta in Grasshopper.Folders.AssemblyFolders.Select(f => f.Folder))
            {
                var arq = Path.Combine(pasta, Nome + ".rhp");
                if (!File.Exists(arq)) continue;
                var asm = Assembly.LoadFrom(arq);
                AppDomain.CurrentDomain.AssemblyResolve += (s, e) => new AssemblyName(e.Name).Name == Nome ? asm : null;
                Rhino.RhinoApp.WriteLine("Arara: o plugin Arara.Rhino não está instalado; usando " + arq +
                                         " só como biblioteca (arraste o .rhp para o Rhino para ter o painel).");
                break;
            }
            return GH_LoadingInstruction.Proceed;
        }

        static Assembly? Carregado() => AppDomain.CurrentDomain.GetAssemblies().FirstOrDefault(a => a.GetName().Name == Nome);
    }
}
