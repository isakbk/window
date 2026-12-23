"""Core: Node, render(), every HTML tag as a function, page()."""
import base64
import hashlib
import os
import re
import types

from ._safe import NAME, URL_ATTRS, bad_attr_name, css_decls, css_value, esc, is_external, safe_url

_VOID = frozenset("area base br col embed hr img input link meta source track wbr".split())
_RAW_TEXT = frozenset({"script", "style"})
_DENY = frozenset("frame frameset applet plaintext xmp noembed noframes isindex portal".split())
_REL_TOKENS = ("noopener", "noreferrer")
_EVENTS = ("click", "change", "input", "submit")
_KEYRX = re.compile(r"^[\w.\-]{1,64}$")
_PATHRX = re.compile(r"^/[\w\-./]{0,199}$")
_LOADING_REL = ("stylesheet", "preload", "modulepreload")
_DEFAULT_CSP = {
    "default-src": "'self'", "script-src": "'self'", "style-src": "'self'",
    "img-src": "'self' data: https:", "font-src": "'self' https: data:",
    "connect-src": "'self' https:", "object-src": "'none'", "base-uri": "'none'",
    "form-action": "'self' https:",
}


class Ctx:
    """Collects hashes of inline <script>/<style> so page() can build a strict CSP."""

    def __init__(self):
        self.scripts, self.styles, self.style_attr = set(), set(), False
        # used by App (runtime): handlers, components and their ids
        self.rt, self.owner, self.path, self.counters, self.page_key = None, "", [], {}, "L"


class Raw(str):
    """Trusted HTML. NEVER put user input in unsafe_html()."""


unsafe_html = Raw


def _norm(x):
    if isinstance(x, (list, tuple, types.GeneratorType)):
        return [_norm(i) for i in x]
    return x


class Node:
    __slots__ = ("tag", "kids", "attrs")

    def __init__(self, tag, kids=(), attrs=None, _ok=False):
        tag = str(tag).lower()
        if not NAME.match(tag) or tag in _DENY:
            raise ValueError(f"tag not allowed: {tag!r}")
        if tag in _RAW_TEXT and not _ok:
            raise ValueError(f"<{tag}> must be made with {tag}({'js' if tag == 'script' else 'css'}(...))")
        self.tag, self.kids, self.attrs = tag, tuple(_norm(k) for k in kids), dict(attrs or {})

    def __str__(self):
        return render(self)

    __html__ = __str__  # works with Jinja / MarkupSafe


def attrs_html(tag, attrs, ctx):
    m = {}
    for key, val in attrs.items():
        if val is None or val is False:
            continue
        k = str(key)
        if k.startswith("on_") and callable(val):  # on_click=function (needs an App)
            if k[3:] not in _EVENTS:
                raise ValueError(f"unsupported event {key!r}: use on_click, on_change, on_input or on_submit")
            if ctx.rt is None:
                raise ValueError(f"{key} needs an App: put the tags inside an App page or a Component")
            m["data-on-" + k[3:]] = ctx.rt.register(val, ctx)
            continue
        name = k.rstrip("_").lower()
        name = ("class" if name == "cls" else name).replace("_", "-")
        if name == "to":  # a link to another page of the App
            if not _PATHRX.match(str(val)):
                raise ValueError("to= must be a path such as '/about'")
            m["href"] = "#" + str(val)
            continue
        if name == "bind":  # keep an input in sync with the state
            if not _KEYRX.match(str(val)):
                raise ValueError("bind= name may use letters, digits, _ . - only (max 64)")
            m["data-bind"] = str(val)
            continue
        if bad_attr_name(name):
            hint = " Use on_click=function inside an App, or JS.on(...) in a static page." if name.startswith("on") else ""
            raise ValueError(f"attribute not allowed: {key!r}.{hint}")
        m[name] = val
    if tag == "iframe":
        m.setdefault("sandbox", "")
        m.setdefault("referrerpolicy", "no-referrer")
    if str(m.get("target", "")).lower() == "_blank":
        rel = m.get("rel", "")
        toks = [str(t) for t in rel] if isinstance(rel, (list, tuple)) else str(rel).split()
        m["rel"] = " ".join(dict.fromkeys(toks + list(_REL_TOKENS)))
    if tag == "meta" and str(m.get("http-equiv", "")).strip().lower() == "refresh":
        raise ValueError("<meta http-equiv=refresh> is blocked")
    rel_v = m.get("rel", "")
    rel_s = " ".join(map(str, rel_v)) if isinstance(rel_v, (list, tuple)) else str(rel_v)
    ext = None
    if tag == "script":
        ext = m.get("src")
    elif tag == "link" and any(t in rel_s.lower().split() for t in _LOADING_REL):
        ext = m.get("href")
    if ext and is_external(ext):
        if "integrity" not in m:
            raise ValueError(f"external <{tag}> needs integrity='sha384-...' (supply-chain safety)")
        m.setdefault("crossorigin", "anonymous")
    out = []
    for name, val in m.items():
        if val is True:
            out.append(f" {name}")
            continue
        if name == "style":
            val = css_decls(val) if isinstance(val, dict) else css_value(val)
            ctx.style_attr = True
        elif isinstance(val, (list, tuple)):
            val = " ".join(str(part) for part in val if part)
        val = str(val)
        if (name in URL_ATTRS or (name == "data" and tag == "object")) and not safe_url(val):
            raise ValueError(f"unsafe URL in {name}: {val[:40]!r}")
        out.append(f' {name}="{esc(val)}"')
    return "".join(out)


def render(x, ctx=None):
    """Turn nodes into safe HTML. All text and attribute values are escaped."""
    ctx = Ctx() if ctx is None else ctx
    if x is None or isinstance(x, bool):
        return ""
    if isinstance(x, Raw):
        return str(x)
    if isinstance(x, Node):
        a = attrs_html(x.tag, x.attrs, ctx)
        if x.tag in _VOID:
            return f"<{x.tag}{a}>"
        if x.tag in _RAW_TEXT:
            txt = "".join(str(k) for k in x.kids)
            txt = txt.replace("\r\n", "\n").replace("\r", "\n").replace("</", "<\\/").replace("<!--", "<\\!--")
            if txt:
                digest = base64.b64encode(hashlib.sha256(txt.encode("utf-8")).digest()).decode()
                (ctx.scripts if x.tag == "script" else ctx.styles).add(digest)
            return f"<{x.tag}{a}>{txt}</{x.tag}>"
        return f"<{x.tag}{a}>{render(x.kids, ctx)}</{x.tag}>"
    hook = getattr(x, "__apks_render__", None)  # components and page boxes
    if hook is not None:
        return hook(ctx)
    if isinstance(x, (list, tuple, types.GeneratorType)):
        return "".join(render(item, ctx) for item in x)
    return esc(x)


def tag(name, *kids, **attrs):
    """Any custom tag: tag("my-card", "hi", cls="x")"""
    return Node(name, kids, attrs)


def _make(name):
    def f(*kids, **attrs):
        return Node(name, kids, attrs)
    f.__name__ = f.__qualname__ = name
    f.__doc__ = f"<{name}> element"
    return f


class _H:
    """h.input, h.my_card ... : every tag by name, no star-import needed."""

    def __getattr__(self, name):
        if name.startswith("__"):
            raise AttributeError(name)
        return _make(name.rstrip("_").replace("_", "-"))


h = _H()


# ---- logic helpers (JSX-style: tags and logic in the same place) ----
def fragment(*kids):
    """Group tags without a wrapper element (like <></> in JSX)."""
    return list(kids)


def when(condition, *kids, otherwise=None):
    """when(user, p("Hi")) -> shows tags only if condition is true."""
    return list(kids) if condition else otherwise


def each(items, fn):
    """each(["a","b"], lambda x: li(x))  (a list comprehension works too)."""
    return [fn(item) for item in items]


# ---- every HTML tag ----
TAGS = ("a abbr address area article aside audio b base bdi bdo blockquote body br button canvas caption "
        "cite code col colgroup data datalist dd del details dfn dialog div dl dt em embed fieldset "
        "figcaption figure footer form h1 h2 h3 h4 h5 h6 head header hgroup hr html i iframe img input ins "
        "kbd label legend li link main map mark menu meta meter nav noscript object ol optgroup option "
        "output p picture pre progress q rp rt ruby s samp search section select slot small source span "
        "strong sub summary sup table tbody td template textarea tfoot th thead time title tr track u ul "
        "var video wbr").split()
PY_NAMES = frozenset({"del", "input", "map", "object", "time"})  # become del_, input_, ...

__all__ = ["Node", "Raw", "unsafe_html", "Document", "page", "render", "tag", "h",
           "fragment", "when", "each"]
for _t in TAGS:
    _n = _t + "_" if _t in PY_NAMES else _t
    globals()[_n] = _make(_t)
    __all__.append(_n)


# ---- full page + strict Content-Security-Policy ----
class Document(str):
    def save(self, path="index.html"):
        with open(path, "w", encoding="utf-8") as f:
            f.write(self)
        return path

    def browser(self):
        """Open the page in your web browser."""
        import os
        import pathlib
        import tempfile
        import webbrowser
        fd, path = tempfile.mkstemp(suffix=".html")
        os.close(fd)
        self.save(path)
        webbrowser.open(pathlib.Path(path).as_uri())
        return path


def _policy(csp, ctx):
    if not csp:
        return ""
    if isinstance(csp, str):
        return csp
    d = dict(_DEFAULT_CSP)
    if isinstance(csp, dict):
        d.update(csp)
    for key, hashes in (("script-src", ctx.scripts), ("style-src", ctx.styles)):
        if hashes:
            d[key] = d.get(key, "'self'") + "".join(f" 'sha256-{x}'" for x in sorted(hashes))
    if ctx.style_attr:
        d["style-src-attr"] = "'unsafe-inline'"
    return "; ".join(f"{k} {v}" for k, v in d.items())


def page(*body, title="", head=(), lang="en", csp=True, **body_attrs):
    """A complete HTML document. csp=True adds a strict policy; csp=False turns it off;
    csp={"img-src": "..."} replaces one directive; csp="..." sets your own policy."""
    head, body = _norm(head), _norm(body)
    ctx = Ctx()
    head_html = render(head, ctx)
    body_html = render(body, ctx)
    b_attrs = attrs_html("body", body_attrs, ctx)
    h_attrs = attrs_html("html", {"lang": lang}, ctx)
    policy = _policy(csp, ctx)
    meta_csp = f'<meta http-equiv="Content-Security-Policy" content="{esc(policy)}">' if policy else ""
    doc = Document(
        f'<!doctype html><html{h_attrs}><head><meta charset="utf-8">{meta_csp}'
        '<meta name="viewport" content="width=device-width,initial-scale=1">'
        f"<title>{esc(title)}</title>{head_html}</head><body{b_attrs}>{body_html}</body></html>")
    doc.parts = (title, head, body)  # lets show() draw the same tree in the terminal
    return doc


# ---- images as safe data: addresses
_MIME = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".gif": "image/gif", ".webp": "image/webp"}


def data_uri(path):
    """Read a local png/jpg/gif/webp file as a data: address, for img(src=data_uri("logo.png"))."""
    ext = os.path.splitext(str(path))[1].lower()
    if ext not in _MIME:
        raise ValueError("only png, jpg, gif and webp images")
    with open(path, "rb") as f:
        return f"data:{_MIME[ext]};base64,{base64.b64encode(f.read()).decode()}"


__all__.append("data_uri")
