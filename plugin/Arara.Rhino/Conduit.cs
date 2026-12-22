// Desenho do painel na vista (4f4): rótulos da cena (cor por rótulo), ambientes (cor por uso, com o
// nome), o campo colorido do módulo ativo e a legenda (estilo suíço, canto de baixo à esquerda).
// Só desenha: nada vai para o documento.
using System.Collections.Generic;
using System.Drawing;
using Rhino.Display;
using Rhino.Geometry;
using Point = Rhino.Geometry.Point;

namespace Arara.Plugin
{
    public sealed class ConduitArara : DisplayConduit
    {
        public CenaLida? Cena;
        public bool MostrarRotulos = true, MostrarAmbientes = true;
        public Dictionary<string, Color> CorUso = new Dictionary<string, Color>();
        public ResultadoModulo? Ativo;
        public Color CorTema = Desenho.Vermelho;
        /// <summary>4f5: solução do modo nativo (POST /gerar), cor por rótulo; só desenho.</summary>
        public List<(GeometryBase g, string rotulo)>? Solucao;

        static readonly Dictionary<string, Color> Temas = new Dictionary<string, Color>
        {
            ["sol_luz"] = Color.FromArgb(240, 180, 0), ["termico"] = Color.FromArgb(224, 120, 47),
            ["carbono_custo"] = Color.FromArgb(62, 142, 94), ["programa"] = Color.FromArgb(46, 94, 170),
            ["estrutura"] = Color.FromArgb(109, 95, 138), ["vento"] = Color.FromArgb(91, 163, 181),
            ["vistas"] = Color.FromArgb(120, 150, 70),
        };

        public static Color Tema(string modulo) => Temas.TryGetValue(modulo, out var c) ? c : Desenho.Vermelho;

        protected override void CalculateBoundingBox(CalculateBoundingBoxEventArgs e)
        {
            if (Ativo?.Malha != null) e.IncludeBoundingBox(Ativo.Malha.GetBoundingBox(false));
            if (Cena != null && (MostrarRotulos || MostrarAmbientes))
                foreach (var (g, _) in Cena.Desenho) e.IncludeBoundingBox(g.GetBoundingBox(false));
            if (Solucao != null)
                foreach (var (g, _) in Solucao) e.IncludeBoundingBox(g.GetBoundingBox(false));
        }

        protected override void PostDrawObjects(DrawEventArgs e)
        {
            var d = e.Display;
            if (Cena != null && MostrarRotulos)
                foreach (var (g, r) in Cena.Desenho)
                {
                    var cor = LeitorCena.Cores.TryGetValue(r, out var c) ? c : Color.Gray;
                    Pintar(d, g, cor, r == "vidro" ? 0.65 : 0.45);
                }
            if (Cena != null && MostrarAmbientes)
                foreach (var a in Cena.Ambientes)
                {
                    var cor = CorUso.TryGetValue(a.Nome, out var c) ? c : Color.Gray;
                    Pintar(d, a.Geometria, cor, 0.25);
                    d.DrawDot(a.Geometria.GetBoundingBox(false).Center, a.Nome, cor, Desenho.Tinta);
                }
            if (Ativo?.Malha != null) d.DrawMeshFalseColors(Ativo.Malha);
            if (Solucao != null)
                foreach (var (g, r) in Solucao)
                {
                    var cor = LeitorCena.Cores.TryGetValue(r, out var c) ? c : Desenho.Vermelho;
                    Pintar(d, g, cor, r == "vidro" ? 0.55 : 0.15);
                    if (g is Mesh m)        // contorno (sem as diagonais da triangulação)
                        foreach (var pl in m.GetNakedEdges() ?? System.Array.Empty<Polyline>()) d.DrawPolyline(pl, cor, 2);
                }
        }

        static void Pintar(DisplayPipeline d, GeometryBase g, Color cor, double transp)
        {
            var mat = new DisplayMaterial(cor, transp);
            switch (g)
            {
                case Brep b: d.DrawBrepShaded(b, mat); d.DrawBrepWires(b, cor, 1); break;
                case Extrusion x: d.DrawExtrusionWires(x, cor); break;
                case Mesh m: d.DrawMeshShaded(m, mat); break;
                case Curve c: d.DrawCurve(c, cor, 3); break;
                case Point p: d.DrawPoint(p.Location, PointStyle.RoundSimple, 7, cor); break;
            }
        }

        protected override void DrawForeground(DrawEventArgs e)
        {
            var r = Ativo;
            if (r?.Malha == null || r.Campo == null) return;
            string titulo = r.Campo.Nome.Split('.')[^1].Replace('_', ' ');
            titulo = char.ToUpperInvariant(titulo[0]) + titulo.Substring(1);
            Desenho.LegendaPainel(e.Display, e.Viewport.Bounds, r.Paleta, r.Min, r.Max, titulo,
                                  r.Campo.Unidade + " · " + r.Modulo, Tema(r.Modulo));
        }
    }
}
