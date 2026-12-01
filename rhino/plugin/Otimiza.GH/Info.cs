using System;
using System.IO;
using System.Linq;
using System.Reflection;
using Grasshopper.Kernel;

namespace Otimiza.GH
{
    public class OtimizaInfo : GH_AssemblyInfo
    {
        public override string Name => "Otimiza";
        public override string Description =>
            "Otimização multiobjetivo: o Grasshopper gera, o motor em Python avalia na GPU (TCC).";
        public override Guid Id => new Guid("5b0f3c1e-2a47-4f8e-9d36-7c1a9e4b8d21");
        public override string AuthorName => "plugin-otimizacao";
        public override string Version => "0.2.0";
    }

    /// <summary>Desde a 4f4 o .gha depende do Otimiza.Rhino.rhp (biblioteca comum + painel). O .rhp carrega
    /// com o Rhino e resolve a si mesmo; se não estiver instalado, carrega o .rhp ao lado do .gha (nas pastas
    /// de componentes do Grasshopper) só como biblioteca, para os componentes funcionarem sem o painel.</summary>
    public class PrioridadeOtimiza : GH_AssemblyPriority
    {
        const string Nome = "Otimiza.Rhino";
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
                Rhino.RhinoApp.WriteLine("Otimiza: o plugin Otimiza.Rhino não está instalado; usando " + arq +
                                         " só como biblioteca (arraste o .rhp para o Rhino para ter o painel).");
                break;
            }
            return GH_LoadingInstruction.Proceed;
        }

        static Assembly? Carregado() => AppDomain.CurrentDomain.GetAssemblies().FirstOrDefault(a => a.GetName().Name == Nome);
    }
}
