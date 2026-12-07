using System;
using System.Diagnostics;
using System.IO;
using System.IO.Compression;
using System.Reflection;
using System.Security.Cryptography;
using System.Text;
using System.Threading;

internal static class FitTrackOneFile
{
    private const string Bundle = "FitTrack.Bundle.zip";
    private const string ReadyMarker = ".fittrack-extracted";

    private static int Main(string[] args)
    {
        bool noBrowser = Array.IndexOf(args, "--no-browser") >= 0;
        try
        {
            string cache = ExtractBundle();
            var launch = new ProcessStartInfo
            {
                FileName = Path.Combine(cache, "FitTrack.exe"),
                WorkingDirectory = cache,
                Arguments = noBrowser ? "--no-browser" : "",
                UseShellExecute = false,
                RedirectStandardOutput = true,
                RedirectStandardError = true,
                StandardOutputEncoding = Encoding.UTF8,
                StandardErrorEncoding = Encoding.UTF8,
            };
            // Read private settings beside the outer EXE, outside its extracted cache.
            string settings = Path.Combine(AppDomain.CurrentDomain.BaseDirectory, ".env");
            if (File.Exists(settings))
                launch.EnvironmentVariables["FITTRACK_ENV_FILE"] = settings;
            Console.CancelKeyPress += (sender, evt) => { evt.Cancel = true; };
            using (var child = Process.Start(launch))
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
                return child.ExitCode;
            }
        }
        catch (Exception error)
        {
            Console.Error.WriteLine("FitTrack: " + error.Message);
            if (!noBrowser)
            {
                Console.WriteLine("Press Enter to close.");
                Console.ReadLine();
            }
            return 1;
        }
    }

    private static string ExtractBundle()
    {
        using (var stream = Assembly.GetExecutingAssembly().GetManifestResourceStream(Bundle))
        using (var sha = SHA256.Create())
        {
            if (stream == null)
                throw new InvalidOperationException("The FitTrack bundle is missing.");
            string version = BitConverter.ToString(sha.ComputeHash(stream)).Replace("-", "").Substring(0, 20);
            stream.Position = 0;
            long requiredBytes = 128L * 1024 * 1024;
            using (var archive = new ZipArchive(stream, ZipArchiveMode.Read, true))
                foreach (var entry in archive.Entries)
                    requiredBytes += entry.Length;
#if FITTRACK_LIGHT
            requiredBytes = Math.Max(requiredBytes, 2300L * 1024 * 1024);
#endif
            string cache = GetCachePath(version, requiredBytes);
            using (var mutex = new Mutex(false, "Local\\FitTrack_" + version))
            {
                try
                {
                    try
                    {
                        if (!mutex.WaitOne(TimeSpan.FromSeconds(30)))
                            throw new IOException("FitTrack is being extracted in another window.");
                    }
                    catch (AbandonedMutexException) { }
                    if (IsReady(cache))
                        return cache;

                    Console.WriteLine("Preparing FitTrack...");
                    stream.Position = 0;
                    using (var archive = new ZipArchive(stream, ZipArchiveMode.Read, true))
                        ExtractFiles(archive, cache);
                    File.WriteAllText(Path.Combine(cache, ReadyMarker), version);
                    return cache;
                }
                finally
                {
                    try { mutex.ReleaseMutex(); }
                    catch (ApplicationException) { }
                }
            }
        }
    }

    private static bool IsReady(string cache)
    {
        return File.Exists(Path.Combine(cache, ReadyMarker))
            && File.Exists(Path.Combine(cache, "FitTrack.exe"));
    }

    private static void ExtractFiles(ZipArchive archive, string cache)
    {
        string root = Path.GetFullPath(cache) + Path.DirectorySeparatorChar;
        foreach (var entry in archive.Entries)
        {
            string destination = Path.GetFullPath(Path.Combine(root, entry.FullName));
            if (!destination.StartsWith(root, StringComparison.OrdinalIgnoreCase))
                throw new InvalidDataException("A bundle entry points outside the FitTrack cache.");
            if (entry.Name.Length == 0)
            {
                Directory.CreateDirectory(destination);
                continue;
            }
            Directory.CreateDirectory(Path.GetDirectoryName(destination));
            // Resume an interrupted extraction by replacing only files in the bundle.
            using (var source = entry.Open())
            using (var output = new FileStream(destination, FileMode.Create, FileAccess.Write))
                source.CopyTo(output);
        }
    }

    private static string GetCachePath(string version, long requiredBytes)
    {
        string local = Path.Combine(
            Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), "FitTrack", "Apps"
        );
        string nearby = Path.Combine(AppDomain.CurrentDomain.BaseDirectory, "FitTrack_Data");
        string preferred = Environment.GetEnvironmentVariable("FITTRACK_CACHE_DIR");
        string[] roots = String.IsNullOrWhiteSpace(preferred)
            ? new[] { local, nearby }
            : new[] { Path.GetFullPath(preferred) };

        foreach (string root in roots)
        {
            string candidate = Path.Combine(root, version);
            if (IsReady(candidate)) return candidate;
        }
        foreach (string root in roots)
        {
            if (new DriveInfo(Path.GetPathRoot(root)).AvailableFreeSpace >= requiredBytes)
                return Path.Combine(root, version);
        }
        long requiredMiB = (requiredBytes + 1024 * 1024 - 1) / (1024 * 1024);
        throw new IOException("FitTrack needs " + requiredMiB + " MB of free space. Move the file to a drive with more space.");
    }
}
