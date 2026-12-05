import io, os, sys, unittest, zipfile
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import app

class T(unittest.TestCase):
    def test_paths(self):
        self.assertEqual(app.safe_path("../../a/b.txt"), "a/b.txt")
        self.assertEqual(app.safe_path("C:\\x.exe"), "C_/x.exe")

    def test_zip(self):
        files = app.android_project([{"name": "index.html", "content": "hi"}])
        names = zipfile.ZipFile(io.BytesIO(app.make_zip(files))).namelist()
        self.assertIn("app/src/main/assets/index.html", names)
        self.assertIn(".github/workflows/apk.yml", names)

if __name__ == "__main__":
    unittest.main()
