"""AI-hub: локальное приложение-чат с любой ИИ по API-ключу. Только стандартная библиотека."""
import base64, io, json, os, re, secrets, shutil, subprocess, sys, tempfile, threading, webbrowser, zipfile
import urllib.error, urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

ROOT = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))
TOKEN = secrets.token_urlsafe(24)

def safe_path(name):
    parts = [p for p in str(name).replace("\\", "/").split("/") if p not in ("", ".", "..")]
    parts = [re.sub(r'[<>:"|?*\x00-\x1f]', "_", p) for p in parts]
    return "/".join(parts) or "file.txt"

def file_bytes(f):
    if f.get("base64"):
        return base64.b64decode("".join(f["content"].split()))
    return f["content"].encode("utf-8")

APK_WORKFLOW = """name: apk
on: [push, workflow_dispatch]
jobs:
  apk:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - uses: actions/setup-java@v4
        with: {distribution: temurin, java-version: 17}
      - uses: gradle/actions/setup-gradle@v4
        with: {gradle-version: "8.9"}
      - run: gradle assembleDebug
      - uses: actions/upload-artifact@v4
        with: {name: apk, path: app/build/outputs/apk/debug/*.apk}
"""

def android_project(files):
    """Заворачивает HTML-приложение в Android-проект (WebView); APK соберёт GitHub Actions."""
    out = {
        ".github/workflows/apk.yml": APK_WORKFLOW,
        "settings.gradle": 'pluginManagement{repositories{google();mavenCentral();gradlePluginPortal()}}\n'
                           'dependencyResolutionManagement{repositories{google();mavenCentral()}}\ninclude ":app"\n',
        "build.gradle": 'plugins{id "com.android.application" version "8.5.2" apply false}\n',
        "app/build.gradle": 'plugins{id "com.android.application"}\nandroid{namespace "com.aihub.app"\ncompileSdk 34\n'
                            'defaultConfig{applicationId "com.aihub.app"\nminSdk 24\ntargetSdk 34\nversionCode 1\nversionName "1.0"}}\n',
        "app/src/main/AndroidManifest.xml": '<manifest xmlns:android="http://schemas.android.com/apk/res/android">\n'
            '<uses-permission android:name="android.permission.INTERNET"/>\n<application android:label="AI-hub App">\n'
            '<activity android:name=".MainActivity" android:exported="true"><intent-filter>\n'
            '<action android:name="android.intent.action.MAIN"/><category android:name="android.intent.category.LAUNCHER"/>\n'
            '</intent-filter></activity></application></manifest>\n',
        "app/src/main/java/com/aihub/app/MainActivity.java":
            'package com.aihub.app;\nimport android.app.Activity;\nimport android.os.Bundle;\nimport android.webkit.WebView;\n'
            'public class MainActivity extends Activity {\n protected void onCreate(Bundle b){super.onCreate(b);\n'
            '  WebView w=new WebView(this);w.getSettings().setJavaScriptEnabled(true);w.getSettings().setDomStorageEnabled(true);\n'
            '  w.loadUrl("file:///android_asset/index.html");setContentView(w);}\n}\n',
    }
    result = [{"name": k, "content": v} for k, v in out.items()]
    result += [dict(f, name="app/src/main/assets/" + safe_path(f["name"])) for f in files]
    return result

def make_zip(files):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for f in files:
            z.writestr(safe_path(f["name"]), file_bytes(f))
    return buf.getvalue()

def build_exe(files, entry):
    py = shutil.which("python") or shutil.which("python3") if getattr(sys, "frozen", False) else sys.executable
    if not py or subprocess.run([py, "-m", "PyInstaller", "--version"], capture_output=True).returncode:
        raise RuntimeError("Для сборки .exe поставь Python и выполни: pip install pyinstaller")
    with tempfile.TemporaryDirectory() as d:
        for f in files:
            p = os.path.join(d, safe_path(f["name"]))
            os.makedirs(os.path.dirname(p), exist_ok=True)
            with open(p, "wb") as h:
                h.write(file_bytes(f))
        r = subprocess.run([py, "-m", "PyInstaller", "--onefile", "--distpath", "out", "./" + safe_path(entry)],
                           cwd=d, capture_output=True, text=True, errors="replace", timeout=900)
        out = os.path.join(d, "out")
        if r.returncode or not os.path.isdir(out) or not os.listdir(out):
            raise RuntimeError(r.stderr[-3000:])
        name = os.listdir(out)[0]
        with open(os.path.join(out, name), "rb") as h:
            return name, h.read()

class Handler(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def send(self, code, body, ctype="application/json", extra=None):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body)

    def local(self):
        return self.headers.get("Host", "").split(":")[0] in ("127.0.0.1", "localhost")

    def do_GET(self):
        if not self.local() or self.path != "/":
            return self.send(404, b"{}")
        with open(os.path.join(ROOT, "index.html"), encoding="utf-8") as h:
            page = h.read().replace("__TOKEN__", TOKEN)
        self.send(200, page.encode(), "text/html; charset=utf-8")

    def do_POST(self):
        if not self.local() or self.headers.get("X-Token") != TOKEN:
            return self.send(403, b'{"error":"forbidden"}')
        try:
            data = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))))
            if self.path == "/api/proxy":
                return self.proxy(data)
            if self.path == "/api/zip":
                files = android_project(data["files"]) if data.get("android") else data["files"]
                return self.send(200, make_zip(files), "application/zip")
            if self.path == "/api/exe":
                name, blob = build_exe(data["files"], data["entry"])
                return self.send(200, blob, "application/octet-stream", {"X-Name": urllib.request.quote(name)})
            self.send(404, b"{}")
        except Exception as e:
            self.send(500, json.dumps({"error": str(e)}).encode())

    def proxy(self, d):
        """Пересылает запрос провайдеру (обходит CORS) и стримит ответ."""
        if not d["url"].startswith(("https://", "http://")):
            raise ValueError("Неверный адрес API")
        body = json.dumps(d["body"]).encode() if d.get("body") is not None else None
        req = urllib.request.Request(d["url"], data=body, headers={"User-Agent": "AI-hub", **d["headers"]})
        try:
            res = urllib.request.urlopen(req, timeout=600)
        except urllib.error.HTTPError as e:
            return self.send(e.code, e.read())
        with res:
            self.send_response(200)
            self.send_header("Content-Type", res.headers.get("Content-Type", "application/json"))
            self.end_headers()
            try:
                while chunk := res.read1(4096):
                    self.wfile.write(chunk)
                    self.wfile.flush()
            except OSError:
                pass

def start_background():
    """Для Android: запускает сервер в фоне и возвращает адрес."""
    global SERVER
    if SERVER is None:
        SERVER = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=SERVER.serve_forever, daemon=True).start()
    return f"http://127.0.0.1:{SERVER.server_port}/"

SERVER = None

def main():
    port = int(os.environ.get("PORT", 0))
    server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    url = f"http://127.0.0.1:{server.server_port}/"
    print("AI-hub запущен:", url, "\nЗакрой это окно, чтобы выйти.", flush=True)
    if not os.environ.get("NO_BROWSER"):
        threading.Timer(0.5, webbrowser.open, [url]).start()
    server.serve_forever()

if __name__ == "__main__":
    main()
