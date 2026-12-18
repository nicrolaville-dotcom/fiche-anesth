#!/usr/bin/env python3
"""Fiches protégées par mot de passe (planning, numéros) : seul le contenu CHIFFRÉ est mis dans le dépôt.

Usage (en local, les fichiers en clair ne sont jamais ajoutés au dépôt) :
  PRIVE_MDP='…' python3 build/prive.py numeros  Codes_et_numeros.docx   prive/numeros.enc
  PRIVE_MDP='…' python3 build/prive.py planning Planning_DEC.pdf Planning_JAN.pdf prive/planning.enc

- numeros : tout le Word « Codes et numéros » (codes de porte compris, puisque c'est chiffré) ;
  ses Titre 1 et Titre 2 deviennent le sommaire de la fiche.
- planning : chaque PDF devient une image (zoom au toucher) + le PDF lui-même, intégrés au fichier chiffré.
Chiffrement : AES-256-GCM, clé dérivée du mot de passe par PBKDF2-SHA256 (même schéma que app/app.js).
"""
import base64, html, json, os, re, subprocess, sys, tempfile
from pathlib import Path

from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC
from cryptography.hazmat.primitives import hashes
from PIL import Image

ITER = 250_000


def encrypt(text, password, out):
    salt, iv = os.urandom(16), os.urandom(12)
    key = PBKDF2HMAC(hashes.SHA256(), 32, salt, ITER).derive(password.encode())
    ct = AESGCM(key).encrypt(iv, text.encode(), None)
    b = lambda x: base64.b64encode(x).decode()
    Path(out).write_text(json.dumps({"v": 1, "iter": ITER, "salt": b(salt), "iv": b(iv), "ct": b(ct)}))


def numeros(docx):
    d = json.loads(subprocess.run(["pandoc", docx, "-t", "json"], capture_output=True, check=True).stdout)
    h = subprocess.run(["pandoc", "-f", "json", "-t", "html5", "--wrap=none"], input=json.dumps(d).encode(),
                       capture_output=True, check=True).stdout.decode()
    h = re.sub(r' style="[^"]*"', "", h)
    h = re.sub(r"<colgroup>.*?</colgroup>", "", h, flags=re.S)
    h = h.replace("<table", '<div class="tw"><table').replace("</table>", "</table></div>")
    secs, k = [], 0

    def sid(m):
        nonlocal k
        k += 1
        secs.append({"id": f"s{k}", "title": html.unescape(re.sub(r"<[^>]+>", "", m.group(3))).strip()})
        return f'<h{m.group(1)} id="s{k}">{m.group(3)}</h{m.group(1)}>'
    h = re.sub(r"<h3([^>]*)>(.*?)</h3>", r"<h4\1>\2</h4>", h, flags=re.S)
    h = re.sub(r"<h2([^>]*)>(.*?)</h2>", r"<h3\1>\2</h3>", h, flags=re.S)
    h = re.sub(r"<h1([^>]*)>(.*?)</h1>", r"<h2\1>\2</h2>", h, flags=re.S)
    h = re.sub(r"<h([23])([^>]*)>(.*?)</h\1>", sid, h, flags=re.S)
    return {"html": h, "sections": secs}


def planning(pdfs):
    tmp = Path(tempfile.mkdtemp())
    parts, secs = [], []
    for k, pdf in enumerate(pdfs, 1):
        name = re.sub(r"^[0-9a-f]{8}-", "", Path(pdf).stem, flags=re.I)
        name = re.sub(r"[_ ]+", " ", name).strip()
        name = re.sub(r"(?i)^planning\s*", "", name).capitalize().replace("Decembre", "Décembre")
        base = tmp / f"p{k}"
        subprocess.run(["pdftoppm", "-r", "220", "-png", "-singlefile", "-f", "1", "-l", "1", pdf, str(base)], check=True)
        im = Image.open(str(base) + ".png").convert("RGB")
        bbox = Image.eval(im, lambda x: 255 - x).getbbox()
        if bbox:
            im = im.crop(bbox)
        im.save(tmp / f"p{k}.webp", "WEBP", quality=82, method=5)
        img = base64.b64encode((tmp / f"p{k}.webp").read_bytes()).decode()
        pdf64 = base64.b64encode(Path(pdf).read_bytes()).decode()
        secs.append({"id": f"s{k}", "title": name})
        parts.append(f'<h2 id="s{k}">{html.escape(name)}</h2>'
                     f'<p class="pdfopen"><a href="data:application/pdf;base64,{pdf64}" download="Planning {html.escape(name)}.pdf">Ouvrir le PDF</a>'
                     f' <span class="muted">· touchez le planning pour l\'agrandir</span></p>'
                     f'<div class="pdfpages"><img src="data:image/webp;base64,{img}" alt="Planning {html.escape(name)}"></div>')
    return {"html": "".join(parts), "sections": secs}


if __name__ == "__main__":
    pw = os.environ.get("PRIVE_MDP")
    if not pw or len(sys.argv) < 4:
        sys.exit(__doc__)
    kind, srcs, out = sys.argv[1], sys.argv[2:-1], sys.argv[-1]
    data = numeros(srcs[0]) if kind == "numeros" else planning(srcs)
    encrypt(json.dumps(data, ensure_ascii=False), pw, out)
    print(f"{out} : {len(data['sections'])} sections, {Path(out).stat().st_size / 1e6:.1f} Mo")
