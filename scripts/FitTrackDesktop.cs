using System;
using System.Diagnostics;
using System.Drawing;
using System.IO;
using System.Text;
using System.Windows.Forms;
using Microsoft.Web.WebView2.Core;
using Microsoft.Web.WebView2.WinForms;

internal static class FitTrackDesktop
{
    [STAThread]
    private static void Main(string[] args)
    {
        Application.EnableVisualStyles();
        Application.SetCompatibleTextRenderingDefault(false);
        Application.Run(new FitTrackWindow(Array.IndexOf(args, "--desktop-smoke") >= 0));
    }
}

internal sealed class FitTrackWindow : Form
{
    private readonly string root = AppDomain.CurrentDomain.BaseDirectory;
    private readonly bool smoke;
    private readonly Label status;
    private readonly WebView2 view;
    private Process server;
    private Uri localUrl;
    private bool closing;

    internal FitTrackWindow(bool smoke)
    {
        this.smoke = smoke;
        Text = "FitTrack AI";
        StartPosition = FormStartPosition.CenterScreen;
        ClientSize = new Size(1180, 820);
        MinimumSize = new Size(420, 520);
        BackColor = Color.FromArgb(16, 19, 17);
        if (smoke)
        {
            Opacity = 0;
            ShowInTaskbar = false;
        }
        status = new Label
        {
            Dock = DockStyle.Fill,
            TextAlign = ContentAlignment.MiddleCenter,
            ForeColor = Color.WhiteSmoke,
            Font = new Font("Segoe UI", 12),
            Text = "Đang khởi động FitTrack…",
        };
        view = new WebView2 { Dock = DockStyle.Fill, Visible = false };
        Controls.Add(view);
        Controls.Add(status);
        Shown += StartFitTrack;
    }

    private async void StartFitTrack(object sender, EventArgs evt)
    {
        try
        {
            string python = Path.Combine(root, "runtime", "python.exe");
            if (!File.Exists(python) || !File.Exists(Path.Combine(root, "app.py")))
                throw new InvalidOperationException("Hãy giải nén toàn bộ ZIP trước khi mở FitTrack.exe.");

            string cache = Path.Combine(root, "instance", "webview2");
            var environment = await CoreWebView2Environment.CreateAsync(null, cache);
            if (closing) return;
            await view.EnsureCoreWebView2Async(environment);
            if (closing) return;
            view.CoreWebView2.Settings.AreDevToolsEnabled = false;
            view.CoreWebView2.NavigationStarting += (s, e) => e.Cancel = !IsLocalPage(e.Uri);
            view.CoreWebView2.NewWindowRequested += (s, e) => e.Handled = true;
            view.CoreWebView2.NavigationCompleted += PageLoaded;

            var start = new ProcessStartInfo
            {
                FileName = python,
                Arguments = "-B -s -u -X utf8 scripts/launch_fittrack.py --no-browser",
                WorkingDirectory = root,
                UseShellExecute = false,
                CreateNoWindow = true,
                RedirectStandardOutput = true,
                RedirectStandardError = true,
                StandardOutputEncoding = Encoding.UTF8,
                StandardErrorEncoding = Encoding.UTF8,
            };
            server = new Process { StartInfo = start, EnableRaisingEvents = true };
            server.OutputDataReceived += ServerOutput;
            server.ErrorDataReceived += (s, e) =>
            {
                if (smoke && e.Data != null) Console.Error.WriteLine(e.Data);
            };
            server.Exited += (s, e) => UpdateWindow(() =>
                ShowError("FitTrack đã dừng. Kiểm tra mạng và dung lượng trống, rồi mở lại."));
            server.Start();
            server.BeginOutputReadLine();
            server.BeginErrorReadLine();
        }
        catch (WebView2RuntimeNotFoundException)
        {
            ShowError("Máy chưa có Microsoft Edge WebView2 Runtime. Xem README để cài.");
        }
        catch (Exception error)
        {
            if (smoke) Console.Error.WriteLine(error);
            ShowError("Không mở được FitTrack. Kiểm tra quyền ghi và thư mục đã giải nén.");
        }
    }

    private bool IsLocalPage(string address)
    {
        Uri next;
        return localUrl != null && Uri.TryCreate(address, UriKind.Absolute, out next)
            && next.Scheme == localUrl.Scheme && next.Host == localUrl.Host
            && next.Port == localUrl.Port;
    }

    private void ServerOutput(object sender, DataReceivedEventArgs evt)
    {
        if (evt.Data == null) return;
        if (smoke) Console.WriteLine(evt.Data);
        const string prefix = "FitTrack: ";
        Uri address;
        if (evt.Data.StartsWith(prefix, StringComparison.Ordinal)
            && Uri.TryCreate(evt.Data.Substring(prefix.Length), UriKind.Absolute, out address)
            && address.Scheme == "http" && address.Host == "127.0.0.1")
        {
            UpdateWindow(() =>
            {
                localUrl = address;
                view.CoreWebView2.Navigate(address.AbsoluteUri);
            });
        }
        else if (evt.Data.StartsWith("Lan chay dau:", StringComparison.Ordinal))
        {
            UpdateWindow(() => status.Text =
                "Đang cài thư viện lần đầu. Giữ kết nối Internet và chờ vài phút.");
        }
    }

    private async void PageLoaded(object sender, CoreWebView2NavigationCompletedEventArgs evt)
    {
        if (!evt.IsSuccess)
        {
            ShowError("Không tải được giao diện FitTrack. Hãy thử mở lại ứng dụng.");
            return;
        }
        status.Visible = false;
        view.Visible = true;
        if (smoke)
        {
            string title = await view.ExecuteScriptAsync("document.title");
            if (title.Contains("FitTrack")) Console.WriteLine("FITTRACK_DESKTOP_READY");
        }
    }

    private void UpdateWindow(Action action)
    {
        if (!closing && IsHandleCreated)
        {
            try { BeginInvoke(new Action(() => { if (!closing) action(); })); }
            catch (InvalidOperationException) { }
        }
    }

    private void ShowError(string message)
    {
        if (closing) return;
        view.Visible = false;
        status.Visible = true;
        status.Text = message;
        if (smoke)
        {
            Console.Error.WriteLine(message);
            Environment.ExitCode = 1;
            Close();
        }
    }

    protected override void OnFormClosed(FormClosedEventArgs evt)
    {
        closing = true;
        view.Dispose();
        if (server != null)
        {
            try
            {
                if (!server.HasExited)
                {
                    // Stop the Python child and any installer it started.
                    var stop = new ProcessStartInfo
                    {
                        FileName = Path.Combine(Environment.SystemDirectory, "taskkill.exe"),
                        Arguments = "/PID " + server.Id + " /T /F",
                        UseShellExecute = false,
                        CreateNoWindow = true,
                    };
                    using (var killer = Process.Start(stop)) killer.WaitForExit(5000);
                }
            }
            catch (InvalidOperationException) { }
            catch (System.ComponentModel.Win32Exception) { }
            server.Dispose();
        }
        base.OnFormClosed(evt);
    }
}
