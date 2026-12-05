using System;
using System.Diagnostics;
using System.IO;
using System.IO.Compression;
using System.Reflection;
using System.Text;

static class Stub
{
    static void Main()
    {
        byte[] self = File.ReadAllBytes(Assembly.GetExecutingAssembly().Location);
        byte[] mark = Encoding.ASCII.GetBytes("AIHUB-" + "PAYLOAD-V1");
        for (int i = self.Length - mark.Length; i >= 0; i--)
        {
            int j = 0;
            while (j < mark.Length && self[i + j] == mark[j]) j++;
            if (j < mark.Length) continue;
            string dir = Path.Combine(Path.GetTempPath(), "aihub-" + Guid.NewGuid().ToString("N"));
            int start = i + mark.Length;
            using (var zip = new ZipArchive(new MemoryStream(self, start, self.Length - start)))
                zip.ExtractToDirectory(dir);
            Process.Start(Path.Combine(dir, "index.html"));
            return;
        }
    }
}
