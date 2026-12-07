using System;
using System.Diagnostics;
using System.IO;
using System.Text;

internal static class FitTrackLauncher
{
    private static int Main(string[] args)
    {
        var root = AppDomain.CurrentDomain.BaseDirectory;
        var python = Path.Combine(root, "runtime", "python.exe");
        var script = Path.Combine(root, "scripts", "launch_fittrack.py");
        var noBrowser = Array.IndexOf(args, "--no-browser") >= 0;
        if (!File.Exists(python) || !File.Exists(script))
        {
            Console.Error.WriteLine("Extract all files from the FitTrack ZIP before opening FitTrack.exe.");
            if (!noBrowser) Console.ReadLine();
            return 1;
        }

        try
        {
            var start = new ProcessStartInfo
            {
                FileName = python,
                Arguments = "-B -s -u -X utf8 scripts/launch_fittrack.py"
                    + (noBrowser ? " --no-browser" : ""),
                WorkingDirectory = root,
                UseShellExecute = false,
                RedirectStandardOutput = true,
                RedirectStandardError = true,
                StandardOutputEncoding = Encoding.UTF8,
                StandardErrorEncoding = Encoding.UTF8,
            };
            // The child receives Ctrl+C as well and closes the local server.
            Console.CancelKeyPress += (sender, evt) => { evt.Cancel = true; };
            Console.WriteLine("FitTrack is starting...");
            using (var child = Process.Start(start))
            {
                child.OutputDataReceived += (sender, evt) =>
                {
                    if (evt.Data != null) Console.WriteLine(evt.Data);
                };
                child.ErrorDataReceived += (sender, evt) =>
                {
                    if (evt.Data != null) Console.Error.WriteLine(evt.Data);
                };
                child.BeginOutputReadLine();
                child.BeginErrorReadLine();
                child.WaitForExit();
                if (child.ExitCode != 0)
                {
                    Console.Error.WriteLine("FitTrack stopped. See the message above.");
                    if (!noBrowser) Console.ReadLine();
                }
                return child.ExitCode;
            }
        }
        catch (Exception ex)
        {
            Console.Error.WriteLine(ex.Message);
            if (!noBrowser) Console.ReadLine();
            return 1;
        }
    }
}
