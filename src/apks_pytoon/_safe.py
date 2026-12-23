"""Security helpers: every value that comes from your data passes through here."""
import html as _html
import json
import re

NAME = re.compile(r"^[a-z][a-z0-9\-]*$")
PROP = re.compile(r"^(--[\w\-]+|-?[a-z][a-z0-9\-]*)$")
URL_ATTRS = frozenset("href src action formaction poster cite background manifest ping".split())
_BAD_CSS = re.compile(r"[<>{}\\]|@import|expression\s*\(|javascript:|behavior\s*:|-moz-binding", re.I)


def esc(value):
    return _html.escape(str(value), quote=True)


def _clean(url):
    return re.sub(r"[\x00-\x20\x7f-\x9f]+", "", str(url)).lower()


def safe_url(url):
    c = _clean(url)
    if c.startswith(("//", "\\")):
        return False
    m = re.match(r"^([a-z][a-z0-9+.\-]*):", c)
    if not m:
        return True  # relative link or #anchor
    if m.group(1) in ("http", "https", "mailto", "tel"):
        return True
    return c.startswith("data:image/") and not c.startswith("data:image/svg")


def is_external(url):
    return _clean(url).startswith(("http:", "https:"))


def bad_attr_name(name):
    return ((not NAME.match(name)) or name.startswith(("on", "data-on-")) or name == "srcdoc"
            or name in ("data-bind", "data-c", "data-comp"))


def css_value(value):
    v = str(value).strip()
    if _BAD_CSS.search(v):
        raise ValueError(f"unsafe css value: {v[:40]!r}")
    for u in re.findall(r"url\(\s*['\"]?([^)'\"]*)", v, re.I):
        if not safe_url(u):
            raise ValueError(f"unsafe url() in css: {u[:40]!r}")
    return v


_ALIAS = {"bg": "background", "pad": "padding", "m": "margin", "radius": "border-radius", "size": "font-size",
          "w": "width", "h": "height", "maxw": "max-width", "minh": "min-height", "shadow": "box-shadow"}
_FLAGS = {"center": ("text-align", "center"), "bold": ("font-weight", "700"), "italic": ("font-style", "italic"),
          "underline": ("text-decoration", "underline"), "flex": ("display", "flex"), "grid": ("display", "grid"),
          "hidden": ("display", "none"), "pointer": ("cursor", "pointer"), "round": ("border-radius", "999px"),
          "border": ("border", "1px solid #ccd"), "shadow": ("box-shadow", "0 2px 8px rgba(0,0,0,.15)")}
_UNITLESS = frozenset("opacity z-index flex flex-grow flex-shrink font-weight line-height order zoom aspect-ratio "
                      "column-count animation-iteration-count".split())


def _px(n):
    return "0" if n == 0 else f"{n:g}px"


def _is_num(x):
    return isinstance(x, (int, float)) and not isinstance(x, bool)


def _fmt(prop, v):
    if isinstance(v, (list, tuple)):  # pad=(8, 16)  ->  8px 16px
        return " ".join(_px(x) if _is_num(x) else str(x) for x in v)
    if _is_num(v):  # numbers are pixels, except where CSS has no unit
        return str(v) if prop in _UNITLESS else _px(v)
    return v


def css_pairs(props):
    """[(property, value)] with short names, px numbers and True-shortcuts. None and False are skipped."""
    if not isinstance(props, dict):
        raise TypeError("css properties must be a dict or keyword arguments")
    out = []
    for key, value in props.items():
        if value is None or value is False:
            continue
        k = str(key).replace("_", "-")
        k = k if k.startswith("--") else k.lower()
        if value is True:
            if k not in _FLAGS:
                raise ValueError(f"{key}=True is not a CSS shortcut: give it a value, for example {key}='...'")
            k, value = _FLAGS[k]
        else:
            k = _ALIAS.get(k, k)
        if not PROP.match(k):
            raise ValueError(f"bad css property: {key!r}")
        out.append((k, css_value(_fmt(k, value))))
    return out


def css_decls(props):
    return ";".join(f"{k}:{v}" for k, v in css_pairs(props))


def js_str(value):
    """A JSON string that is also safe inside <script>."""
    return (json.dumps(str(value)).replace("<", "\\u003c").replace(">", "\\u003e")
            .replace("&", "\\u0026").replace("\u2028", "\\u2028").replace("\u2029", "\\u2029"))
