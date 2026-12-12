// Cena do painel (4f4): lida pelas etiquetas (UserText arara.rotulo / arara.ambiente; 4g6: arara.construcao.parede,
// arara.construcao.cobertura e arara.acabamento), NÃO pela
// visibilidade. Objetos escondidos, trancados ou em layer desligada continuam na cena. Nada aqui altera a
// geometria do usuário: lê-se obj.Geometry sem mudar nada, e o que precisa de mudança (faces do rótulo
// "automático", blocos transformados) vira cópia. Marcar = só mudar o UserText (com desfazer).
using System;
using System.Collections.Generic;
using System.Drawing;
using System.Linq;
using System.Text.Json.Nodes;
using Arara.Cliente;
using Rhino;
using Rhino.DocObjects;
using Rhino.Geometry;
using Point = Rhino.Geometry.Point;

namespace Arara.Plugin
{
    public sealed class CenaLida
    {
        /// <summary>Entradas por rótulo, no formato das entradas do Otimizar (fachada, vidro…, barras, apoios, cargas).</summary>
        public Dictionary<string, List<object?>> Entradas = Servidor.Vazias();
        /// <summary>rótulo → (objetos, área m²) para a tabela da aba Cena.</summary>
        public SortedDictionary<string, (int n, double area)> Resumo = new SortedDictionary<string, (int, double)>();
        /// <summary>Pedaços para desenhar os rótulos na vista (já classificados no "automático").</summary>
        public List<(GeometryBase g, string rotulo)> Desenho = new List<(GeometryBase, string)>();
        /// <summary>Pisos com uso (ambiente): geometria e nome.</summary>
        public List<Ambiente> Ambientes = new List<Ambiente>();
        public List<double[]>? Lote;
        public string? ErroLote;
        public List<string> Avisos = new List<string>();
        /// <summary>4g6: "parede:id", "cobertura:id" e "acabamento:id" → nº de objetos com a etiqueta (aba Materiais).</summary>
        public SortedDictionary<string, int> Peles = new SortedDictionary<string, int>(StringComparer.Ordinal);
        /// <summary>(id, rótulo) na ordem em que entram na cena (para a conferência e para selecionar).</summary>
        public List<(Guid id, string rotulo)> Objetos = new List<(Guid, string)>();

        public JsonObject? LoteJson() => Lote != null ? ProgramaJson.Lote(Lote) : null;
    }

    public static class LeitorCena
    {
        public static readonly Dictionary<string, Color> Cores = new Dictionary<string, Color>
        {
            ["fachada"] = Color.FromArgb(225, 220, 205), ["vidro"] = Color.FromArgb(110, 170, 230),
            ["cobertura"] = Color.FromArgb(190, 120, 90), ["piso"] = Color.FromArgb(170, 170, 170),
            ["interno"] = Color.FromArgb(230, 230, 230), ["contexto"] = Color.FromArgb(150, 150, 155),
            ["entorno"] = Color.FromArgb(150, 195, 125), ["lote"] = Color.FromArgb(227, 6, 19),
            ["barra"] = Color.FromArgb(109, 95, 138), ["apoio"] = Color.FromArgb(30, 30, 30),
            ["carga"] = Color.FromArgb(224, 120, 47),
        };

        /// <summary>Todos os objetos com etiqueta: inclusive escondidos, trancados e em layer desligada.</summary>
        public static IEnumerable<RhinoObject> Etiquetados(RhinoDoc doc)
        {
            var s = new ObjectEnumeratorSettings
            {
                NormalObjects = true, LockedObjects = true, HiddenObjects = true, ActiveObjects = true,
                ReferenceObjects = true, DeletedObjects = false, IncludeLights = false, IncludeGrips = false,
                IncludePhantoms = false, VisibleFilter = false,
            };
            foreach (var o in doc.Objects.GetObjectList(s))
            {
                if (o == null || o.IsDeleted) continue;
                if (Ler(o.Attributes, Etiquetas.Rotulo) != null || Ler(o.Attributes, Etiquetas.Ambiente) != null)
                    yield return o;
            }
        }

        /// <summary>Geometria do objeto sem alterá-la: a própria (só leitura) ou, num bloco, cópias transformadas.</summary>
        public static List<GeometryBase> Geometrias(RhinoObject o)
        {
            var l = new List<GeometryBase>();
            if (o is InstanceObject io)
            {
                io.Explode(true, out RhinoObject[] partes, out _, out Transform[] xf);
                for (int i = 0; i < partes.Length; i++)
                {
                    var g = partes[i].Geometry?.Duplicate();
                    if (g == null) continue;
                    g.Transform(xf[i]);
                    l.Add(g);
                }
            }
            else if (o.Geometry != null) l.Add(o.Geometry);
            return l;
        }

        static Brep? ComoBrep(GeometryBase g) => g switch
        {
            Brep b => b, Extrusion e => e.ToBrep(), Surface s => s.ToBrep(),
            SubD sd => sd.ToBrep(SubDToBrepOptions.Default), _ => null,
        };

        /// <summary>Rótulo "automático": cada face (Brep) ou triângulo (malha) vai para fachada, cobertura ou
        /// piso pela normal. Devolve cópias; o objeto do usuário não muda.</summary>
        public static List<(GeometryBase g, string rotulo)> Classificar(GeometryBase g)
        {
            var saida = new List<(GeometryBase, string)>();
            if (g is Mesh m)
            {
                var dup = m.DuplicateMesh();
                dup.Faces.ConvertQuadsToTriangles();
                dup.FaceNormals.ComputeFaceNormals();
                var por = new Dictionary<string, Mesh>();
                for (int i = 0; i < dup.Faces.Count; i++)
                {
                    var n = dup.FaceNormals[i];
                    string r = Classificacao.PorNormal(n.X, n.Y, n.Z);
                    if (!por.TryGetValue(r, out var alvo)) por[r] = alvo = new Mesh();
                    var f = dup.Faces[i];
                    int b0 = alvo.Vertices.Count;
                    alvo.Vertices.Add(dup.Vertices[f.A]); alvo.Vertices.Add(dup.Vertices[f.B]); alvo.Vertices.Add(dup.Vertices[f.C]);
                    alvo.Faces.AddFace(b0, b0 + 1, b0 + 2);
                }
                foreach (var kv in por) { kv.Value.Normals.ComputeNormals(); saida.Add((kv.Value, kv.Key)); }
                return saida;
            }
            var b = ComoBrep(g);
            if (b == null) return saida;
            foreach (var f in b.Faces)
            {
                var face = f.DuplicateFace(false);
                if (face == null) continue;
                var dom = (f.Domain(0).Mid, f.Domain(1).Mid);
                var nv = f.NormalAt(dom.Item1, dom.Item2);
                if (f.OrientationIsReversed) nv = -nv;
                saida.Add((face, Classificacao.PorNormal(nv.X, nv.Y, nv.Z)));
            }
            return saida;
        }

        static double Area(GeometryBase g)
        {
            try
            {
                switch (g)
                {
                    case Mesh m: return AreaMassProperties.Compute(m)?.Area ?? 0;
                    case Curve c when c.IsClosed && c.IsPlanar(): return AreaMassProperties.Compute(c)?.Area ?? 0;
                    default:
                        var b = ComoBrep(g);
                        return b != null ? AreaMassProperties.Compute(b, true, false, false, false)?.Area ?? 0 : 0;
                }
            }
            catch (Exception) { return 0; }
        }

        public static CenaLida Ler(RhinoDoc doc)
        {
            var c = new CenaLida();
            double k2 = Math.Pow(Unidades.ParaMetro(doc), 2);
            void Somar(string r, double area)
            {
                c.Resumo.TryGetValue(r, out var x);
                c.Resumo[r] = (x.n + 1, x.area + area * k2);
            }
            foreach (var o in Etiquetados(doc))
            {
                string? rot = Ler(o.Attributes, Etiquetas.Rotulo);
                string? amb = Ler(o.Attributes, Etiquetas.Ambiente);
                if (!string.IsNullOrWhiteSpace(amb)) rot = "piso";           // piso com uso
                if (!Etiquetas.Valido(rot))
                {
                    if (rot != null) c.Avisos.Add("rótulo desconhecido '" + rot + "' em " + o.Id);
                    continue;
                }
                c.Objetos.Add((o.Id, rot!));
                var geos = Geometrias(o);
                // 4g6: construção e acabamento do objeto (etiquetas da aba Materiais)
                string? consPar = Ler(o.Attributes, Etiquetas.Construcao("parede"));
                string? consCob = Ler(o.Attributes, Etiquetas.Construcao("cobertura"));
                string? acab = Ler(o.Attributes, Etiquetas.Acabamento);
                foreach (var (k, v) in new[] { ("parede", consPar), ("cobertura", consCob), ("acabamento", acab) })
                    if (!string.IsNullOrWhiteSpace(v)) { c.Peles.TryGetValue(k + ":" + v, out var np); c.Peles[k + ":" + v] = np + 1; }
                if (!string.IsNullOrWhiteSpace(amb) && !string.IsNullOrWhiteSpace(acab))
                    c.Avisos.Add("piso com uso não leva acabamento (ignorado) em " + o.Id);
                object ComPele(GeometryBase g, string r)
                {
                    string? cons = r == "fachada" ? consPar : r == "cobertura" ? consCob : null;
                    return string.IsNullOrWhiteSpace(cons) && string.IsNullOrWhiteSpace(acab) ? g : new Pele(g, cons, acab);
                }
                Somar(rot!, geos.Sum(Area));
                foreach (var g in geos)
                {
                    switch (rot)
                    {
                        case "automatico":
                            foreach (var (gc, r) in Classificar(g)) { c.Entradas[r].Add(ComPele(gc, r)); c.Desenho.Add((gc, r)); }
                            break;
                        case "lote":
                            if (g is Curve cv)
                            {
                                if (c.Lote != null) c.Avisos.Add("mais de uma curva marcada como lote: vale a primeira");
                                else try { c.Lote = Geometria.PontosLote(cv); } catch (Exception ex) { c.ErroLote = ex.Message; }
                                c.Desenho.Add((g, rot));
                            }
                            break;
                        case "barra":
                            if (g is Curve) { c.Entradas["barras"].Add(g); c.Desenho.Add((g, rot)); }
                            break;
                        case "apoio":
                        case "carga":
                            if (g is Point p) { c.Entradas[rot == "apoio" ? "apoios" : "cargas"].Add(p); c.Desenho.Add((g, rot)); }
                            break;
                        default:
                            object item = g is SubD ? (object?)ComoBrep(g) ?? g : g;
                            if (!string.IsNullOrWhiteSpace(amb)) { var a = new Ambiente(amb!.Trim(), g); c.Ambientes.Add(a); item = a; }
                            else if (item is GeometryBase gb) item = ComPele(gb, rot!);
                            c.Entradas[rot!].Add(item);
                            c.Desenho.Add((g is Extrusion || g is Surface || g is SubD ? (GeometryBase?)ComoBrep(g) ?? g : g, rot!));
                            break;
                    }
                }
            }
            return c;
        }

        /// <summary>A geometria aceita para o rótulo? (superfície/malha/bloco, curva ou ponto)</summary>
        public static bool Aceita(RhinoObject o, string rotulo)
        {
            var tipo = Etiquetas.Tipo(rotulo);
            if (o is InstanceObject) return tipo == "superficie";
            return tipo switch
            {
                "curva" => o.Geometry is Curve,
                "ponto" => o.Geometry is Point,
                _ => o.Geometry is Brep || o.Geometry is Extrusion || o.Geometry is Mesh || o.Geometry is Surface || o.Geometry is SubD,
            };
        }

        /// <summary>Lê uma etiqueta; arquivos de antes do nome Arara têm a chave antiga (otimiza.*).</summary>
        public static string? Ler(ObjectAttributes a, string chave) =>
            a.GetUserString(chave) ?? a.GetUserString(Etiquetas.Antiga(chave));

        /// <summary>Põe (ou tira, com valor null) uma etiqueta. Só os atributos mudam; devolve quantos mudaram.
        /// Chame dentro de um comando (desfazer automático) ou de um registro de desfazer.</summary>
        public static int Etiquetar(RhinoDoc doc, IEnumerable<RhinoObject> objetos, string chave, string? valor)
        {
            int n = 0;
            string antiga = Etiquetas.Antiga(chave);
            foreach (var o in objetos)
            {
                var a = o.Attributes.Duplicate();
                bool temAntiga = a.GetUserString(antiga) != null;
                if (temAntiga) a.DeleteUserString(antiga);                    // migra a chave antiga (otimiza.*)
                if (valor == null) { if (a.GetUserString(chave) == null && !temAntiga) continue; a.DeleteUserString(chave); }
                else { if (a.GetUserString(chave) == valor && !temAntiga) continue; a.SetUserString(chave, valor); }
                if (doc.Objects.ModifyAttributes(o, a, true)) n++;
            }
            return n;
        }
    }
}
