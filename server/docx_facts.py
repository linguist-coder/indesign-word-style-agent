"""Read plain facts from a .docx. Facts only: no decision about what a paragraph is."""
import xml.etree.ElementTree as ET
import zipfile

W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"


def _val(node, tag):
    if node is None:
        return None
    child = node.find(W + tag)
    return None if child is None else child.get(W + "val")


def _toggle(rpr, tag):
    """True, False, or None when the property is not set here."""
    if rpr is None:
        return None
    child = rpr.find(W + tag)
    if child is None:
        return None
    return child.get(W + "val") not in ("0", "false", "off")


def _rpr_values(rpr):
    if rpr is None:
        return {}
    out = {}
    for name in ("b", "i"):
        value = _toggle(rpr, name)
        if value is not None:
            out[name] = value
    size = _val(rpr, "sz")
    if size:
        out["size"] = int(size) / 2
    fonts = rpr.find(W + "rFonts")
    if fonts is not None and fonts.get(W + "ascii"):
        out["font"] = fonts.get(W + "ascii")
    return out


class Styles:
    def __init__(self, root):
        self.by_id = {}
        self.defaults = {}
        self.default_paragraph = None
        if root is None:
            return
        rpr = root.find(f"{W}docDefaults/{W}rPrDefault/{W}rPr")
        self.defaults = _rpr_values(rpr)
        for s in root.findall(W + "style"):
            sid = s.get(W + "styleId")
            self.by_id[sid] = s
            if s.get(W + "type") == "paragraph" and s.get(W + "default") == "1":
                self.default_paragraph = sid

    def chain(self, sid):
        seen = []
        while sid and sid in self.by_id and sid not in seen:
            seen.append(sid)
            sid = _val(self.by_id[sid], "basedOn")
        return seen

    def name(self, sid):
        s = self.by_id.get(sid)
        return _val(s, "name") if s is not None else None

    def resolved_rpr(self, sid):
        out = dict(self.defaults)
        for item in reversed(self.chain(sid)):
            out.update(_rpr_values(self.by_id[item].find(W + "rPr")))
        return out

    def outline_level(self, sid):
        for item in self.chain(sid):
            ppr = self.by_id[item].find(W + "pPr")
            level = _val(ppr, "outlineLvl")
            if level is not None:
                return int(level)
        return None

    def num_pr(self, sid):
        for item in self.chain(sid):
            ppr = self.by_id[item].find(W + "pPr")
            if ppr is not None and ppr.find(W + "numPr") is not None:
                return ppr.find(W + "numPr")
        return None


class Numbering:
    def __init__(self, root):
        self.abstract = {}
        self.nums = {}
        if root is None:
            return
        for a in root.findall(W + "abstractNum"):
            self.abstract[a.get(W + "abstractNumId")] = a
        for n in root.findall(W + "num"):
            self.nums[n.get(W + "numId")] = _val(n, "abstractNumId")

    def level(self, num_id, ilvl):
        abstract = self.abstract.get(self.nums.get(num_id))
        if abstract is None:
            return {}
        for lvl in abstract.findall(W + "lvl"):
            if lvl.get(W + "ilvl") == str(ilvl):
                return {"format": _val(lvl, "numFmt"), "text": _val(lvl, "lvlText"), "start": _val(lvl, "start")}
        return {}


def _xml(z, name):
    return ET.fromstring(z.read(name)) if name in z.namelist() else None


def _run_text(run):
    out = ""
    for node in run:
        if node.tag == W + "t":
            out += node.text or ""
        elif node.tag == W + "tab":
            out += "\t"
        elif node.tag in (W + "br", W + "cr"):
            out += "\n"
        elif node.tag == W + "noBreakHyphen":
            out += "\u2011"
        elif node.tag == W + "softHyphen":
            out += "\u00ad"
    return out


def read_docx(path):
    with zipfile.ZipFile(path) as z:
        document = _xml(z, "word/document.xml")
        styles = Styles(_xml(z, "word/styles.xml"))
        numbering = Numbering(_xml(z, "word/numbering.xml"))
    paragraphs = []
    for n, p in enumerate(document.iter(W + "p"), 1):
        ppr = p.find(W + "pPr")
        sid = _val(ppr, "pStyle") or styles.default_paragraph
        base = styles.resolved_rpr(sid)
        para_mark = _rpr_values(ppr.find(W + "rPr")) if ppr is not None else {}
        runs = []
        for r in p.iter(W + "r"):
            text = _run_text(r)
            if not text:
                continue
            rpr = r.find(W + "rPr")
            direct = _rpr_values(rpr)
            rstyle = _val(rpr, "rStyle")
            effective = dict(base)
            if rstyle:
                effective.update(styles.resolved_rpr(rstyle))
            effective.update(direct)
            runs.append({"text": text, "char_style": styles.name(rstyle) if rstyle else None,
                         "direct": direct, "bold": bool(effective.get("b")), "italic": bool(effective.get("i")),
                         "size": effective.get("size"), "font": effective.get("font")})
        num = ppr.find(W + "numPr") if ppr is not None and ppr.find(W + "numPr") is not None else None
        source = "paragraph" if num is not None else None
        if num is None:
            num = styles.num_pr(sid)
            source = "style" if num is not None else None
        word_list = None
        if num is not None:
            num_id = _val(num, "numId")
            ilvl = _val(num, "ilvl") or "0"
            word_list = {"source": source, "num_id": num_id, "level": int(ilvl), **numbering.level(num_id, ilvl)}
        paragraphs.append({
            "n": n,
            "text": "".join(r["text"] for r in runs),
            "word_style": styles.name(sid),
            "word_style_chain": [styles.name(x) for x in styles.chain(sid)],
            "outline_level": _val(ppr, "outlineLvl") if ppr is not None and _val(ppr, "outlineLvl") else styles.outline_level(sid),
            "alignment": _val(ppr, "jc"),
            "word_list": word_list,
            "paragraph_mark": para_mark,
            "runs": runs,
        })
    return paragraphs


def unsupported(path):
    """Content this version does not handle. Paragraphs are matched by number, so it has to stop."""
    with zipfile.ZipFile(path) as z:
        document = _xml(z, "word/document.xml")
    names = {"tbl": "tables", "footnoteReference": "footnotes", "endnoteReference": "endnotes",
             "txbxContent": "text boxes", "drawing": "images", "pict": "images", "object": "embedded objects",
             "sym": "symbol characters"}
    names.update(dict.fromkeys(("ins", "del", "moveFrom", "moveTo", "pPrChange", "rPrChange", "sectPrChange",
                                "numberingChange"), "tracked changes"))
    return sorted({label for tag, label in names.items() if document.find(f".//{W}{tag}") is not None})


def signature(p):
    """A key for paragraphs that look the same in Word."""
    runs = p["runs"] or [{}]
    longest = max(runs, key=lambda r: len(r.get("text", "")))
    all_bold = all(r.get("bold") for r in runs) if p["runs"] else False
    listed = (p["word_list"] or {}).get("format")
    return f'{p["word_style"]}|{longest.get("size")}|{longest.get("font")}|{"B" if all_bold else ""}|{listed}'
