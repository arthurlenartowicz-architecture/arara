// Painel "Otimiza" do Rhino (4f4): um WebView (WebView2) com a página web/painel.html (estilo suíço,
// trilho de ícones como o jifto). A lógica fica no EstadoPainel; aqui só a ponte JS ↔ C#.
using System;
using System.IO;
using System.Runtime.InteropServices;
using Eto.Drawing;
using Eto.Forms;
using Rhino;
using Rhino.UI;

namespace Otimiza.Plugin
{
    [Guid("7c4e2a91-5d3b-4f86-9a17-e0b6c8d24f53")]
    public sealed class PainelOtimiza : Panel, IPanel
    {
        readonly WebView web = new WebView();

        public static Guid Id => typeof(PainelOtimiza).GUID;

        public PainelOtimiza(uint documentSerialNumber)
        {
            BackgroundColor = Color.FromArgb(59, 59, 58);
            // sem isso, solto da lateral o painel podia abrir como uma janelinha de ~100 px (só o trilho)
            MinimumSize = new Size(380, 520);
            Content = web;
            // fora do evento do WebView: as ações podem rodar comandos (seleção no Rhino) e abrir diálogos
            web.MessageReceived += (s, e) => { var m = e.Message; Application.Instance.AsyncInvoke(() => EstadoPainel.Atual?.Receber(m)); };
            web.DocumentTitleChanged += (s, e) =>            // alternativa sem window.eto
            {
                var t = e.Title ?? "";
                if (!t.StartsWith("otimiza:")) return;
                int i = t.IndexOf(':', 8);
                if (i > 0) { var m = t.Substring(i + 1); Application.Instance.AsyncInvoke(() => EstadoPainel.Atual?.Receber(m)); }
            };
            EstadoPainel.Saida += Mandar;
            string pagina = Path.Combine(Path.GetDirectoryName(typeof(PainelOtimiza).Assembly.Location) ?? "", "web", "painel.html");
            if (File.Exists(pagina)) web.Url = new Uri(pagina);
            else web.LoadHtml("<p style='font-family:sans-serif;color:#eee;background:#3b3b3a'>Não achei " + pagina +
                              ". Recompile o Otimiza.Rhino (copia a pasta web/ para bin/web/).</p>");
        }

        void Mandar(string json)
        {
            if (IsDisposed) return;            // antes da página carregar o script falha; ela pede tudo com "pronto"
            Application.Instance.AsyncInvoke(() =>
            {
                try { if (!IsDisposed) web.ExecuteScriptAsync("otimiza.receber(" + json + ")"); }
                catch (Exception) { }
            });
        }

        void IPanel.PanelShown(uint documentSerialNumber, ShowPanelReason reason) => EstadoPainel.Atual?.EnviarTudo();
        void IPanel.PanelHidden(uint documentSerialNumber, ShowPanelReason reason) { }
        void IPanel.PanelClosing(uint documentSerialNumber, bool onCloseDocument) { }

        protected override void Dispose(bool disposing)
        {
            EstadoPainel.Saida -= Mandar;
            base.Dispose(disposing);
        }
    }
}
