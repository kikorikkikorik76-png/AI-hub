"""Создаёт ключ подписи для APK (запускается при сборке, нужен openssl)."""
import json, subprocess, sys, tempfile, os

def run(*a):
    return subprocess.run(["openssl", *a], check=True, capture_output=True).stdout

with tempfile.TemporaryDirectory() as d:
    k, c = os.path.join(d, "k.pem"), os.path.join(d, "c.pem")
    run("req", "-x509", "-newkey", "rsa:2048", "-keyout", k, "-out", c, "-days", "10000", "-nodes", "-subj", "/CN=AI-hub")
    text = run("rsa", "-in", k, "-noout", "-text").decode()
    def field(name):
        part = text.split(name + ":", 1)[1]
        lines = []
        for line in part.split("\n")[1:]:
            if not line.startswith(" "):
                break
            lines.append(line.strip())
        return "".join(lines).replace(":", "")
    key = {"n": field("modulus"), "d": field("privateExponent"),
           "cert": run("x509", "-in", c, "-outform", "DER").hex(),
           "pub": run("rsa", "-in", k, "-pubout", "-outform", "DER").hex()}
    with open(sys.argv[1], "w") as h:
        json.dump(key, h)
