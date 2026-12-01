// Extrai as paletas do jifto instalado (jifto.Data.dll, GradientPresets) para
// rhino/plugin/Otimiza.Cliente/paletas.json e testes/referencias/jifto/amostras_jifto.json.
// Uso (pasta deste arquivo): dotnet run ; copie paletas.json para Otimiza.Cliente e amostras_jifto.json
// e faixas_jifto.json para testes/referencias/jifto. Lê o jifto 1.5.1 instalado (caminho abaixo).
using System; using System.Linq; using System.Reflection; using System.Collections; using System.Collections.Generic; using System.Text.Json; using System.Text.Json.Nodes;
var dir = @"C:\Users\PC\AppData\Roaming\McNeel\Rhinoceros\packages\8.0\jifto\1.5.1\net8.0-windows";
AppDomain.CurrentDomain.AssemblyResolve += (s, e) => { var p = System.IO.Path.Combine(dir, new AssemblyName(e.Name).Name + ".dll"); return System.IO.File.Exists(p) ? Assembly.LoadFrom(p) : null; };
var a = Assembly.LoadFrom(System.IO.Path.Combine(dir, "jifto.Data.dll"));
var t = a.GetType("jifto.Data.GradientPresets");
const BindingFlags F = BindingFlags.Static | BindingFlags.Public | BindingFlags.NonPublic;
var interp = t.GetMethod("GetInterpolatedColor", F);
string Hex(System.Drawing.Color c) => $"#{c.R:X2}{c.G:X2}{c.B:X2}";
var grupos = new JsonArray(); var amostras = new JsonArray();
var nomesGrupo = new Dictionary<string, string> {
 ["GetAnalyticalGradients"]="Analíticas", ["GetChromaticGradients"]="Cromáticas", ["GetNaturalGradients"]="Naturais",
 ["GetSunlightPresets"]="Sol", ["GetDaylightPresets"]="Luz natural (VSC)", ["GetDaylightFactorPresets"]="Fator de luz diurna",
 ["GetSpatialDaylightAutonomyPresets"]="Autonomia de luz", ["GetSpatialDaylightAutonomyThresholdPresets"]="Autonomia de luz (passa/falha)",
 ["GetViewsPresets"]="Vistas", ["GetViewsLineOfSightPresets"]="Linha de visada", ["GetMicroclimatePresets"]="Microclima (UTCI)",
 ["GetWindPresets"]="Vento", ["GetSpeedupPresets"]="Aceleração do vento", ["GetStormwaterPresets"]="Água de chuva",
 ["GetStormwaterVelocityPresets"]="Velocidade da água", ["GetPointCloudElevationPresets"]="Nuvem de pontos", ["GetEnergyPresets"]="Energia",
 ["GetCutFillPresets"]="Corte e aterro", ["GetTerrainElevationPresets"]="Terreno: cota", ["GetTerrainSlopePresets"]="Terreno: declividade" };
var cats = new Dictionary<string,string> { ["Dynamic"]="vivas", ["Calm"]="suaves" };
void Grupo(string nome, object lista) {
  var ps = new JsonArray();
  foreach (var item in (IEnumerable)lista) {
    var tp = item.GetType(); var stops = (IList)tp.GetField("Item2").GetValue(item);
    var cores = new JsonArray(); var rot = new JsonArray(); bool temRot = false;
    foreach (var st in stops) { var c = (System.Drawing.Color)st.GetType().GetProperty("Color").GetValue(st); float pos = (float)st.GetType().GetProperty("Position").GetValue(st); var lb = (string)st.GetType().GetProperty("Label").GetValue(st);
      cores.Add(new JsonArray(double.Parse(pos.ToString("R", System.Globalization.CultureInfo.InvariantCulture), System.Globalization.CultureInfo.InvariantCulture), Hex(c))); rot.Add(lb ?? ""); temRot |= !string.IsNullOrEmpty(lb); }
    var p = new JsonObject { ["nome"] = (string)tp.GetField("Item1").GetValue(item), ["degraus"] = (bool)tp.GetField("Item3").GetValue(item),
      ["faixa_jifto"] = new JsonArray((float)tp.GetField("Item4").GetValue(item), (float)tp.GetField("Item5").GetValue(item)), ["cores"] = cores };
    if (temRot) p["rotulos_jifto"] = rot;
    ps.Add(p);
    if (amostras.Count < 400) { var am = new JsonArray(); for (int k = 0; k <= 40; k++) am.Add(Hex((System.Drawing.Color)interp.Invoke(null, new object[] { stops, k / 40f })));
      if (grupos.Count < 3) amostras.Add(new JsonObject { ["grupo"] = nome, ["nome"] = p["nome"]!.GetValue<string>(), ["t"] = "k/40, k = 0..40", ["cores"] = am }); }
  }
  grupos.Add(new JsonObject { ["grupo"] = nome, ["paletas"] = ps });
}
foreach (var n in new[] { "GetAnalyticalGradients", "GetChromaticGradients", "GetNaturalGradients" }) Grupo(nomesGrupo[n], t.GetMethod(n, F).Invoke(null, null));
foreach (var m in t.GetMethods(F).Where(m => m.Name.EndsWith("Presets") && m.GetParameters().Length == 0)) {
  var r = m.Invoke(null, null); var cs = (IEnumerable)r.GetType().GetField("Item1").GetValue(r); var f = (Delegate)r.GetType().GetField("Item2").GetValue(r);
  foreach (var c in cs) Grupo(nomesGrupo[m.Name] + " · " + cats[c.ToString()], f.DynamicInvoke(c));
}
var o = new JsonSerializerOptions { WriteIndented = false, Encoder = System.Text.Encodings.Web.JavaScriptEncoder.UnsafeRelaxedJsonEscaping };
var doc = new JsonObject { ["fonte"] = "jifto 1.5.1 (jifto.Data.dll, GradientPresets), extraído em 2026-11-30", ["grupos"] = grupos };
// uma paleta por linha: legível e diff pequeno
var sb = new System.Text.StringBuilder("{\n  \"fonte\": " + JsonSerializer.Serialize(doc["fonte"]!.GetValue<string>(), o) + ",\n  \"grupos\": [\n");
for (int i = 0; i < grupos.Count; i++) { var g = grupos[i]!.AsObject(); sb.Append("    {\"grupo\": " + JsonSerializer.Serialize(g["grupo"]!.GetValue<string>(), o) + ", \"paletas\": [\n");
  var ps = g["paletas"]!.AsArray(); for (int j = 0; j < ps.Count; j++) sb.Append("      " + ps[j]!.ToJsonString(o) + (j < ps.Count - 1 ? ",\n" : "\n"));
  sb.Append("    ]}" + (i < grupos.Count - 1 ? ",\n" : "\n")); }
sb.Append("  ]\n}\n");
System.IO.File.WriteAllText("paletas.json", sb.ToString());
System.IO.File.WriteAllText("amostras_jifto.json", new JsonObject { ["fonte"] = "jifto 1.5.1 GradientPresets.GetInterpolatedColor", ["amostras"] = amostras }.ToJsonString(o));
Console.WriteLine($"{grupos.Count} grupos, {grupos.Sum(g => g["paletas"]!.AsArray().Count)} paletas, {amostras.Count} amostras");

// faixas: GradientBinding(stops, nome, stepped).GenerateSteppedColors(n) das paletas gerais → faixas_jifto.json
{
  var gb = a.GetType("jifto.Data.GradientBinding"); var gs = a.GetType("jifto.Data.GradientStop");
  const BindingFlags I = BindingFlags.Instance | BindingFlags.Public | BindingFlags.NonPublic;
  var fx = new JsonArray();
  foreach (var (m, g) in new[] { ("GetAnalyticalGradients", "Analíticas"), ("GetChromaticGradients", "Cromáticas"), ("GetNaturalGradients", "Naturais") })
    foreach (var item in (IEnumerable)t.GetMethod(m, F).Invoke(null, null)) {
      var tp = item.GetType(); string nome = (string)tp.GetField("Item1").GetValue(item); bool st = (bool)tp.GetField("Item3").GetValue(item);
      var b = Activator.CreateInstance(gb, new object[] { typeof(Enumerable).GetMethod("Cast").MakeGenericMethod(gs).Invoke(null, new object[] { (IEnumerable)tp.GetField("Item2").GetValue(item) }), nome, st });
      var item2 = new JsonObject { ["grupo"] = g, ["nome"] = nome, ["degraus"] = st };
      foreach (var n in new[] { 2, 4, 7, 11 })
        item2[n.ToString()] = new JsonArray(((Array)gb.GetMethod("GenerateSteppedColors", I).Invoke(b, new object[] { n })).Cast<System.Drawing.Color>().Select(c => (JsonNode)Hex(c)).ToArray());
      fx.Add(item2);
    }
  System.IO.File.WriteAllText("faixas_jifto.json", fx.ToJsonString(o));
}
