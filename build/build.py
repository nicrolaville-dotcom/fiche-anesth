#!/usr/bin/env python3
"""Découpe le Word des fiches (styles Titre 1/2/3) en une PWA statique hors ligne.

Usage : python3 build/build.py word/fiches.docx [word/autre.docx …] site/
Dépendances : pandoc, Pillow, et LibreOffice (pour convertir les images EMF/WMF).
"""
import hashlib, html, json, os, re, shutil, subprocess, sys, tempfile, unicodedata
from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
APP = ROOT / "app"

# Titre 1 du Word -> (branche, domaine). Clés comparées sans accents/casse/ponctuation.
H1_MAP = {
    "": ("Adulte", "Anesthésie"),  # 1er Titre 1 du Word laissé vide (« : ») = Anesthésie adulte
    "anesthesie": ("Adulte", "Anesthésie"),
    "reanimation": ("Adulte", "Réanimation"),
    "reanimation usc": ("Adulte", "Réanimation"),
    "infectiologie": ("Adulte", "Infectiologie"),
    "anesthesie pediatrique": ("Pédiatrie", "Anesthésie"),
    "reanimation pediatrique": ("Pédiatrie", "Réanimation"),
    "protocoles locaux bicetre": ("Pédiatrie", "Protocoles locaux Bicêtre"),
}
BRANCH_ORDER = ["Pédiatrie", "Adulte", "Urgence", "Autres"]
URGENCE = ROOT / "urgence"  # partie URGENCE : PDF affichés tels quels, décrits dans urgence/urgence.json
# Autres fiches PDF ajoutées dans une partie existante (même format de JSON que urgence.json)
PDF_PARTS = [ROOT / "bicetre" / "bicetre.json"]
DOMAIN_ORDER = ["Anesthésie", "Réanimation", "Protocoles locaux Bicêtre", "Infectiologie"]
MAX_IMG_W = 1600


def norm(s):
    s = unicodedata.normalize("NFD", s)
    s = "".join(c for c in s if unicodedata.category(c) != "Mn").lower()
    return re.sub(r"[^a-z0-9]+", " ", s).strip()


def slug(s):
    return norm(s).replace(" ", "-")[:60] or "x"


MARK = re.compile(r"⟦[^⟧]*⟧")

HIGHLIGHT = {"yellow": "#ffff00", "green": "#00ff00", "cyan": "#00ffff", "magenta": "#ff00ff", "blue": "#0000ff",
             "red": "#ff0000", "darkBlue": "#00008b", "darkCyan": "#008b8b", "darkGreen": "#006400",
             "darkMagenta": "#800080", "darkRed": "#8b0000", "darkYellow": "#808000", "darkGray": "#a9a9a9",
             "lightGray": "#d3d3d3", "black": "#000000", "white": "#ffffff"}


def mark_formatting(src, dst):
    """Pandoc ignore les couleurs du Word. On les inscrit dans le texte sous forme de marqueurs
    ⟦c=RRGGBB;h=...;s=RRGGBB⟧…⟦/⟧ (couleur, surlignage, trame de texte) et ⟦bg=RRGGBB⟧ (trame de cellule),
    que l'on retransforme en styles CSS après la conversion HTML."""
    import zipfile
    from lxml import etree
    W = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
    q = lambda t: f"{{{W}}}{t}"
    XS = "{http://www.w3.org/XML/1998/namespace}space"

    def fill(el):
        if el is None:
            return None
        v = (el.get(q("fill")) or "").upper()
        return v if re.fullmatch(r"[0-9A-F]{6}", v) and v != "FFFFFF" else None

    def t(text):
        e = etree.Element(q("t")); e.text = text; e.set(XS, "preserve"); return e

    with zipfile.ZipFile(src) as zin:
        root = etree.fromstring(zin.read("word/document.xml"), etree.XMLParser(huge_tree=True))
        n = 0
        for r in root.iter(q("r")):
            rpr = r.find(q("rPr"))
            if rpr is None or r.find(q("t")) is None:
                continue
            parts = []
            c = rpr.find(q("color"))
            if c is not None:
                v = (c.get(q("val")) or "").upper()
                if re.fullmatch(r"[0-9A-F]{6}", v) and v != "000000":
                    parts.append("c=" + v)
            h = rpr.find(q("highlight"))
            if h is not None and h.get(q("val")) in HIGHLIGHT:
                parts.append("h=" + h.get(q("val")))
            sh = fill(rpr.find(q("shd")))
            if sh:
                parts.append("s=" + sh)
            if parts:
                r.insert(list(r).index(rpr) + 1, t("⟦" + ";".join(parts) + "⟧"))
                r.append(t("⟦/⟧"))
                n += 1
        for p in root.iter(q("p")):
            ppr = p.find(q("pPr"))
            bg = fill(ppr.find(q("shd"))) if ppr is not None else None
            if bg and next(p.iterancestors(q("tc")), None) is None:
                r = etree.Element(q("r")); r.append(t(f"⟦pbg={bg}⟧"))
                p.insert(0 if ppr is None else list(p).index(ppr) + 1, r)
                n += 1
        for tc in root.iter(q("tc")):
            tcpr = tc.find(q("tcPr"))
            bg = fill(tcpr.find(q("shd"))) if tcpr is not None else None
            p = tc.find(q("p"))
            if bg and p is not None:
                ppr = p.find(q("pPr"))
                r = etree.Element(q("r")); r.append(t(f"⟦bg={bg}⟧"))
                p.insert(0 if ppr is None else list(p).index(ppr) + 1, r)
                n += 1
        with zipfile.ZipFile(dst, "w", zipfile.ZIP_DEFLATED) as zout:
            for item in zin.infolist():
                data = etree.tostring(root, xml_declaration=True, encoding="UTF-8", standalone=True) \
                    if item.filename == "word/document.xml" else zin.read(item.filename)
                zout.writestr(item, data)
    print(f"  {n} mises en forme conservées")


def apply_formatting(h):
    """Remplace les marqueurs posés par mark_formatting par du HTML stylé."""
    def cell(m):
        return f'{m.group(1)}{m.group(2)} style="background:#{m.group(4)}">{m.group(3)}'
    h = re.sub(r"(<t[dh])([^>]*)>((?:\s*<(?:p|strong|em|u|span|ul|ol|li|div)[^>]*>)*\s*)⟦bg=([0-9A-F]{6})⟧", cell, h)

    h = re.sub(r"<(p|li|h[1-6])([^>]*)>((?:\s*<(?:strong|em|u|span)[^>]*>)*\s*)⟦pbg=([0-9A-F]{6})⟧",
               lambda m: f'<{m.group(1)}{m.group(2)} class="shaded" style="background:#{m.group(4)}">{m.group(3)}', h)

    def run_(m):
        css = []
        for kv in m.group(1).split(";"):
            k, v = kv.split("=")
            if k == "c": css.append(f"color:#{v}")
            elif k == "h": css.append(f"background:{HIGHLIGHT[v]}")
            elif k == "s": css.append(f"background:#{v}")
        return f'<span style="{";".join(css)}">'
    h = re.sub(r"⟦((?:[chs]=[0-9A-Za-z]+;?)+)⟧", run_, h)
    h = h.replace("⟦/⟧", "</span>")
    return MARK.sub("", h)  # marqueurs orphelins éventuels


def clean_title(s):
    s = MARK.sub("", s)
    s = re.sub(r"\s+", " ", s).strip()
    s = re.sub(r"^[.\-–\s]+", "", s)
    s = re.sub(r"[\s:.]+$", "", s)
    return s


def inline_text(xs):
    out = []
    for i in xs:
        t, c = i["t"], i.get("c")
        if t == "Str":
            out.append(c)
        elif t in ("Space", "SoftBreak", "LineBreak"):
            out.append(" ")
        elif t in ("Superscript", "Subscript", "Note"):
            pass  # appels de note / références bibliographiques
        elif t in ("Emph", "Strong", "Underline", "Strikeout", "SmallCaps"):
            out.append(inline_text(c))
        elif t in ("Span", "Link"):
            out.append(inline_text(c[1]))
        elif t == "Quoted":
            out.append(inline_text(c[1]))
        elif t == "Code":
            out.append(c[1])
    return "".join(out)


def nested_h2(block):
    """Titre 2 placé à l'intérieur d'un tableau : le renvoie et le vide dans le tableau."""
    found = []

    def walk(x):
        if isinstance(x, dict):
            if x.get("t") == "Header" and x["c"][0] == 2 and not found:
                found.append(clean_title(inline_text(x["c"][2])))
                x["t"], x["c"] = "Plain", []
                return
            for v in x.values():
                walk(v)
        elif isinstance(x, list):
            for v in x:
                walk(v)

    walk(block)
    return found[0] if found else None


def run(cmd, **kw):
    return subprocess.run(cmd, check=True, capture_output=True, **kw)


def convert_images(media_dir, out_img, prefix=""):
    """Convertit toutes les images extraites en WebP compressées. Renvoie {chemin_source: nom_web}."""
    out_img.mkdir(parents=True, exist_ok=True)
    mapping = {}
    vectors = [p for p in media_dir.rglob("*") if p.suffix.lower() in (".emf", ".wmf", ".svg")]
    raster_from_vec = {}
    if vectors:
        tmp = Path(tempfile.mkdtemp())
        soffice = shutil.which("soffice") or shutil.which("libreoffice")
        for v in vectors:
            if not soffice:
                print(f"  ! LibreOffice absent, image ignorée : {v.name}")
                continue
            try:
                run([soffice, "--headless", "--convert-to", "png", "--outdir", str(tmp), str(v)], timeout=300)
                png = tmp / (v.stem + ".png")
                if png.exists():
                    raster_from_vec[v] = png
            except Exception as e:  # noqa
                print(f"  ! conversion impossible {v.name}: {e}")
    for p in sorted(media_dir.rglob("*")):
        if not p.is_file():
            continue
        src = raster_from_vec.get(p, p)
        try:
            im = Image.open(src)
            im.load()
        except Exception:
            print(f"  ! image illisible : {p.name}")
            continue
        if im.mode in ("P", "LA", "RGBA") or "transparency" in im.info:
            im = im.convert("RGBA")
            bg = Image.new("RGBA", im.size, (255, 255, 255, 255))
            bg.alpha_composite(im)
            im = bg.convert("RGB")
        else:
            im = im.convert("RGB")
        bbox = Image.eval(im, lambda x: 255 - x).getbbox()  # rogne les marges blanches
        if bbox:
            im = im.crop(bbox)
        if im.width > MAX_IMG_W:
            im = im.resize((MAX_IMG_W, round(im.height * MAX_IMG_W / im.width)), Image.LANCZOS)
        name = prefix + p.stem + ".webp"
        im.save(out_img / name, "WEBP", quality=78, method=5)
        mapping[str(p)] = name
    return mapping


def word_pages(docx, out, chapters, prefix=""):
    """Rendu exact du Word : PDF via LibreOffice, puis une image par page, rattachée aux chapitres
    grâce aux signets (titres) du PDF."""
    import pypdf
    soffice = shutil.which("soffice") or shutil.which("libreoffice")
    if not soffice:
        print("  ! LibreOffice absent : pas de mode Page Word"); return
    tmp = Path(tempfile.mkdtemp())
    src = tmp / "fiches.docx"; shutil.copy(docx, src)
    run([soffice, "--headless", "--convert-to", "pdf", "--outdir", str(tmp), str(src)], timeout=900)
    pdf = tmp / "fiches.pdf"
    reader = pypdf.PdfReader(str(pdf))
    marks = []

    def walk(o):
        for x in o:
            if isinstance(x, list):
                walk(x)
            else:
                try:
                    marks.append((norm(re.sub(r"^\s*([0-9]+\)|[a-z]\.|[IVX]+\.)\s*", "", x.title)),
                                  reader.get_destination_page_number(x)))
                except Exception:
                    pass
    walk(reader.outline)
    marks.sort(key=lambda m: m[1])  # les titres placés dans des tableaux sortent en tête du sommaire PDF
    texts = run(["pdftotext", "-layout", str(pdf), "-"]).stdout.decode(errors="ignore").split("\f")
    starts, j = [], 0
    for ch in chapters:
        key = norm(ch["title"])
        found = None
        for k in range(j, len(marks)):
            m = re.sub(r"( [0-9]+)+$", "", marks[k][0])  # appels de référence en fin de titre
            if m == key or m.startswith(key) or key.startswith(m) and len(m) > 3:
                found = k; break
        if found is None:
            starts.append(None); continue
        j = found + 1
        starts.append(marks[found][1])
    pages_dir = out / "pages"; pages_dir.mkdir(exist_ok=True)
    needed = set()
    for i, ch in enumerate(chapters):
        a = starts[i]
        if a is None:
            ch["pages"] = []; continue
        nxt = next((x for x in starts[i + 1:] if x is not None), len(reader.pages))
        b = nxt
        if nxt < len(reader.pages):
            head = "\n".join(l for l in texts[nxt].splitlines() if l.strip())[:300]
            nxt_title = norm(chapters[i + 1]["title"]) if i + 1 < len(chapters) else ""
            if nxt > a and nxt_title and nxt_title[:25] in norm(head):
                b = nxt - 1  # le chapitre suivant commence en haut de page
        b = max(a, min(b, len(reader.pages) - 1))
        ch["pages"] = [f"{prefix}p{n + 1:03d}.webp" for n in range(a, b + 1)]
        needed.update(range(a, b + 1))
    for n in sorted(needed):
        base = tmp / f"pg{n + 1}"
        run(["pdftoppm", "-f", str(n + 1), "-l", str(n + 1), "-r", "120", "-singlefile", "-png", str(pdf), str(base)])
        im = Image.open(str(base) + ".png").convert("RGB")
        im = im.crop((0, 0, im.width, int(im.height * 0.95)))  # retire le pied de page
        bbox = Image.eval(im, lambda x: 255 - x).getbbox()
        if bbox:
            im = im.crop((max(0, bbox[0] - 12), max(0, bbox[1] - 12), min(im.width, bbox[2] + 12), min(im.height, bbox[3] + 12)))
        im.save(pages_dir / f"{prefix}p{n + 1:03d}.webp", "WEBP", quality=72, method=5)
    miss = [c["title"] for c in chapters if not c["pages"]]
    print(f"  {len(needed)} pages Word" + (f" ; sans page : {miss}" if miss else ""))


def parse_pages(spec, n):
    """"41-42" ou "12,14-15" (pages 1-indexées) -> indices 0-indexés ; vide = tout le PDF."""
    if not spec:
        return list(range(n))
    out = []
    for part in str(spec).split(","):
        a, _, b = part.strip().partition("-")
        out += range(int(a) - 1, int(b or a))
    return [i for i in out if 0 <= i < n]


def pdf_branch(out, index, used, cfg_file=URGENCE / "urgence.json"):
    """Partie URGENCE : chaque fiche est un PDF (ou quelques pages d'un PDF) affiché en images,
    avec le PDF découpé à ouvrir/agrandir. Renvoie la branche pour nav.json."""
    import logging, pypdf
    logging.getLogger("pypdf").setLevel(logging.ERROR)  # avertissements sans conséquence sur certains PDF SFAR
    base_dir = cfg_file.parent
    if not cfg_file.exists():
        return None
    cfg = json.loads(cfg_file.read_text())
    branch = cfg.get("branch", "Urgence")
    (out / "pages").mkdir(exist_ok=True)
    (out / "pdf").mkdir(exist_ok=True)
    tmp = Path(tempfile.mkdtemp())
    readers, n_pages = {}, 0

    def chapter(dname, gname, c):
        nonlocal n_pages
        base = slug("-".join(x for x in (branch, dname, gname, c["title"]) if x))
        cid, k = base, 2
        while cid in used:
            cid, k = f"{base}-{k}", k + 1
        used.add(cid)
        src = base_dir / c["pdf"]
        if src not in readers:
            readers[src] = pypdf.PdfReader(str(src))
        reader = readers[src]
        idx = parse_pages(c.get("pages"), len(reader.pages))
        w = pypdf.PdfWriter()
        for i in idx:
            w.add_page(reader.pages[i])
        with open(out / "pdf" / f"{cid}.pdf", "wb") as fh:
            w.write(fh)
        imgs, text = [], []
        for j, i in enumerate(idx, 1):
            box = reader.pages[i].mediabox
            long_side = max(float(box.width), float(box.height)) / 72
            dpi = max(150, round(1800 / long_side))  # côté long ≈ 1800 px : lisible en zoom sur iPhone
            b = tmp / f"{cid}-{j}"
            run(["pdftoppm", "-f", str(i + 1), "-l", str(i + 1), "-r", str(dpi), "-singlefile", "-png", str(src), str(b)])
            name = f"u-{cid}-{j}.webp"
            Image.open(str(b) + ".png").convert("RGB").save(out / "pages" / name, "WEBP", quality=80, method=5)
            imgs.append(name)
            text.append(run(["pdftotext", "-f", str(i + 1), "-l", str(i + 1), str(src), "-"]).stdout.decode(errors="ignore"))
        n_pages += len(idx)
        body = '<div class="pdfpages">' + "".join(
            f'<img loading="lazy" src="pages/{x}" alt="Page {j} sur {len(imgs)}">' for j, x in enumerate(imgs, 1)) + "</div>"
        (out / "c" / f"{cid}.html").write_text(body)
        index.append({"c": cid, "s": "", "t": c["title"], "x": re.sub(r"\s+", " ", " ".join(text)).strip()})
        return {"id": cid, "title": c["title"], "sections": [], "pages": [], "pdf": f"pdf/{cid}.pdf"}

    domains = []
    for d in cfg["domains"]:
        dom = {"name": d["name"]}
        if "groups" in d:
            dom["groups"] = [{"name": g["name"], "chapters": [chapter(d["name"], g["name"], c) for c in g.get("chapters", [])]}
                             for g in d["groups"]]
            dom["groups"] = [g for g in dom["groups"] if g["chapters"]]
            if not dom["groups"]:
                continue
        else:
            dom["chapters"] = [chapter(d["name"], None, c) for c in d.get("chapters", [])]
            if not dom["chapters"]:
                continue
        domains.append(dom)
    print(f"  {branch} : {n_pages} pages PDF")
    return {"name": branch, "domains": domains} if domains else None


def blocks_to_html(blocks, api):
    doc = {"pandoc-api-version": api, "meta": {}, "blocks": blocks}
    r = run(["pandoc", "-f", "json", "-t", "html5", "--wrap=none"], input=json.dumps(doc).encode())
    return r.stdout.decode()


def strip_tags(h):
    h = re.sub(r"<(script|style)[^>]*>.*?</\1>", " ", h, flags=re.S)
    h = re.sub(r"<[^>]+>", " ", h)
    return re.sub(r"\s+", " ", html.unescape(h)).strip()


def process_docx(docx, out, prefix, used, index, nav):
    """Découpe un Word en chapitres (HTML, index de recherche, nav, pages Word)."""
    work = Path(tempfile.mkdtemp())
    media = work / "media"
    print("1/4 pandoc docx -> json")
    marked = work / "marked.docx"
    mark_formatting(docx, marked)
    run(["pandoc", str(marked), "-t", "json", "-o", str(work / "doc.json"), f"--extract-media={media}"])
    d = json.loads((work / "doc.json").read_text())
    api = d["pandoc-api-version"]

    print("2/4 images")
    imgmap = convert_images(media, out / "img", prefix) if media.exists() else {}

    print("3/4 découpage")
    chapters, cur, h1 = [], None, None
    for b in d["blocks"]:
        if b["t"] == "Header" and b["c"][0] == 1:
            t = clean_title(inline_text(b["c"][2]))
            if norm(t) not in H1_MAP and h1 and t:
                # Titre 1 inconnu après un domaine connu = fiche importée d'un niveau trop haut :
                # elle devient un chapitre du domaine courant, ses Titre 2 deviennent des sections.
                cur = {**h1, "title": t, "blocks": [], "promoted": True}
                chapters.append(cur)
                continue
        if cur and cur.get("promoted") and not (b["t"] == "Header" and b["c"][0] == 1):
            if b["t"] == "Header":
                b["c"][0] += 1
            cur["blocks"].append(b)
            continue
        if b["t"] == "Table" and h1:
            t = nested_h2(b)
            if t:
                cur = {**h1, "title": t, "blocks": []}
                chapters.append(cur)
        if b["t"] == "Header" and b["c"][0] == 1:
            t = clean_title(inline_text(b["c"][2]))
            branch, domain = H1_MAP.get(norm(t), ("Autres", t))
            h1 = {"branch": branch, "domain": domain}
            cur = None
            continue
        if b["t"] == "Header" and b["c"][0] == 2:
            t = clean_title(inline_text(b["c"][2]))
            if t and h1:
                cur = {**h1, "title": t, "blocks": []}
                chapters.append(cur)
                continue
            if not t:
                continue  # Titre 2 vide : on garde le contenu dans le chapitre courant
        if h1 is None:
            continue
        if cur is None:  # contenu avant le premier Titre 2
            cur = {**h1, "title": "Généralités", "blocks": []}
            chapters.append(cur)
        cur["blocks"].append(b)

    for ch in chapters:
        base = slug(f"{ch['branch']}-{ch['domain']}-{ch['title']}")
        cid, n = base, 2
        while cid in used:
            cid, n = f"{base}-{n}", n + 1
        used.add(cid)
        ch["id"] = cid
        sections, k = [], 0
        for b in ch["blocks"]:
            if b["t"] == "Header":
                lvl = max(2, b["c"][0] - 1)  # Titre 3 -> h2 dans la page
                t = clean_title(inline_text(b["c"][2]))
                if not t:
                    b["t"], b["c"] = "Null", None
                    continue
                k += 1
                sid = f"s{k}"
                b["c"][0] = lvl
                b["c"][1] = [sid, [], []]
                if lvl == 2:
                    sections.append({"id": sid, "title": t})
        ch["blocks"] = [b for b in ch["blocks"] if b["t"] != "Null"]
        h = blocks_to_html(ch["blocks"], api)

        def fix_img(m):
            src = html.unescape(m.group(1))
            name = imgmap.get(src) or imgmap.get(str(Path(src)))
            if not name:
                return ""
            return f'<img loading="lazy" src="img/{name}" alt="">'

        h = re.sub(r'<img[^>]*src="([^"]+)"[^>]*>', fix_img, h)
        h = re.sub(r'<embed[^>]*>', "", h)
        h = h.replace("<table", '<div class="tw"><table').replace("</table>", "</table></div>")
        h = re.sub(r' style="[^"]*"', "", h)
        h = apply_formatting(h)
        h = re.sub(r"<thead>\s*<tr[^>]*>\s*<th[^>]*>\s*</th>\s*</tr>\s*</thead>", "", h)
        h = re.sub(r"<colgroup>.*?</colgroup>", "", h, flags=re.S)
        (out / "c" / f"{cid}.html").write_text(h)

        # index de recherche : un enregistrement par section (Titre 3)
        parts = re.split(r'(<h2 id="(s\d+)"[^>]*>.*?</h2>)', h, flags=re.S)
        index.append({"c": cid, "s": "", "t": ch["title"], "x": strip_tags(parts[0])})
        for i in range(1, len(parts), 3):
            index.append({"c": cid, "s": parts[i + 1], "t": strip_tags(parts[i]),
                          "x": strip_tags(parts[i] + (parts[i + 2] if i + 2 < len(parts) else ""))})
        nav.setdefault(ch["branch"], {}).setdefault(ch["domain"], []).append(
            {"id": cid, "title": ch["title"], "sections": sections, "_ch": ch})

    print("   pages Word")
    word_pages(docx, out, chapters, prefix)
    for b in nav.values():
        for lst in b.values():
            for c in lst:
                if "_ch" in c:
                    c["pages"] = c.pop("_ch").get("pages", [])
    return chapters, len(imgmap)


def main(docxs, out):
    """docxs : le Word principal d'abord, puis les Word complémentaires (ex : Protocoles locaux Bicêtre)."""
    docxs, out = [Path(x) for x in docxs], Path(out)
    if out.exists():
        shutil.rmtree(out)
    shutil.copytree(APP, out)
    used, index, nav, all_chapters, n_img = set(), [], {}, [], 0
    (out / "c").mkdir()
    for k, docx in enumerate(docxs):
        print(f"== {docx.name}")
        prefix = f"w{k + 1}-" if k else ""  # noms d'images/pages uniques entre les Word
        chapters, n = process_docx(docx, out, prefix, used, index, nav)
        all_chapters += chapters; n_img += n
    chapters = all_chapters


    def order(lst, ref):
        return sorted(lst, key=lambda x: ref.index(x) if x in ref else len(ref))

    tree = [{"name": b, "domains": [{"name": dm, "chapters": nav[b][dm]} for dm in order(nav[b], DOMAIN_ORDER)]}
            for b in order(nav, BRANCH_ORDER)]
    print("   partie PDF (urgence/)")
    extra = pdf_branch(out, index, used)
    if extra:
        tree.append(extra)
    # Fiches protégées par mot de passe (contenu chiffré par build/prive.py) : prive/prive.json
    pcfg = ROOT / "prive" / "prive.json"
    if pcfg.exists():
        for c in json.loads(pcfg.read_text())["chapters"]:
            br = next((b for b in tree if b["name"] == c["branch"]), None)
            dom = br and next((d for d in br["domains"] if d["name"] == c["domain"]), None)
            if not dom or "chapters" not in dom:
                print(f"  ! partie introuvable pour {c['title']}"); continue
            cid = slug(f"{c['branch']}-{c['domain']}-{c['title']}")
            used.add(cid)
            shutil.copy(ROOT / "prive" / c["file"], out / "c" / f"{cid}.enc")
            dom["chapters"].append({"id": cid, "title": c["title"], "sections": [], "pages": [], "enc": True})
    for cfg_file in PDF_PARTS:  # PDF à ranger dans une partie existante (ex : Pédiatrie › Protocoles locaux Bicêtre)
        part = pdf_branch(out, index, used, cfg_file)
        if not part:
            continue
        br = next((b for b in tree if b["name"] == part["name"]), None)
        if not br:
            tree.append(part); continue
        for dom in part["domains"]:
            have = next((d for d in br["domains"] if d["name"] == dom["name"]), None)
            if have and "chapters" in dom and "chapters" in have:
                have["chapters"] += dom["chapters"]
            else:
                br["domains"].append(dom)
    tree.sort(key=lambda b: BRANCH_ORDER.index(b["name"]) if b["name"] in BRANCH_ORDER else len(BRANCH_ORDER))
    (out / "data").mkdir(exist_ok=True)
    (out / "data" / "nav.json").write_text(json.dumps(tree, ensure_ascii=False))
    (out / "data" / "search.json").write_text(json.dumps(index, ensure_ascii=False))

    print("4/4 service worker")
    files = sorted(str(p.relative_to(out)) for p in out.rglob("*") if p.is_file() and p.name != "sw.js")
    hsh = hashlib.sha1()
    for f in files:
        hsh.update(f.encode()); hsh.update((out / f).read_bytes())
    version = hsh.hexdigest()[:10]
    sw = (out / "sw.js").read_text()
    # Les PDF de la partie Urgence ne sont pas pré-chargés (leurs pages le sont déjà en images, lisibles hors ligne) :
    # ils sont téléchargés à l'ouverture puis gardés en cache.
    precache = [f for f in files if not f.startswith("pdf/")]
    sw = sw.replace("__VERSION__", version).replace("__FILES__", json.dumps(["./"] + precache))
    (out / "sw.js").write_text(sw)
    (out / "data" / "version.json").write_text(json.dumps({"version": version, "source": [d.name for d in docxs]}))
    (out / ".nojekyll").write_text("")
    size = sum((out / f).stat().st_size for f in files) / 1e6
    print(f"OK : {len(chapters)} chapitres, {n_img} images, {size:.1f} Mo, version {version}")


if __name__ == "__main__":
    if len(sys.argv) < 3:
        sys.exit(__doc__)
    main(sys.argv[1:-1], sys.argv[-1])
