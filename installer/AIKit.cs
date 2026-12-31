// "AI Kit.exe": opens the AI Kit's window with the kit's own Python (start.sh does this on Linux). It is made by
// tools/make_windows_installer.py with the C# compiler that is part of Windows, so it stays within C# 5.
//
// Before that, as start.sh does: if the version that was just installed did not manage to open its window last time, the
// version before comes back. And if an update brought a new Python for the window (folder "runtime.new"), it takes its place
// here, because a running Python cannot replace itself.
using System;
using System.Diagnostics;
using System.IO;
using System.Reflection;
using System.Security.Cryptography;
using System.Text;
using System.Threading;
using System.Windows.Forms;

[assembly: AssemblyTitle("AI Kit")]
[assembly: AssemblyProduct("AI Kit")]
[assembly: AssemblyDescription("AI Kit")]
[assembly: AssemblyCopyright("MIT License")]

static class Start
{
    static readonly string Kit = AppDomain.CurrentDomain.BaseDirectory.TrimEnd('\\');

    static string At(params string[] parts)
    {
        string p = Kit;
        foreach (string x in parts) p = Path.Combine(p, x);
        return p;
    }

    // (found the same way in launcher/aikit/plat/windows.py)
    static string Data()
    {
        string d = Environment.GetEnvironmentVariable("AIKIT_DATA");
        if (!string.IsNullOrEmpty(d)) return d;
        string f = At("data-folder.txt");
        if (File.Exists(f)) return Path.GetFullPath(Path.Combine(Kit, File.ReadAllText(f, Encoding.UTF8).Trim())).TrimEnd('\\');      // (".": this folder)
        return Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.UserProfile), "AI-Kit");
    }

    static string Quote(string a)
    {
        if (a.Length > 0 && a.IndexOfAny(new[] { ' ', '\t', '"' }) < 0) return a;
        var s = new StringBuilder("\"");
        int slashes = 0;
        foreach (char c in a)
        {
            if (c == '\\') { slashes++; continue; }
            s.Append('\\', c == '"' ? slashes * 2 + 1 : slashes);
            slashes = 0;
            s.Append(c);
        }
        return s.Append('\\', slashes * 2).Append('"').ToString();
    }

    static Process Python(string exe, string args)
    {
        var i = new ProcessStartInfo(At("runtime", exe), args);
        i.UseShellExecute = false;
        i.CreateNoWindow = true;
        i.WorkingDirectory = At("launcher");
        i.EnvironmentVariables.Remove("PYTHONHOME");
        i.EnvironmentVariables.Remove("PYTHONPATH");
        return Process.Start(i);
    }

    // The window that is closing still holds its Python: wait for it (--after PID, given by the kit when it restarts itself)
    static void WaitFor(string[] args)
    {
        int at = Array.IndexOf(args, "--after"), pid;
        if (at < 0 || at + 1 >= args.Length || !int.TryParse(args[at + 1], out pid)) return;
        try { Process.GetProcessById(pid).WaitForExit(180000); }
        catch (ArgumentException) { }
        catch (InvalidOperationException) { }
    }

    static bool Move(string from, string to)
    {
        for (int n = 0; n < 20; n++)
        {
            try { Directory.Move(from, to); return true; }
            catch (IOException) { Thread.Sleep(250); }
            catch (UnauthorizedAccessException) { Thread.Sleep(250); }
        }
        return false;
    }

    static void Drop(string folder)
    {
        try { if (Directory.Exists(folder)) Directory.Delete(folder, true); }
        catch (IOException) { }
        catch (UnauthorizedAccessException) { }
    }

    static void AfterAnUpdate()
    {
        string u = Path.Combine(Data(), "home", "update"), now = At("runtime"), fresh = At("runtime.new"), old = At("runtime.old");
        string pending = Path.Combine(u, "pending"), tried = Path.Combine(u, "tried");
        if (!File.Exists(pending))
        {
            if (File.Exists(Path.Combine(now, "python.exe"))) Drop(old);           // the new one works: the one before may go
            return;
        }
        string undo = Path.Combine(u, "previous", "launcher", "aikit", "update.py");
        if (File.Exists(tried) && File.Exists(undo))
        {
            if (Directory.Exists(old))
            {
                Drop(At("runtime.bad"));
                if (Move(now, At("runtime.bad")) && !Move(old, now)) Move(At("runtime.bad"), now);
                Drop(At("runtime.bad"));
            }
            Drop(fresh);
            string copy = Path.Combine(u, "undo.py");
            File.Copy(undo, copy, true);
            Environment.SetEnvironmentVariable("AIKIT_UPDATE_KIT", Kit);
            using (Process p = Python("python.exe", "-X utf8 " + Quote(copy) + " rollback")) p.WaitForExit(120000);
            Environment.SetEnvironmentVariable("AIKIT_UPDATE_KIT", null);
            return;
        }
        if (File.Exists(Path.Combine(fresh, ".ready")))
        {
            Drop(old);
            if (!Directory.Exists(old) && Move(now, old) && !Move(fresh, now)) Move(old, now);
        }
        File.WriteAllText(tried, "");
    }

    // The sign that this copy's window is open. Each folder has its own: another copy of the kit must not hold up this one's update.
    // (made the same way in tools/start_windows.py)
    static string OpenSign()
    {
        using (var h = SHA256.Create())
        {
            byte[] b = h.ComputeHash(Encoding.UTF8.GetBytes(Kit.ToLowerInvariant()));
            return "Local\\jinst255.AIKit.open." + BitConverter.ToString(b, 0, 8).Replace("-", "").ToLowerInvariant();
        }
    }

    [STAThread]
    static int Main(string[] args)
    {
        try
        {
            WaitFor(args);
            // (a second start while the window is open must not count as a failed one)
            bool free;
            using (new Mutex(false, OpenSign(), out free))
                if (free) AfterAnUpdate();
            var line = new StringBuilder("-X utf8 " + Quote(At("tools", "start_windows.py")));
            foreach (string a in args) line.Append(' ').Append(Quote(a));
            Python("pythonw.exe", line.ToString()).Dispose();
            return 0;
        }
        catch (Exception e)
        {
            MessageBox.Show("The AI Kit could not start:\n\n" + e.Message + "\n\nInstalling it again repairs it. Your models, chats and files stay.",
                            "AI Kit", MessageBoxButtons.OK, MessageBoxIcon.Error);
            return 1;
        }
    }
}
