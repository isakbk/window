"""Phone-sized terminal preview. show(tree) draws forms, tables, images, video ... in your terminal."""
import html as _html
import os
import re
import shutil
import sys
import types
import unicodedata

from ._safe import css_pairs
from .core import Ctx, Node, Raw, render

_ANSI = re.compile(r"\x1b\[[0-9;]*m")
_CTRL = re.compile(r"[\x00-\x08\x0b-\x1f\x7f-\x9f\u202a-\u202e\u2066-\u2069]")  # blocks terminal escape tricks
_CODES = (("b", "1"), ("dim", "2"), ("i", "3"), ("u", "4"), ("rev", "7"), ("strike", "9"))
_NAMED = {"black": "#000000", "white": "#ffffff", "red": "#ff0000", "green": "#008000", "lime": "#00ff00",
          "blue": "#0000ff", "yellow": "#ffff00", "orange": "#ffa500", "purple": "#800080", "pink": "#ffc0cb",
          "cyan": "#00ffff", "magenta": "#ff00ff", "gray": "#808080", "grey": "#808080", "brown": "#a52a2a",
          "teal": "#008080", "navy": "#000080", "gold": "#ffd700", "silver": "#c0c0c0", "maroon": "#800000",
          "olive": "#808000", "coral": "#ff7f50", "tomato": "#ff6347", "crimson": "#dc143c",
          "indigo": "#4b0082", "violet": "#ee82ee"}
# colours by tag (256-colour numbers)
_TAG_STYLE = {
    "h1": {"b": 1, "fg": 45}, "h2": {"b": 1, "fg": 39}, "h3": {"b": 1, "fg": 75}, "h4": {"b": 1}, "h5": {"b": 1},
    "h6": {"b": 1, "dim": 1}, "a": {"u": 1, "fg": 75}, "strong": {"b": 1}, "b": {"b": 1}, "em": {"i": 1},
    "i": {"i": 1}, "u": {"u": 1}, "code": {"fg": 179}, "samp": {"fg": 179}, "kbd": {"rev": 1},
    "mark": {"bg": 226, "fg": 16}, "small": {"dim": 1}, "del": {"strike": 1}, "s": {"strike": 1},
    "ins": {"u": 1}, "cite": {"i": 1}, "dfn": {"i": 1}, "button": {"bg": 33, "fg": 15, "b": 1},
    "label": {"b": 1}, "legend": {"b": 1, "fg": 214}, "th": {"b": 1}, "dt": {"b": 1}, "summary": {"b": 1},
    "caption": {"dim": 1, "i": 1}, "figcaption": {"dim": 1, "i": 1, "align": "center"},
    "header": {"bg": 24, "fg": 15}, "footer": {"bg": 237, "fg": 252, "align": "center"},
    "blockquote": {"i": 1, "fg": 245}, "pre": {"fg": 252},
}
_HIDDEN = frozenset("head title meta link script style base template noscript source track slot datalist".split())
_INLINE = frozenset("a abbr b bdi bdo br button cite code data dfn del em i ins kbd mark q s samp small span "
                    "strong sub sup time u var wbr".split())
_INLINE_INPUT = ("checkbox", "radio", "submit", "reset", "button", "image", "hidden")
_AFTER = frozenset("p ul ol table img video audio pre blockquote figure form dl details fieldset iframe canvas "
                   "svg embed object select textarea input progress meter h1 h2 h3 h4 h5 h6".split())
_BEFORE = frozenset("h1 h2 h3 h4 h5 h6".split())
_SP = ("a", "button")


# ---------------------------------------------------------------- small helpers
def _text(x):
    if isinstance(x, Raw):
        x = _html.unescape(re.sub(r"<[^>]*>", "", x))
    return _CTRL.sub("", str(x))


def _t(x):
    return _text(x).replace("\n", " ")


def _cw(ch):
    if unicodedata.category(ch) in ("Mn", "Me", "Cf"):
        return 0
    return 2 if unicodedata.east_asian_width(ch) in ("W", "F") else 1


def _vlen(s):
    return sum(_cw(c) for c in _ANSI.sub("", s))


def _chop(s, width):
    w = 0
    for i, ch in enumerate(s):
        c = _cw(ch)
        if w + c > width and i:
            return s[:i], s[i:]
        w += c
    return s, ""


def _clip(s, width):
    if _vlen(s) <= width:
        return s
    out, w = [], 0
    for tok in re.split(r"(\x1b\[[0-9;]*m)", s):
        if tok.startswith("\x1b["):
            out.append(tok)
            continue
        keep = ""
        for ch in tok:
            c = _cw(ch)
            if w + c > width:
                break
            keep += ch
            w += c
        out.append(keep)
    return "".join(out) + ("\x1b[0m" if "\x1b[" in s else "")


def _blank(line):
    return not _ANSI.sub("", line).strip()


def _squash(lines, strip=False):
    out = []
    for ln in lines:
        if _blank(ln) and out and _blank(out[-1]):
            continue
        out.append(ln)
    if strip:
        while out and _blank(out[0]):
            out.pop(0)
        while out and _blank(out[-1]):
            out.pop()
    return out


def _flat(x):
    if x is None or isinstance(x, bool):
        return
    if isinstance(x, (list, tuple, types.GeneratorType)):
        for i in x:
            yield from _flat(i)
    else:
        yield x


def _walk(x):
    for k in _flat(x):
        if isinstance(k, Node):
            yield k
            yield from _walk(k.kids)


def _plain(n):
    if not isinstance(n, Node):
        return _t(n)
    if n.tag in _HIDDEN:
        return ""
    if n.tag == "br":
        return " "
    return "".join(_plain(k) + ("" if isinstance(k, Node) and k.tag not in _INLINE else "") +
                   (" " if isinstance(k, Node) and k.tag not in _INLINE else "") for k in _flat(n.kids))


def _raw(x):
    if isinstance(x, Node):
        return "" if x.tag in _HIDDEN else "".join(_raw(k) for k in _flat(x.kids))
    return _text(x)


def _is_inline(n):
    return n.tag in _INLINE or (n.tag == "input" and str(n.attrs.get("type", "text")).lower() in _INLINE_INPUT)


def _classes(n):
    for k in ("cls", "class", "class_"):
        v = n.attrs.get(k)
        if v:
            return v.split() if isinstance(v, str) else [str(c) for c in v if c]
    return []


def _src(n):
    a = n.attrs
    got = a.get("src") or a.get("data")
    if not got:
        got = next((k.attrs.get("src") for k in _walk(n.kids) if k.tag == "source" and k.attrs.get("src")), "")
    return _t(got)


def _color(v):
    v = _NAMED.get(str(v).strip().lower(), str(v).strip().lower())
    m = re.fullmatch(r"#([0-9a-f]{3}|[0-9a-f]{6})", v)
    if m:
        hx = m.group(1)
        hx = "".join(c * 2 for c in hx) if len(hx) == 3 else hx
        r, g, b = (int(hx[i:i + 2], 16) for i in (0, 2, 4))
    else:
        m = re.fullmatch(r"rgb\(\s*(\d+)\s*,\s*(\d+)\s*,\s*(\d+)\s*\)", v)
        if not m:
            return None
        r, g, b = (min(255, int(x)) for x in m.groups())
    return 16 + 36 * round(r / 51) + 6 * round(g / 51) + round(b / 51)


def _decls(text):
    out = {}
    for d in str(text).split(";"):
        if ":" in d:
            k, v = d.split(":", 1)
            out[k.strip().lower()] = v.strip()
    return out


def _apply(own, props):
    for k, v in props.items():
        v = str(v).strip().lower()
        if k == "color":
            c = _color(v)
            if c is not None:
                own["fg"] = c
        elif k in ("background", "background-color"):
            for tok in v.split():
                c = _color(tok)
                if c is not None:
                    own["bg"] = c
                    break
        elif k == "font-weight":
            own["b"] = 1 if v in ("bold", "bolder") or (v.isdigit() and int(v) >= 600) else 0
        elif k == "font-style":
            own["i"] = 1 if v in ("italic", "oblique") else 0
        elif k == "text-decoration":
            own["u"] = 1 if "underline" in v else 0
            own["strike"] = 1 if "line-through" in v else 0
        elif k == "text-align" and v in ("left", "center", "right"):
            own["align"] = v
        elif k == "display" and v == "none":
            own["hidden"] = 1
        elif k == "text-transform":
            own["upper"] = 1 if v == "uppercase" else 0


def _parse_css(text):
    blocks, depth, head, body = [], 0, "", ""
    for ch in text:
        if ch == "{":
            depth += 1
            if depth == 1:
                continue
        elif ch == "}":
            depth -= 1
            if depth == 0:
                if not head.strip().startswith("@"):
                    blocks.append((head.strip(), body))
                head, body = "", ""
                continue
        if depth == 0:
            head += ch
        else:
            body += ch
    rules = []
    for sels, body in blocks:
        props = _decls(body)
        for sel in sels.split(","):
            m = re.fullmatch(r"([a-z][a-z0-9]*|\*)?((?:[.#][\w-]+)*)", sel.strip())
            if not m:
                continue  # only simple selectors: tag, .class, #id
            parts = re.findall(r"([.#])([\w-]+)", m.group(2))
            cls = [v for k, v in parts if k == "."]
            ids = [v for k, v in parts if k == "#"]
            spec = 100 * len(ids) + 10 * len(cls) + (1 if m.group(1) not in (None, "*") else 0)
            rules.append((spec, len(rules), m.group(1), cls, ids, props))
    return sorted(rules, key=lambda r: (r[0], r[1]))


# ---------------------------------------------------------------- renderer
class _R:
    def __init__(self, color, rules):
        self.color, self.rules = color, rules

    def p(self, text, st):
        if not self.color or not st or not text:
            return text
        codes = [c for k, c in _CODES if st.get(k)]
        if st.get("fg") is not None:
            codes.append(f"38;5;{st['fg']}")
        if st.get("bg") is not None:
            codes.append(f"48;5;{st['bg']}")
        return f"\x1b[{';'.join(codes)}m{text}\x1b[0m" if codes else text

    def align(self, s, width, how, base=None):
        pad = width - _vlen(s)
        if pad <= 0 or how not in ("center", "right"):
            return s
        left = pad // 2 if how == "center" else pad
        return self.p(" " * left, base) + s + self.p(" " * (pad - left), base)

    def own_style(self, n, st):
        own = dict(_TAG_STYLE.get(n.tag, {}))
        if st.get("bg") is not None:
            own.pop("fg", None)
        for _, _, tg, cls, ids, props in self.rules:
            if tg in (None, "*", n.tag) and set(cls) <= set(_classes(n)) and all(i == n.attrs.get("id") for i in ids):
                _apply(own, props)
        inline = n.attrs.get("style")
        if isinstance(inline, dict):
            _apply(own, dict(css_pairs(inline)))
        elif isinstance(inline, str):
            _apply(own, _decls(inline))
        return own

    # ---- text flow: runs are (text, style) or (text, style, True) for an unbreakable atom
    def flow(self, runs, width, st, align="left"):
        width = max(1, width)
        lines, cur, w, gap = [], [], 0, False
        base = {"bg": st["bg"]} if st.get("bg") is not None else {}

        def newline():
            nonlocal cur, w, gap
            lines.append(cur)
            cur, w, gap = [], 0, False

        def put(word, wst):
            nonlocal cur, w, gap
            n = _vlen(word)
            if cur and w + (1 if gap else 0) + n > width:
                newline()
            if n > width:
                while word:
                    head, word = _chop(word, width)
                    cur.append((head, wst))
                    w = _vlen(head)
                    if word:
                        newline()
                gap = False
                return
            if gap and cur:
                cur.append((" ", base))
                w += 1
            cur.append((word, wst))
            w += n
            gap = False

        for run in runs:
            text, rst = run[0], run[1]
            if len(run) > 2:
                if text:
                    put(text, rst)
                continue
            if rst.get("upper"):
                text = text.upper()
            for k, part in enumerate(text.split("\n")):
                if k:
                    newline()
                for tok in re.split(r"(\s+)", part):
                    if not tok:
                        continue
                    if tok.isspace():
                        gap = True
                    else:
                        put(tok, rst)
        if cur:
            lines.append(cur)
        return [self.align("".join(self.p(t, ts) for t, ts in ln), width, align, base) for ln in lines]

    def inline_kids(self, n, s):
        runs, last = [], None
        for k in _flat(n.kids):
            if isinstance(k, Node):
                if last in _SP and k.tag in _SP:
                    runs.append((" ", s))
                runs.extend(self.inline(k, s))
                last = k.tag
            else:
                runs.append((_t(k), s))
                last = None
        return runs

    def inline(self, n, st):
        t = n.tag
        if t in _HIDDEN:
            return []
        own = self.own_style(n, st)
        if own.get("hidden") or n.attrs.get("hidden") not in (None, False):
            return []
        s = {**st, **own}
        if t == "br":
            return [("\n", s)]
        if t == "wbr":
            return []
        if t == "button":
            return [(" " + _plain(n).strip() + " ", s, True)]
        if t == "input":
            return self._inline_input(n, s)
        if t == "img":
            return [("[img: " + (_t(n.attrs.get("alt", "")) or "image") + "]", {**s, "dim": 1})]
        if t == "q":
            return [("\u201c", s)] + self.inline_kids(n, s) + [("\u201d", s)]
        if t in _INLINE:
            return self.inline_kids(n, s)
        return [(_plain(n), s)]

    def _inline_input(self, n, s):
        a = n.attrs
        ty = str(a.get("type", "text")).lower()
        on = a.get("checked") not in (None, False)
        if ty == "hidden":
            return []
        if ty == "checkbox":
            return [("[x]" if on else "[ ]", s), (" ", s)]
        if ty == "radio":
            return [("(\u2022)" if on else "( )", s), (" ", s)]
        label = _t(a.get("value", "")) or {"reset": "Reset", "submit": "Submit", "image": _t(a.get("alt", "Image"))}.get(ty, "Button")
        return [(" " + label + " ", {**s, **_TAG_STYLE["button"]}, True)]

    # ---- block layout
    def blocks(self, kids, width, st):
        out, runs, last = [], [], None

        def flush():
            nonlocal runs, last
            if runs:
                out.extend(self.flow(runs, width, st, st.get("align", "left")))
            runs, last = [], None

        for k in _flat(kids):
            if isinstance(k, Node) and not _is_inline(k):
                flush()
                out.extend(self.block(k, width, st))
            elif isinstance(k, Node):
                if last in _SP and k.tag in _SP:
                    runs.append((" ", st))
                runs.extend(self.inline(k, st))
                last = k.tag
            else:
                runs.append((_t(k), st))
                last = None
        flush()
        return _squash(out)

    def block(self, n, width, st):
        t = n.tag
        if t in _HIDDEN:
            return []
        own = self.own_style(n, st)
        if own.get("hidden") or n.attrs.get("hidden") not in (None, False):
            return []
        s = {**st, **own}
        pad = 1 if own.get("bg") is not None else 0
        w = width - 2 * pad
        fn = getattr(self, "b_" + t.replace("-", "_"), None)
        lines = fn(n, w, s) if fn else self.blocks(n.kids, w, s)
        if pad:
            lines = self.fill(_squash(lines, True), width, own["bg"])
        if t in _BEFORE:
            lines = [""] + lines
        if t in _AFTER:
            lines = lines + [""]
        return lines

    def fill(self, lines, width, bg):
        bgs = {"bg": bg}
        out = []
        for ln in lines or [""]:
            body = self.p(" ", bgs) + ln
            out.append(body + self.p(" " * max(0, width - _vlen(body)), bgs))
        return out

    def boxed(self, lines, width, title=""):
        inner = width - 4
        edge = lambda x: self.p(x, {"fg": 244})
        t = _chop(f" {title} ", inner)[0] if title else ""
        out = [edge("\u250c\u2500" + t + "\u2500" * max(0, width - 3 - _vlen(t)) + "\u2510")]
        for ln in lines or [""]:
            ln = _clip(ln, inner)
            out.append(edge("\u2502") + " " + ln + " " * (inner - _vlen(ln)) + " " + edge("\u2502"))
        out.append(edge("\u2514" + "\u2500" * (width - 2) + "\u2518"))
        return out

    def field(self, txt, width, s, dim=False, rows=1, right=""):
        inner = width - 4
        room = inner - (_vlen(right) + 1 if right else 0)
        got = self.flow([(txt, {"dim": 1} if dim else {})], room, {}) if txt else []
        got = (got + [""] * rows)[:rows]
        if right:
            got[0] = got[0] + " " * (inner - _vlen(got[0]) - _vlen(right)) + self.p(right, {"fg": 244})
        return self.boxed(got, width)

    def _screen(self, label, width, fill, lines, icon):
        inner = width - 2
        edge = lambda x: self.p(x, {"fg": 244})
        dim = {"fg": 240}
        txt = _chop(f" {icon} {label} ", inner)[0]
        left = (inner - _vlen(txt)) // 2
        out = [edge("\u250c" + "\u2500" * inner + "\u2510")]
        for i in range(lines):
            if i == lines // 2:
                row = self.p(fill * left, dim) + self.p(txt, {"b": 1}) + self.p(fill * (inner - left - _vlen(txt)), dim)
            else:
                row = self.p(fill * inner, dim)
            out.append(edge("\u2502") + row + edge("\u2502"))
        out.append(edge("\u2514" + "\u2500" * inner + "\u2518"))
        return out

    # ---- tags with a special look (b_<tag>)
    def _heading(self, n, width, s):
        lines = self.flow(self.inline_kids(n, s), width, s, s.get("align", "left"))
        if n.tag in ("h1", "h2") and lines and s.get("bg") is None:
            ch = "\u2550" if n.tag == "h1" else "\u2500"
            lines.append(self.p(ch * min(width, max(_vlen(x) for x in lines)), {"fg": s.get("fg")}))
        return lines

    b_h1 = b_h2 = b_h3 = b_h4 = b_h5 = b_h6 = _heading

    def b_hr(self, n, width, s):
        return [self.p("\u2500" * width, {"fg": 240})]

    def _list(self, n, width, s):
        out, ordered = [], n.tag == "ol"
        try:
            num = int(n.attrs.get("start", 1))
        except (TypeError, ValueError):
            num = 1
        items = [k for k in _flat(n.kids) if isinstance(k, Node)]
        bw = len(f"{num + len(items)}. ") if ordered else 2
        for k in items:
            if k.tag != "li":
                out += self.block(k, width, s)
                continue
            own = self.own_style(k, s)
            if own.get("hidden"):
                continue
            mark = (f"{num}. " if ordered else "\u2022 ").ljust(bw)
            num += 1
            lines = _squash(self.blocks(k.kids, width - bw, {**s, **own}), True) or [""]
            for j, ln in enumerate(lines):
                out.append((self.p(mark, {"fg": 245}) if j == 0 else " " * bw) + ln)
        return out

    b_ul = b_ol = _list

    def b_dl(self, n, width, s):
        out = []
        for k in _flat(n.kids):
            if isinstance(k, Node):
                if k.tag == "dd":
                    out += ["  " + x for x in self.blocks(k.kids, width - 2, s)]
                else:
                    out += self.block(k, width, s)
        return out

    def b_blockquote(self, n, width, s):
        lines = _squash(self.blocks(n.kids, width - 2, s), True) or [""]
        return [self.p("\u258e ", {"fg": 244}) + x for x in lines]

    def b_pre(self, n, width, s):
        out = []
        for line in "".join(_raw(k) for k in _flat(n.kids)).expandtabs(4).split("\n"):
            while True:
                head, line = _chop(line, width)
                out.append(self.p(head, s))
                if not line:
                    break
        return out

    def b_fieldset(self, n, width, s):
        kids = list(_flat(n.kids))
        leg = next((k for k in kids if isinstance(k, Node) and k.tag == "legend"), None)
        rest = [k for k in kids if k is not leg]
        return self.boxed(_squash(self.blocks(rest, width - 4, s), True), width, _plain(leg).strip() if leg else "")

    def b_details(self, n, width, s):
        kids = list(_flat(n.kids))
        summ = next((k for k in kids if isinstance(k, Node) and k.tag == "summary"), None)
        rest = [k for k in kids if k is not summ]
        head = self.flow([("\u25be " + (_plain(summ).strip() if summ else "Details"), {**s, "b": 1})], width, s)
        return head + ["  " + x for x in self.blocks(rest, width - 2, s)]

    def b_input(self, n, width, s):
        a = n.attrs
        ty = str(a.get("type", "text")).lower()
        val, ph = _t(a.get("value", "")), _t(a.get("placeholder", ""))
        if ty == "password":
            val = "\u2022" * len(val)
        if ty == "range":
            try:
                lo, hi, v = float(a.get("min", 0)), float(a.get("max", 100)), float(a.get("value", 50))
                frac = max(0.0, min(1.0, (v - lo) / ((hi - lo) or 1)))
            except (TypeError, ValueError):
                frac = 0.5
            k = int(round(frac * (width - 5)))
            return [self.p("\u2500" * k, {"fg": 244}) + self.p("\u25cf", {"fg": 39}) + self.p("\u2500" * (width - 5 - k), {"fg": 244})]
        if ty == "color":
            return self.field("\u2588\u2588 " + (val or "#000000"), width, s)
        if ty == "file":
            return self.field("Choose file\u2026", width, s, dim=True)
        if val:
            return self.field(val, width, s)
        return self.field(ph or {"date": "yyyy-mm-dd", "time": "hh:mm"}.get(ty, ""), width, s, dim=True)

    def b_textarea(self, n, width, s):
        try:
            rows = max(2, min(8, int(n.attrs.get("rows", 3))))
        except (TypeError, ValueError):
            rows = 3
        txt = _plain(n).strip()
        return self.field(txt or _t(n.attrs.get("placeholder", "")), width, s, dim=not txt, rows=rows)

    def b_select(self, n, width, s):
        opts = [o for o in _walk(n.kids) if o.tag == "option"]
        pick = next((o for o in opts if o.attrs.get("selected") not in (None, False)), opts[0] if opts else None)
        txt = (_plain(pick).strip() or _t(pick.attrs.get("value", ""))) if pick else ""
        return self.field(txt or "Select\u2026", width, s, dim=not txt, right="\u25be")

    def b_progress(self, n, width, s):
        try:
            v, m = float(n.attrs.get("value", 0)), float(n.attrs.get("max", 1)) or 1.0
        except (TypeError, ValueError):
            v, m = 0.0, 1.0
        frac = max(0.0, min(1.0, v / m))
        w = max(3, width - 8)
        k = int(round(frac * w))
        return [self.p("\u2595" + "\u2588" * k + "\u2591" * (w - k) + "\u258f", {"fg": 41}) + f" {int(frac * 100)}%"]

    b_meter = b_progress

    def b_img(self, n, width, s):
        a = n.attrs
        label = _t(a.get("alt", "")) or os.path.basename(_t(a.get("src", "")).split("?")[0]) or "image"
        return self._screen(label, width, "\u2591", 3, "\u25b2")

    def b_video(self, n, width, s):
        inner = width - 4
        name = os.path.basename(_src(n).split("?")[0]) or "video"
        ctr = lambda x, st=None: self.align(self.p(_chop(x, inner)[0], st or {}), inner, "center")
        bar = "\u2501\u25cf" + "\u2500" * max(2, inner - 11)
        return self.boxed(["", ctr("\u25b6  VIDEO", {"b": 1}), ctr(name, {"dim": 1}), self.p(bar + " 0:00", {"fg": 244})], width)

    def b_audio(self, n, width, s):
        inner = width - 4
        bar = "\u2501\u25cf" + "\u2500" * max(2, inner - 13)
        return self.boxed([self.p("\u25b6 ", {"b": 1}) + self.p(bar, {"fg": 244}) + " 0:00"], width)

    def _placeholder(self, n, width, s):
        return self._screen(n.tag.upper() + " " + os.path.basename(_src(n).split("?")[0]), width, "\u2591", 3, "\u25c6")

    b_iframe = b_embed = b_object = b_canvas = b_svg = b_map = b_math = _placeholder

    def b_table(self, n, width, s):
        rows, cap = [], []

        def walk(node, head):
            for k in _flat(node.kids):
                if not isinstance(k, Node):
                    continue
                if k.tag == "caption":
                    cap.append(_plain(k).strip())
                elif k.tag in ("thead", "tbody", "tfoot"):
                    walk(k, head or k.tag == "thead")
                elif k.tag == "tr":
                    cells = [(_plain(c).strip(), c.tag == "th") for c in _flat(k.kids)
                             if isinstance(c, Node) and c.tag in ("td", "th")]
                    if cells:
                        rows.append((cells, head or all(c[1] for c in cells)))

        walk(n, False)
        out = self.flow([(cap[0], {"dim": 1, "i": 1})], width, s, "center") if cap else []
        if not rows:
            return out
        nc = max(len(r[0]) for r in rows)
        wd = [max([_vlen(r[0][i][0]) for r in rows if i < len(r[0])] + [1]) for i in range(nc)]
        avail = width - (nc + 1) - 2 * nc
        while sum(wd) > avail and max(wd) > 1:
            wd[wd.index(max(wd))] -= 1
        edge = lambda x: self.p(x, {"fg": 244})
        rule = lambda a, m, b: edge(a + m.join("\u2500" * (w + 2) for w in wd) + b)
        out.append(rule("\u250c", "\u252c", "\u2510"))
        for idx, (cells, head) in enumerate(rows):
            cols = []
            for i in range(nc):
                txt = cells[i][0] if i < len(cells) else ""
                cols.append(self.flow([(txt, {"b": 1, "fg": s.get("fg")} if head else {"fg": s.get("fg")})], wd[i], {}) or [""])
            for ln in range(max(len(c) for c in cols)):
                parts = []
                for i in range(nc):
                    cell = cols[i][ln] if ln < len(cols[i]) else ""
                    parts.append(" " + cell + " " * (wd[i] - _vlen(cell)) + " ")
                out.append(edge("\u2502") + edge("\u2502").join(parts) + edge("\u2502"))
            if head and idx + 1 < len(rows) and not rows[idx + 1][1]:
                out.append(rule("\u251c", "\u253c", "\u2524"))
        out.append(rule("\u2514", "\u2534", "\u2518"))
        return out

    def frame(self, lines, width, title):
        inner = width - 4
        edge = lambda x: self.p(x, {"fg": 244})

        def rule(a, mid, b):
            room = width - 2 - _vlen(mid)
            return edge(a + "\u2500" * (room // 2) + mid + "\u2500" * (room - room // 2) + b)

        out = [rule("\u256d", " \u25ac\u25ac\u25ac ", "\u256e")]
        if title:
            t = self.align(self.p(_chop(_t(title), inner)[0], {"b": 1, "dim": 1}), inner, "center")
            out += [edge("\u2502") + " " + t + " " * (inner - _vlen(t)) + " " + edge("\u2502"),
                    edge("\u251c" + "\u2500" * (width - 2) + "\u2524")]
        for ln in lines or [""]:
            ln = _clip(ln, inner)
            out.append(edge("\u2502") + " " + ln + " " * (inner - _vlen(ln)) + " " + edge("\u2502"))
        out.append(rule("\u2570", " \u2594\u2594\u2594\u2594 ", "\u256f"))
        return out


# ---------------------------------------------------------------- public
def terminal(x, width=None, color=None, route=None):
    """Draw a tag tree, a page() or an App (its page `route`) as a phone-sized screen. Returns text."""
    cols = shutil.get_terminal_size((80, 24)).columns
    width = max(24, min(int(width or 40), cols if cols >= 24 else 24))
    if color is None:
        color = sys.stdout.isatty() and "NO_COLOR" not in os.environ and os.environ.get("TERM") != "dumb"
    from . import runtime
    extra = ""
    if hasattr(x, "_preview_tree"):  # an App
        body, title, extra = x._preview_tree(route or "/")
        head = ()
    else:
        title, head, body = x.parts if hasattr(x, "parts") else ("", (), x)
        body, head = runtime.expand_tree(body), runtime.expand_tree(head)  # components become plain tags
    check = Ctx()
    check.rt = runtime.DryRT()
    render([head, body], check)  # same security checks as HTML output: a file that fails there fails here
    css = "\n".join("".join(str(c) for c in _flat(n.kids)) for n in _walk([head, body]) if n.tag == "style") + "\n" + extra
    r = _R(color, _parse_css(css))
    lines = _squash(r.blocks(body, width - 4, {}), strip=True)
    indent = " " * max(0, (cols - width) // 2)
    return "\n".join(indent + ln for ln in r.frame(lines, width, title))


def show(x, width=None, color=None, route=None):
    """Print the phone preview. Works on Mac, Linux, Windows Terminal and Android (Termux)."""
    if os.name == "nt":
        os.system("")  # enable ANSI colours on Windows
    out = terminal(x, width, color, route)
    try:
        print(out)
    except BrokenPipeError:  # e.g.  apks app.py | head
        pass
    except UnicodeEncodeError:
        enc = sys.stdout.encoding or "ascii"
        print(out.encode(enc, "replace").decode(enc))
