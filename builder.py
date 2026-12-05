"""Собирает настоящие .apk и .exe из веб-приложения: берёт готовую заготовку и вкладывает в неё файлы."""
import hashlib, io, json, os, secrets, struct, zipfile, zlib

PACKAGE = "com.aihub.gen.x0000000000"
LABEL = "AIHUBNAME_0000000000000000"
MARK = b"AIHUB-PAYLOAD-V1"

def lp(b):
    return struct.pack("<I", len(b)) + b

def patch(manifest, old, new):
    a, b = old.encode("utf-16le"), new.encode("utf-16le")
    if len(a) != len(b) or a not in manifest:
        raise ValueError("Заготовка APK не подходит")
    return manifest.replace(a, b)

def write_zip(entries):
    """ZIP с выравниванием несжатых файлов по 4 байта (этого требует Android)."""
    body, central = bytearray(), bytearray()
    for name, data, store in entries:
        raw = name.encode("utf-8")
        if store:
            method, packed = 0, data
        else:
            c = zlib.compressobj(9, zlib.DEFLATED, -15)
            method, packed = 8, c.compress(data) + c.flush()
        pad = (-(len(body) + 30 + len(raw))) % 4 if store else 0
        head = struct.pack("<HHHHHIII", 20, 0x800, method, 0, 0x21, zlib.crc32(data), len(packed), len(data))
        offset = len(body)
        body += b"PK\x03\x04" + head + struct.pack("<HH", len(raw), pad) + raw + b"\0" * pad + packed
        central += b"PK\x01\x02" + struct.pack("<H", 20) + head + struct.pack("<HHHHHII", len(raw), 0, 0, 0, 0, 0, offset) + raw
    end = b"PK\x05\x06" + struct.pack("<HHHHIIH", 0, 0, len(entries), len(entries), len(central), len(body), 0)
    return bytes(body), bytes(central), end

def sign_v2(body, central, end, key):
    """APK Signature Scheme v2, RSA PKCS#1 v1.5 + SHA-256."""
    chunks = [hashlib.sha256(b"\xa5" + struct.pack("<I", len(p)) + p).digest()
              for part in (body, central, end) for p in (part[i:i + 1048576] for i in range(0, len(part), 1048576))]
    digest = hashlib.sha256(b"\x5a" + struct.pack("<I", len(chunks)) + b"".join(chunks)).digest()
    alg = struct.pack("<I", 0x0103)
    signed = lp(lp(alg + lp(digest))) + lp(lp(bytes.fromhex(key["cert"]))) + lp(b"")
    n, d = int(key["n"], 16), int(key["d"], 16)
    size = (n.bit_length() + 7) // 8
    info = bytes.fromhex("3031300d060960864801650304020105000420") + hashlib.sha256(signed).digest()
    block = b"\x00\x01" + b"\xff" * (size - len(info) - 3) + b"\x00" + info
    signature = pow(int.from_bytes(block, "big"), d, n).to_bytes(size, "big")
    signer = lp(signed) + lp(lp(alg + lp(signature))) + lp(bytes.fromhex(key["pub"]))
    value = lp(lp(signer))
    pair = struct.pack("<QI", len(value) + 4, 0x7109871A) + value
    total = struct.pack("<Q", len(pair) + 24)
    sig_block = total + pair + total + b"APK Sig Block 42"
    new_end = end[:16] + struct.pack("<I", len(body) + len(sig_block)) + end[20:]
    return body + sig_block + central + new_end

def make_apk(assets, title, template, key):
    """assets: {имя: байты}, обязателен index.html."""
    if "index.html" not in assets:
        raise ValueError("Для приложения нужен файл index.html")
    title = "".join(c for c in title if c.isprintable() and ord(c) < 0xFFFF)[:len(LABEL)].strip() or "My App"
    # одно и то же название = то же приложение, поэтому новая версия обновляет старую
    package = "com.aihub.gen.x" + hashlib.sha256(title.encode()).hexdigest()[:10]
    entries = []
    with zipfile.ZipFile(io.BytesIO(template)) as z:
        for i in z.infolist():
            if i.filename.startswith(("META-INF/", "assets/")):
                continue
            data = z.read(i)
            if i.filename == "AndroidManifest.xml":
                data = patch(patch(data, PACKAGE, package), LABEL, title.ljust(len(LABEL)))
            entries.append((i.filename, data, i.compress_type == zipfile.ZIP_STORED))
    entries += [("assets/" + n, d, False) for n, d in assets.items()]
    return sign_v2(*write_zip(entries), key)

def make_exe(assets, stub):
    if "index.html" not in assets:
        raise ValueError("Для приложения нужен файл index.html")
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for n, d in assets.items():
            z.writestr(n, d)
    return stub + MARK + buf.getvalue()

def load(folder, name):
    path = os.path.join(folder, name)
    if not os.path.exists(path):
        raise RuntimeError(f"Нет заготовки {name}. Скачай готовое приложение из Releases.")
    with open(path, "rb") as h:
        return h.read()
