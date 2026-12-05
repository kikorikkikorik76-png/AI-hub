"""AI-hub: локальное приложение-чат с любой ИИ по API-ключу. Только стандартная библиотека."""
import base64, io, json, os, re, secrets, shutil, subprocess, sys, tempfile, threading, webbrowser, zipfile
import urllib.error, urllib.request
import builder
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

def make_zip(files):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for f in files:
            z.writestr(safe_path(f["name"]), file_bytes(f))
    return buf.getvalue()

def web_assets(files):
    """Файлы веб-приложения относительно папки, где лежит index.html."""
    named = {safe_path(f["name"]): file_bytes(f) for f in files}
    index = min((n for n in named if n.split("/")[-1] == "index.html"), key=len, default=None)
    if index is None:
        raise ValueError("Для приложения нужен файл index.html")
    root = index[:-len("index.html")]
    return {n[len(root):]: d for n, d in named.items() if n.startswith(root)}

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
                return self.send(200, make_zip(data["files"]), "application/zip")
            if self.path == "/api/apk":
                blob = builder.make_apk(web_assets(data["files"]), data.get("title", ""),
                                        builder.load(ROOT, "template.apk"), json.loads(builder.load(ROOT, "key.json")))
                return self.send(200, blob, "application/octet-stream")
            if self.path == "/api/winapp":
                blob = builder.make_exe(web_assets(data["files"]), builder.load(ROOT, "stub.exe"))
                return self.send(200, blob, "application/octet-stream")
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

class Server(ThreadingHTTPServer):
    allow_reuse_address = os.name != "nt"

def make_server():
    """Постоянный порт нужен, чтобы ключи и проекты не терялись после перезапуска."""
    wanted = os.environ.get("PORT")
    for port in ([int(wanted)] if wanted else [48765, 48766, 48767, 0]):
        try:
            return Server(("127.0.0.1", port), Handler)
        except OSError:
            if port == 0 or wanted:
                raise

def start_background():
    """Для Android: запускает сервер в фоне и возвращает адрес."""
    global SERVER
    if SERVER is None:
        SERVER = make_server()
        threading.Thread(target=SERVER.serve_forever, daemon=True).start()
    return f"http://127.0.0.1:{SERVER.server_port}/"

SERVER = None

def main():
    server = make_server()
    url = f"http://127.0.0.1:{server.server_port}/"
    print("AI-hub запущен:", url, "\nЗакрой это окно, чтобы выйти.", flush=True)
    if not os.environ.get("NO_BROWSER"):
        threading.Timer(0.5, webbrowser.open, [url]).start()
    server.serve_forever()

if __name__ == "__main__":
    main()
