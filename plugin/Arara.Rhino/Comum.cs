// Comum ao Arara.gha e ao painel (4f4): ambiente, unidades, servidor e desenho da malha colorida
// com a legenda. Antes ficava no .gha; agora o .gha usa estas mesmas classes a partir do .rhp.
using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.Drawing;
using System.IO;
using System.Linq;
using Arara.Cliente;
using Rhino;
using Rhino.Display;
using Rhino.Geometry;

namespace Arara.Plugin
{
    /// <summary>Piso com o nome do seu uso (sala, quarto…). Geometria intacta (cópia, sem mexer no original).</summary>
    public sealed class Ambiente
    {
        public string Nome { get; }
        public GeometryBase Geometria { get; }
        public Ambiente(string nome, GeometryBase geometria) { Nome = nome; Geometria = geometria; }
        public override string ToString() => "Ambiente " + Nome;
    }

    /// <summary>4g6: superfície com construção da biblioteca só dela (fachada ou cobertura, 4g3) e/ou acabamento
    /// (pele; o do chão do entorno entra no UTCI, 4g4). Geometria intacta; vira um item próprio da malha do rótulo.</summary>
    public sealed class Pele
    {
        public GeometryBase Geometria { get; }
        public string? Construcao { get; }
        public string? Acabamento { get; }
        public Pele(GeometryBase geometria, string? construcao, string? acabamento)
        {
            Geometria = geometria;
            Construcao = string.IsNullOrWhiteSpace(construcao) ? null : construcao!.Trim();
            Acabamento = string.IsNullOrWhiteSpace(acabamento) ? null : acabamento!.Trim();
        }
        public override string ToString() => "Pele " + (Construcao ?? "—") + (Acabamento != null ? " · " + Acabamento : "");
    }

    public static class Unidades
    {
        public static double ParaMetro(RhinoDoc? doc = null) =>
            RhinoMath.UnitScale((doc ?? RhinoDoc.ActiveDoc)?.ModelUnitSystem ?? UnitSystem.Meters, UnitSystem.Meters);
    }

    /// <summary>Pasta do projeto e subida do servidor Python.</summary>
    public static class Servidor
    {
        /// <summary>Pasta padrão do projeto: a variável de ambiente ARARA_RAIZ; senão Documentos\Arara\arara
        /// (estrutura de 19/12/2026); senão a antiga Documentos\arara_framework, se ainda existir.</summary>
        public static string RaizPadrao
        {
            get
            {
                var env = Environment.GetEnvironmentVariable("ARARA_RAIZ");
                if (!string.IsNullOrEmpty(env)) return env;
                var docs = Environment.GetFolderPath(Environment.SpecialFolder.MyDocuments);
                var nova = Path.Combine(docs, "Arara", "arara");
                var antiga = Path.Combine(docs, "arara_framework");
                return !EhRaiz(nova) && EhRaiz(antiga) ? antiga : nova;
            }
        }

        /// <summary>Uma pasta é a raiz do projeto se tiver o motor Python (motor/arara).</summary>
        public static bool EhRaiz(string dir) => Directory.Exists(Path.Combine(dir, "motor", "arara"));

        /// <summary>'raiz =' nas opções, ou a 1ª pasta acima de algum candidato (arquivo do plugin, do .gh
        /// ou do .3dm) com motor/arara; senão a padrão.</summary>
        public static string Raiz(IEnumerable<string?> candidatos, Opcoes op)
        {
            if (op.Tem("raiz")) return op.Texto("raiz", RaizPadrao);
            foreach (var c in candidatos)
            {
                if (string.IsNullOrEmpty(c)) continue;
                for (var dir = Path.GetDirectoryName(c); !string.IsNullOrEmpty(dir); dir = Path.GetDirectoryName(dir))
                    if (EhRaiz(dir))
                        return dir;
            }
            return RaizPadrao;
        }

        /// <summary>Python do servidor: o .venv da raiz ou, num worktree do git (ex.: .mat4g dentro da pasta
        /// principal), o da 1ª pasta acima que tiver um; por último o da pasta padrão. O código continua o da raiz.</summary>
        public static string Python(string raiz)
        {
            for (var dir = raiz; !string.IsNullOrEmpty(dir); dir = Path.GetDirectoryName(dir))
            {
                var py = Path.Combine(dir, ".venv", "Scripts", "python.exe");
                if (File.Exists(py)) return py;
            }
            var padrao = Path.Combine(RaizPadrao, ".venv", "Scripts", "python.exe");
            if (File.Exists(padrao)) return padrao;
            throw new ErroServidor("não achei o .venv\\Scripts\\python.exe em " + raiz + " nem nas pastas acima");
        }

        public static void Subir(string raiz, int porta)
        {
            var info = new ProcessStartInfo(Python(raiz),
                                            "-m arara.servidor --porta " + porta)
            {
                WorkingDirectory = raiz, UseShellExecute = false, CreateNoWindow = false,
            };
            info.Environment["PYTHONPATH"] = Path.Combine(raiz, "motor");
            info.Environment["PYTHONIOENCODING"] = "utf-8";
            Process.Start(info);
        }

        /// <summary>Liga o servidor se preciso e espera até 120 s.</summary>
        public static void Garantir(ClienteProtocolo cli, string raiz, int porta)
        {
            if (cli.Vivo()) return;
            Subir(raiz, porta);
            var prazo = DateTime.Now.AddSeconds(120);
            while (!cli.Vivo())
            {
                if (DateTime.Now > prazo) throw new ErroServidor("o servidor não subiu em 120 s");
                System.Threading.Thread.Sleep(500);
            }
        }

        /// <summary>Entradas por rótulo (todas as chaves que a Geometria espera, vazias).</summary>
        public static Dictionary<string, List<object?>> Vazias()
        {
            var d = new Dictionary<string, List<object?>>();
            foreach (var r in Geometria.Projeto.Concat(Geometria.Fixos).Concat(new[] { "barras", "apoios", "cargas", "secao" }))
                d[r] = new List<object?>();
            return d;
        }
    }

    /// <summary>Malha colorida de um campo e a legenda na tela (componentes de análise e painel).</summary>
    public static class Desenho
    {
        // cores do painel (estilo suíço): cinza, off-white, cinza bem escuro, vermelho
        public static readonly Color Fundo = Color.FromArgb(59, 59, 58), Tinta = Color.FromArgb(244, 242, 238),
                                     Escuro = Color.FromArgb(30, 30, 30), Cinza = Color.FromArgb(189, 185, 178),
                                     Vermelho = Color.FromArgb(227, 6, 19);
        public const string Fonte = "Mundial";

        public static Mesh MalhaColorida(CampoVariante c, double min, double max, Paleta pal)
        {
            var m = new Mesh();
            var t = c.Triangulos;
            for (int i = 0; i < c.N; i++)
            {
                var cor = pal.Cor(c.Valores[i], min, max);
                var col = Color.FromArgb(cor[0], cor[1], cor[2]);
                for (int k = 0; k < 3; k++)
                {
                    m.Vertices.Add(t[9 * i + 3 * k], t[9 * i + 3 * k + 1], t[9 * i + 3 * k + 2]);
                    m.VertexColors.Add(col);
                }
                m.Faces.AddFace(3 * i, 3 * i + 1, 3 * i + 2);
            }
            m.Normals.ComputeNormals();
            return m;
        }

        /// <summary>Legenda dos componentes de análise (4f3), como antes: à esquerda, texto preto.</summary>
        public static void LegendaSimples(DisplayPipeline d, Rectangle vista, Paleta paleta, double min, double max, string titulo)
        {
            var rot = paleta.Legenda(min, max);
            int h = vista.Height, x = 20, lado = 16, y0 = h - 40;
            for (int k = 0; k < rot.Count; k++)
            {
                var (_, texto, cor) = rot[k];
                int y = y0 - (lado + 2) * k;
                if (cor != null)
                    d.Draw2dRectangle(new Rectangle(x, y, lado, lado), Color.Black, 1, Color.FromArgb(cor[0], cor[1], cor[2]));
                d.Draw2dText(texto, Color.Black, new Point2d(x + lado + 6, cor != null ? y + 2 : y + lado - 6), false, 12);
            }
            d.Draw2dText(titulo, Color.Black, new Point2d(x, y0 - (lado + 2) * rot.Count - 4), false, 13);
        }

        /// <summary>Legenda do painel (estilo suíço): quadro cinza no canto de baixo à esquerda, título em
        /// off-white, unidade em cinza, fio na cor do tema e uma caixa por valor (de baixo para cima).</summary>
        public static void LegendaPainel(DisplayPipeline d, Rectangle vista, Paleta paleta, double min, double max,
                                         string titulo, string subtitulo, Color corTema)
        {
            var rot = paleta.Legenda(min, max);
            const int lado = 16, passo = 18, margem = 18, largura = 190;
            int n = rot.Count;
            int altura = passo * n + 74;
            int x0 = margem, yBase = vista.Height - margem;
            var caixa = new Rectangle(x0 - 10, yBase - altura, largura, altura);
            d.Draw2dRectangle(caixa, Escuro, 1, Fundo);
            int yTopo = caixa.Top + 10;
            d.Draw2dText(titulo, Tinta, new Point2d(x0, yTopo), false, 16, Fonte);
            d.Draw2dText(subtitulo, Cinza, new Point2d(x0, yTopo + 21), false, 12, Fonte);
            d.Draw2dRectangle(new Rectangle(x0, yTopo + 40, 30, 4), corTema, 0, corTema);
            for (int k = 0; k < n; k++)
            {
                var (_, texto, cor) = rot[k];
                int y = yBase - 12 - lado - passo * k;
                if (cor != null)
                    d.Draw2dRectangle(new Rectangle(x0, y, lado, lado), Escuro, 1, Color.FromArgb(cor[0], cor[1], cor[2]));
                d.Draw2dText(texto, Tinta, new Point2d(x0 + lado + 9, cor != null ? y + 1 : y + lado - 6), false, 13, Fonte);
            }
        }
    }
}
