import io, os, sys, unittest, zipfile
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import app

class T(unittest.TestCase):
    def test_paths(self):
        self.assertEqual(app.safe_path("../../a/b.txt"), "a/b.txt")
        self.assertEqual(app.safe_path("C:\\x.exe"), "C_/x.exe")

    def test_zip_and_assets(self):
        files = [{"name": "web/index.html", "content": "hi"}]
        self.assertEqual(list(app.web_assets(files)), ["index.html"])
        self.assertEqual(zipfile.ZipFile(io.BytesIO(app.make_zip(files))).namelist(), ["web/index.html"])

    def test_exe_payload(self):
        out = app.builder.make_exe({"index.html": b"hi"}, b"MZ")
        data = out.split(app.builder.MARK)[1]
        self.assertEqual(zipfile.ZipFile(io.BytesIO(data)).read("index.html"), b"hi")

if __name__ == "__main__":
    unittest.main()
