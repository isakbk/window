"""App runtime: pages, components, events, direct element helpers, and the web/desktop server."""
import base64
import copy
import hashlib
import hmac
import inspect
import json
import os
import re
import secrets
import threading
import traceback
import types
import webbrowser
from collections import OrderedDict
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlsplit

from . import _targets, core
from ._safe import URL_ATTRS, bad_attr_name, css_decls, esc, safe_url
from .core import Ctx, Node, render
from .style import CSS, css, scope_css

_NAME = re.compile(r"^[\w\-]{1,64}$")
_KEY = re.compile(r"^[\w.\-]{1,64}$")
_PATH = re.compile(r"^/[\w\-./]{0,199}$")
_MAX_BODY = 100_000
_MAX_UPLOAD = 8_000_000  # a form with files (the browser allows 5 MB of files)
_MAX_SESSIONS = 500
_COMPONENTS = {}  # class name -> class (every Component subclass registers itself)

_BASE = ("*{box-sizing:border-box}apks-c{display:contents}"
         "body{margin:0;font:16px system-ui,sans-serif;background:#f5f6f8;color:#1b1f23}"
         "#app{max-width:640px;margin:auto;min-height:100vh}"
         "header,footer{padding:14px 16px;background:#1f6feb;color:#fff}header{font-weight:700;font-size:1.2em}"
         "nav{display:flex;gap:16px;padding:12px 16px;background:#fff;border-bottom:1px solid #e3e6ea}"
         "nav a{color:#1f6feb;text-decoration:none;font-weight:600}main,section{padding:16px}"
         "button{min-height:44px;padding:0 18px;border:0;border-radius:10px;background:#1f6feb;color:#fff;"
         "font:inherit;cursor:pointer}"
         "input,textarea,select{width:100%;min-height:44px;padding:8px 12px;margin:6px 0;border:1px solid #ccd;"
         "border-radius:10px;font:inherit}label{display:block;margin-top:8px}[hidden]{display:none!important}")

# The browser side. It only sends events and applies the answer: no eval, no innerHTML from user data.
_CLIENT = r"""(()=>{
const T=document.querySelector('meta[name="apks-t"]').content,A=document.getElementById("app");
const ACT={text:(e,v)=>{e.textContent=v},value:(e,v)=>{e.value=v},add:(e,v)=>e.classList.add(v),
remove:(e,v)=>e.classList.remove(v),toggle:(e,v)=>v?e.classList.toggle(v):(e.hidden=!e.hidden),
show:e=>{e.hidden=false},hide:e=>{e.hidden=true},focus:e=>e.focus(),scroll:e=>e.scrollIntoView({behavior:"smooth"}),
attr:(e,v)=>e.setAttribute(v[0],v[1]),css:(e,v)=>e.style.setProperty(v[0],v[1]),del:e=>e.remove(),
append:(e,v)=>e.insertAdjacentHTML("beforeend",v),prepend:(e,v)=>e.insertAdjacentHTML("afterbegin",v)};
function run(l){for(const a of l){let n;try{n=document.querySelectorAll(a.s)}catch(x){continue}
const f=ACT[a.a];if(f)n.forEach(e=>{try{f(e,a.v)}catch(x){}})}}
function keep(fn){const f=document.activeElement,id=f&&f.id,s=f&&f.selectionStart,e=f&&f.selectionEnd;fn();
if(id){const n=document.getElementById(id);if(n&&n!==document.activeElement){n.focus();try{n.setSelectionRange(s,e)}catch(x){}}}}
function apply(d){
keep(()=>{if(typeof d.page==="string"){A.innerHTML=d.page;if(d.nav)window.scrollTo(0,0)}
if(d.title)document.title=d.title;
if(d.c)for(const u of d.c){const n=document.querySelector('[data-c="'+u[0].replace(/["\\]/g,"\\$&")+'"]');if(n)n.innerHTML=u[1]}});
if(d.a)run(d.a);if(d.go)go(d.go)}
function go(p){if(location.hash==="#"+p)send({nav:p});else location.hash="#"+p}
async function send(p){try{const r=await fetch("/e",{method:"POST",credentials:"same-origin",
headers:{"X-Token":T,"X-Upload":p.files?"1":"0","Content-Type":"application/json"},body:JSON.stringify(p)});if(r.ok)apply(await r.json())}catch(x){}}
const b64=f=>new Promise((ok,no)=>{const r=new FileReader();r.onload=()=>ok(r.result.slice(r.result.indexOf(",")+1));r.onerror=no;r.readAsDataURL(f)});
async function upload(form,p){const o={};let total=0;for(const i of form.querySelectorAll('input[type="file"]')){
const f=i.files[0],k=i.name||i.id;if(!f||!k)continue;total+=f.size;o[k]={name:f.name,type:f.type,data:total<=5242880?await b64(f):null}}
if(Object.keys(o).length)p.files=o;send(p)}
const val=e=>e.type==="checkbox"?e.checked:e.value;
function vals(){const o={};let n=0;for(const i of A.querySelectorAll("input[id],textarea[id],select[id]")){
if(n++>200)break;o[i.id]=(i.type==="checkbox"||i.type==="radio")?i.checked:i.value}return o}
for(const ev of ["click","change","input","submit"]){document.addEventListener(ev,x=>{
const t=x.target.closest&&x.target.closest("[data-on-"+ev+"]");
if(t){if(ev==="submit"||t.tagName==="A")x.preventDefault();
const p={h:t.getAttribute("data-on-"+ev),ev:ev,value:val(t),values:vals()};
if(t.tagName==="FORM"){p.form=Object.fromEntries(new FormData(t));upload(t,p)}else send(p)}
if(ev==="input"){const b=x.target.getAttribute&&x.target.getAttribute("data-bind");
if(b){const c=x.target.closest("[data-c]");send({b:b,value:val(x.target),c:c?c.getAttribute("data-c"):null})}}})}
addEventListener("hashchange",()=>{const h=location.hash;if(h.startsWith("#/"))send({nav:h.slice(1)});else if(h==="")send({nav:"/"})});
if(location.hash.startsWith("#/")&&location.hash!=="#/")send({nav:location.hash.slice(1)});
})();"""
_sha = lambda text: base64.b64encode(hashlib.sha256(text.encode("utf-8")).digest()).decode()
_CLIENT_HASH = _sha(_CLIENT)
_SEC = [("X-Content-Type-Options", "nosniff"), ("X-Frame-Options", "DENY"), ("Referrer-Policy", "no-referrer"),
        ("Cache-Control", "no-store"), ("Cross-Origin-Opener-Policy", "same-origin")]


def _resp(status, body=b"", ctype="text/plain; charset=utf-8", extra=()):
    return status, [("Content-Type", ctype), *_SEC, *extra], body


def _eq(a, b):
    return hmac.compare_digest(str(a).encode(), str(b).encode())


def _call(fn, *args):
    try:
        n = len(inspect.signature(fn).parameters)
    except (TypeError, ValueError):
        n = len(args)
    return fn(*args[:n])


def _limit(headers):
    return _MAX_UPLOAD if headers.get("x-upload") == "1" else _MAX_BODY


class UploadedFile:
    """A file sent with a form: .name .type .size .data (bytes) and .save()."""

    def __init__(self, name, type_, data):
        base = str(name).replace("\\", "/").rsplit("/", 1)[-1]
        self.name = re.sub(r"[^\w.\- ]", "_", base).lstrip(". ")[-100:] or "file"
        self.type, self.data, self.size = str(type_)[:100], data, len(data)

    def save(self, folder=None):
        """Write the file and return its path. Default folder: apks_uploads in the home (or app) folder."""
        if folder is None:
            folder = os.path.join(os.environ.get("ANDROID_PRIVATE") or os.path.expanduser("~"), "apks_uploads")
        os.makedirs(folder, exist_ok=True)
        path = os.path.join(folder, secrets.token_hex(4) + "_" + self.name)
        with open(path, "xb") as f:
            f.write(self.data)
        return path


def _files(m):
    out, big = {}, set()
    if isinstance(m, dict):
        for k, v in list(m.items())[:10]:
            if not isinstance(v, dict):
                continue
            if v.get("data") is None:
                big.add(str(k)[:64])
                continue
            try:
                data = base64.b64decode(str(v["data"]), validate=True)
            except ValueError:
                continue
            out[str(k)[:64]] = UploadedFile(v.get("name", ""), v.get("type", ""), data)
    return out, big


def _clean_map(m):
    out = {}
    if isinstance(m, dict):
        for k, v in list(m.items())[:200]:
            if isinstance(v, bool):
                out[str(k)[:64]] = v
            elif isinstance(v, (str, int, float)):
                out[str(k)[:64]] = str(v)[:10000]
    return out


# ---------------------------------------------------------------- state
class _State(dict):
    """A dict that notices changes. A change is what makes the page or component draw itself again."""

    def __init__(self, *a, **k):
        super().__init__(*a, **k)
        self.dirty = False

    def touch(self):
        """Call after changing something inside a list or dict that is stored here."""
        self.dirty = True

    def __setitem__(self, k, v):
        super().__setitem__(k, v)
        self.dirty = True

    def __delitem__(self, k):
        super().__delitem__(k)
        self.dirty = True

    def update(self, *a, **k):
        super().update(*a, **k)
        self.dirty = True

    def pop(self, *a):
        self.dirty = True
        return super().pop(*a)

    def popitem(self):
        self.dirty = True
        return super().popitem()

    def clear(self):
        super().clear()
        self.dirty = True

    def setdefault(self, k, d=None):
        if k not in self:
            self.dirty = True
        return super().setdefault(k, d)


class Session:
    """Everything one visitor owns: state, component states and the registered event handlers."""

    def __init__(self, app, sid):
        self.sid, self.csrf = sid, secrets.token_urlsafe(24)
        self.state = _State(copy.deepcopy(app.initial_state) if app else {})
        self.cstates, self.handlers, self.comps = {}, {}, {}
        self.n, self.route, self.lock = 0, "/", threading.RLock()

    def drop_handlers(self, cid):
        for k in [k for k, (_, o) in self.handlers.items() if o == cid or o.startswith(cid + ">")]:
            del self.handlers[k]


# ---------------------------------------------------------------- components
class Component:
    """A reusable piece of the page with its own state. Only this piece is redrawn when its state changes.

        class Counter(Component):
            state = {"n": 0}
            style = css(rule(".box", padding="12px"))
            def add(self, ev): self.state["n"] += 1
            def render(self): return div(p(self.state["n"]), button("+", on_click=self.add), cls="box")
    """

    state = {}
    style = None

    def __init_subclass__(cls, **kw):
        super().__init_subclass__(**kw)
        if not re.fullmatch(r"\w+", cls.__name__):
            raise ValueError("component class names may use letters, digits and _ only")
        _COMPONENTS[cls.__name__] = cls

    def __init__(self, *kids, key=None, **props):
        self.kids, self.key, self.props, self.id = list(kids), key, props, None
        self.state = _State(copy.deepcopy(type(self).state))

    def init(self):
        """Runs once, when the state is first created. Props are available here."""

    def render(self):
        raise NotImplementedError(f"{type(self).__name__}.render() is missing")

    def __apks_render__(self, ctx):
        if ctx.rt is None:
            raise ValueError("components need an App: use them inside an App page")
        return ctx.rt.component(self, ctx)

    def __apks_expand__(self, rt, ctx):
        cid = rt._enter(self, ctx)
        prev, ctx.path = ctx.path, ctx.path + [cid]
        try:
            return expand(self.render(), rt, ctx)
        finally:
            ctx.path = prev


class _PageBox:
    """Marks where the page content goes (so components get ids that belong to this page)."""

    def __init__(self, key, fn):
        self.key, self.fn = key, fn

    def __apks_render__(self, ctx):
        prev, ctx.page_key = ctx.page_key, self.key
        try:
            return render(self.fn(), ctx)
        finally:
            ctx.page_key = prev

    def __apks_expand__(self, rt, ctx):
        prev, ctx.page_key = ctx.page_key, self.key
        try:
            return expand(self.fn(), rt, ctx)
        finally:
            ctx.page_key = prev


def expand(x, rt, ctx):
    """Turn components into plain tags (used for the terminal preview)."""
    if x is None or isinstance(x, bool):
        return x
    if isinstance(x, (list, tuple, types.GeneratorType)):
        return [expand(i, rt, ctx) for i in x]
    if isinstance(x, Node):
        return Node(x.tag, [expand(k, rt, ctx) for k in x.kids], x.attrs, _ok=True)
    hook = getattr(x, "__apks_expand__", None)
    return hook(rt, ctx) if hook else x


def expand_tree(tree):
    rt = Runtime(None, Session(None, "preview"))
    return expand(tree, rt, rt.ctx())


class DryRT:
    """Validation and preview: handlers are accepted but never called."""

    def register(self, fn, ctx):
        return "x"


class Runtime:
    """One render pass for one session."""

    def __init__(self, app, sess):
        self.app, self.sess = app, sess

    def ctx(self, owner="", path=()):
        c = Ctx()
        c.rt, c.owner, c.path = self, owner, list(path)
        return c

    def register(self, fn, ctx):
        s = self.sess
        s.n += 1
        hid = f"h{s.n}"
        s.handlers[hid] = (fn, ctx.owner)
        return hid

    def _enter(self, comp, ctx):
        cls = type(comp).__name__
        parent = ctx.path[-1] if ctx.path else ctx.page_key
        idx = ctx.counters.get((parent, cls), 0)
        ctx.counters[(parent, cls)] = idx + 1
        key = str(comp.key if comp.key is not None else idx)
        if not _KEY.match(key):
            raise ValueError("component key may use letters, digits, _ . - only")
        cid = f"{parent}>{cls}:{key}" if ctx.path else f"{ctx.page_key}~{cls}:{key}"
        s = self.sess
        st = s.cstates.get(cid)
        fresh = st is None
        if fresh:
            st = s.cstates[cid] = _State(copy.deepcopy(type(comp).state))
        comp.state, comp.id = st, cid
        if fresh:
            comp.init()
            st.dirty = False
        s.comps[cid] = comp
        return cid

    def component(self, comp, ctx):
        cid = self._enter(comp, ctx)
        prev = ctx.owner, ctx.path
        ctx.owner, ctx.path = cid, ctx.path + [cid]
        try:
            inner = render(comp.render(), ctx)
        finally:
            ctx.owner, ctx.path = prev
        return f'<apks-c data-c="{esc(cid)}" data-comp="{esc(type(comp).__name__)}">{inner}</apks-c>'


# ---------------------------------------------------------------- direct element helpers
def _cls(name):
    if not _NAME.match(str(name)):
        raise ValueError("class and id names may use letters, digits, _ and - only")
    return str(name)


class Ref:
    """A handle to elements on the page. Like the DOM, but one short call: ev.id("box").hide()"""

    def __init__(self, ev, sel):
        self._ev, self._sel = ev, sel

    def _do(self, a, v=""):
        self._ev._actions.append({"a": a, "s": self._sel, "v": v})
        return self

    def text(self, value):
        return self._do("text", str(value)[:10000])

    def value(self, value):
        return self._do("value", str(value)[:10000])

    def add_class(self, name):
        return self._do("add", _cls(name))

    def remove_class(self, name):
        return self._do("remove", _cls(name))

    def toggle_class(self, name):
        return self._do("toggle", _cls(name))

    def show(self):
        return self._do("show")

    def hide(self):
        return self._do("hide")

    def toggle(self):
        return self._do("toggle", "")

    def focus(self):
        return self._do("focus")

    def scroll_to(self):
        return self._do("scroll")

    def remove(self):
        return self._do("del")

    def attr(self, name, value):
        n = str(name).lower()
        if bad_attr_name(n):
            raise ValueError(f"attribute not allowed: {name!r}")
        if n in URL_ATTRS and not safe_url(value):
            raise ValueError(f"unsafe URL in {name}")
        return self._do("attr", [n, str(value)[:10000]])

    def style(self, **props):
        for k, v in props.items():
            name, val = css_decls({k: v}).split(":", 1)
            self._do("css", [name, val])
        return self

    def append(self, node):
        return self._do("append", self._ev._html(node))

    def prepend(self, node):
        return self._do("prepend", self._ev._html(node))


class Event:
    """What a handler receives: the value typed or clicked, and helpers to change the page."""

    def __init__(self, app, sess, d):
        self._app, self._sess, self._actions, self._go = app, sess, [], None
        self.type = str(d.get("ev", ""))[:16]
        v = d.get("value")
        self.value = str(v)[:10000] if isinstance(v, str) else (v if isinstance(v, (bool, int, float)) else None)
        self.form, self.values = _clean_map(d.get("form")), _clean_map(d.get("values"))
        self.state = sess.state
        self.files, self.too_big = _files(d.get("files"))

    def file(self, name):
        """The UploadedFile of <input type="file" id=name>, or None."""
        return self.files.get(name)

    def id(self, name):
        return Ref(self, f'[id="{_cls(name)}"]')

    def cls(self, name):
        return Ref(self, f'[class~="{_cls(name)}"]')

    def q(self, selector):
        s = str(selector)
        if not 0 < len(s) <= 200 or re.search(r"[\x00-\x1f]", s):
            raise ValueError("bad selector")
        return Ref(self, s)

    def get(self, name, default=None):
        """The current value of an input that has id=name (or name=name inside a form)."""
        return self.values.get(name, self.form.get(name, default))

    def go(self, path):
        if not _PATH.match(str(path)):
            raise ValueError("go() needs a path such as '/about'")
        self._go = str(path)

    def _html(self, node):
        return render(node, Runtime(self._app, self._sess).ctx())


# ---------------------------------------------------------------- the App
def _default_404():
    return core.main(core.h2("Page not found"), core.a("Go home", to="/"))


class App:
    """App(title, state=, style=, layout=) - pages, components and a server in one object."""

    def __init__(self, title="App", state=None, style=None, layout=None, debug=False, icon=None):
        if style is not None and not isinstance(style, CSS):
            style = css(style)  # a rule, a list or a dict is fine; plain text is not
        self.title = str(title)[:100]
        self.initial_state = copy.deepcopy(state or {})
        self.style, self._layout, self.debug = style, layout, debug
        self._routes, self._notfound = [], None
        self._sessions = OrderedDict()
        self._lock = threading.RLock()
        self.launch_token = secrets.token_urlsafe(24)
        self.private, self.secure_cookie, self.started = True, False, False
        self._hosts, self.server, self.port = None, None, 0
        try:
            import sys
            f = sys._getframe(1).f_globals.get("__file__")
        except Exception:
            f = None
        self.root = os.path.dirname(os.path.abspath(f)) if f else os.getcwd()
        self.icon = (icon if os.path.isabs(icon) else os.path.join(self.root, icon)) if icon else None
        _targets.APPS.append(self)

    # ---- pages
    def page(self, route="/", title=None):
        """@app.page("/about", title="About")  -  route may contain <name> parts: "/user/<id>"."""
        def deco(fn):
            self.add_page(route, fn, title)
            return fn
        return deco

    def add_page(self, route, fn, title=None):
        if not re.fullmatch(r"/[\w\-./<>]*", route):
            raise ValueError(f"bad route: {route!r}")
        names = re.findall(r"<(\w+)>", route)
        rx = re.compile("^" + re.sub(r"<\w+>", "([^/]+)", re.escape(route)) + "$")
        self._routes = [r for r in self._routes if r[0].pattern != rx.pattern] + [(rx, names, fn, title)]

    def layout(self, fn):
        """@app.layout  def layout(content, s): ...  - the frame around every page."""
        self._layout = fn
        return fn

    def not_found(self, fn):
        self._notfound = fn
        return fn

    def _load(self, folder, extra):
        d = os.path.join(self.root, folder)
        if not os.path.isdir(d):
            raise FileNotFoundError(f"folder not found: {d}")
        from . import __all__ as names
        import apks_pytoon as pkg
        out = []
        for name in sorted(os.listdir(d)):
            if name.endswith(".py") and not name.startswith("__"):
                path = os.path.join(d, name)
                g = {n: getattr(pkg, n) for n in names}
                g.update(_COMPONENTS)
                g.update(extra)
                g.update({"__name__": f"{folder}.{name[:-3]}", "__file__": path})
                with open(path, encoding="utf-8") as f:
                    exec(compile(f.read(), path, "exec"), g)
                out.append((name[:-3], g))
        return out

    def components_from(self, folder="components"):
        """Load every file of a folder. Component classes in them can be used everywhere without imports."""
        loaded = self._load(folder, {})
        for _, g in loaded:
            g.update(_COMPONENTS)
        return self

    def pages_from(self, folder="pages"):
        """File-based pages: index.py is '/', about.py is '/about'. _layout.py is the frame, _404.py the missing page."""
        for name, g in self._load(folder, {}):
            if name == "_layout":
                if callable(g.get("layout")):
                    self._layout = g["layout"]
                continue
            fn = g.get("page") or g.get("render")
            if not callable(fn) or fn is core.page:
                raise ValueError(f"{folder}/{name}.py needs a function named page")
            if name == "_404":
                self._notfound = fn
                continue
            title = g.get("title")      # without one, "title" is the <title> tag function
            self.add_page(g.get("route") or ("/" if name == "index" else "/" + name), fn,
                          title if isinstance(title, str) else None)
        return self

    def _match(self, path):
        for rx, names, fn, title in self._routes:
            m = rx.match(path)
            if m:
                return fn, dict(zip(names, m.groups())), title
        return (self._notfound or _default_404), {}, "Not found"

    @staticmethod
    def _call_page(fn, sess, params):
        kw = {}
        for name, p in inspect.signature(fn).parameters.items():
            if name in ("s", "state"):
                kw[name] = sess.state
            elif name == "params":
                kw[name] = params
            elif name in params:
                kw[name] = params[name]
            elif p.default is p.empty and p.kind in (p.POSITIONAL_OR_KEYWORD, p.KEYWORD_ONLY):
                raise TypeError(f"page parameter {name!r} is unknown: use s, params or a route name such as <id>")
        return fn(**kw)

    def _compose(self, sess, path, fn, params):
        box = _PageBox(path, lambda: self._call_page(fn, sess, params))
        if self._layout is None:
            return box
        names = list(inspect.signature(self._layout).parameters)[1:]
        return self._layout(box, **{n: sess.state for n in names if n in ("s", "state")})

    def _render_page(self, sess, path):
        fn, params, title = self._match(path)
        sess.handlers.clear()
        sess.comps.clear()
        sess.route = path
        rt = Runtime(self, sess)
        try:
            html = render(self._compose(sess, path, fn, params), rt.ctx())
        except Exception as exc:
            traceback.print_exc()
            sess.handlers.clear()
            sess.comps.clear()
            msg = f"{type(exc).__name__}: {exc}" if self.debug else "Please try again."
            html = render(core.main(core.h2("Something went wrong"), core.p(msg)), rt.ctx())
            title = "Error"
        return html, str(title or self.title)[:100]

    def _preview_tree(self, route="/"):
        sess = Session(self, "preview")
        fn, params, title = self._match(route)
        rt = Runtime(self, sess)
        tree = expand(self._compose(sess, route, fn, params), rt, rt.ctx())
        styles = [str(self.style or "")] + [str(c.style) for c in _COMPONENTS.values() if c.style is not None]
        return tree, title or self.title, "\n".join(styles)

    # ---- events
    def _rerender(self, sess, cid):
        comp = sess.comps.get(cid)
        if comp is None:
            return None
        sess.drop_handlers(cid)
        rt = Runtime(self, sess)
        return render(comp.render(), rt.ctx(owner=cid, path=[cid]))

    def _handle(self, sess, d):
        if not isinstance(d, dict):
            raise ValueError("bad request")
        if "nav" in d:
            path = d["nav"]
            if not isinstance(path, str) or not _PATH.match(path):
                raise ValueError("bad path")
            html, title = self._render_page(sess, path)
            return {"page": html, "nav": 1, "title": title}
        if "b" in d:  # an input with bind="name": keep the state in sync, no redraw
            key, val, cid = d["b"], d.get("value"), d.get("c")
            if not isinstance(key, str) or not _KEY.match(key) or not isinstance(val, (str, bool, int, float)):
                raise ValueError("bad bind")
            st = sess.cstates.get(cid) if cid else sess.state
            if st is not None:
                dict.__setitem__(st, key, val if isinstance(val, (bool, int, float)) else val[:10000])
            return {}
        entry = sess.handlers.get(d.get("h"))
        if entry is None:
            return {}
        ev = Event(self, sess, d)
        try:
            _call(entry[0], ev)
        except Exception:
            traceback.print_exc()
            return {}
        out = {}
        page_dirty, sess.state.dirty = sess.state.dirty, False
        dirty = [c for c, st in sess.cstates.items() if st.dirty]
        for c in dirty:
            sess.cstates[c].dirty = False
        if page_dirty:  # shared state changed: draw the page again
            out["page"], title = self._render_page(sess, sess.route)
        else:  # only the components whose own state changed are drawn again
            ups = []
            for c in dirty:
                if any(c.startswith(o + ">") for o in dirty if o != c):
                    continue
                html = self._rerender(sess, c)
                if html is not None:
                    ups.append([c, html])
            if ups:
                out["c"] = ups
        if ev._actions:
            out["a"] = ev._actions
        if ev._go:
            out["go"] = ev._go
        return out

    # ---- http (used by the built-in server and by WSGI)
    def _session_from(self, cookie):
        try:
            c = SimpleCookie()
            c.load(cookie or "")
            m = c.get("apks_sid")
            return self._sessions.get(m.value) if m else None
        except Exception:
            return None

    def _new_session(self):
        with self._lock:
            sid = secrets.token_urlsafe(32)
            s = self._sessions[sid] = Session(self, sid)
            while len(self._sessions) > _MAX_SESSIONS:
                self._sessions.popitem(last=False)
            return s

    def _favicon(self):
        if not self.icon:
            return ""
        try:
            return f'<link rel="icon" href="{core.data_uri(self.icon)}">'
        except (OSError, ValueError):
            return ""

    def _style_text(self):
        parts = [_BASE]
        if self.style is not None:
            parts.append(str(self.style))
        for name, cls in list(_COMPONENTS.items()):
            if cls.style is not None:
                parts.append(str(scope_css(cls.style, f'[data-comp="{name}"]')))
        return "\n".join(parts).replace("</", "<\\/")

    def dispatch(self, method, target, headers, body=b""):
        """Handle one request. Returns (status, headers, body). Used by the server and by WSGI."""
        u = urlsplit(target)
        host = headers.get("host", "")
        if self._hosts is not None and host not in self._hosts:
            return _resp(403, b"forbidden")
        sess = self._session_from(headers.get("cookie", ""))
        if method == "GET":
            if u.path == "/favicon.ico":
                return _resp(204)
            if u.path != "/":
                return _resp(404, b"not found")
            if sess is None and self.private and not _eq(parse_qs(u.query).get("t", [""])[0], self.launch_token):
                return _resp(403, b"forbidden")
            new = sess is None
            if new:
                sess = self._new_session()
            with sess.lock:
                html, title = self._render_page(sess, "/")
            style = self._style_text()
            doc = ('<!doctype html><html lang="en"><head><meta charset="utf-8">'
                   '<meta name="viewport" content="width=device-width,initial-scale=1">'
                   f'<meta name="apks-t" content="{esc(sess.csrf)}"><title>{esc(title)}</title>{self._favicon()}'
                   f'<style>{style}</style></head><body><div id="app">{html}</div><script>{_CLIENT}</script></body></html>')
            csp = (f"default-src 'none'; script-src 'sha256-{_CLIENT_HASH}'; style-src 'sha256-{_sha(style)}'; "
                   "style-src-attr 'unsafe-inline'; img-src 'self' data: https:; font-src 'self' data:; "
                   "connect-src 'self'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'")
            extra = [("Content-Security-Policy", csp)]
            if new:
                extra.append(("Set-Cookie", f"apks_sid={sess.sid}; Path=/; HttpOnly; SameSite=Strict"
                              + ("; Secure" if self.secure_cookie else "")))
            return _resp(200, doc.encode("utf-8"), "text/html; charset=utf-8", extra)
        if method == "POST" and u.path == "/e":
            try:
                n = int(headers.get("content-length") or 0)
            except ValueError:
                n = -1
            origin = headers.get("origin")
            if (sess is None or not _eq(headers.get("x-token", ""), sess.csrf)
                    or (origin and urlsplit(origin).netloc != host)):
                return _resp(403, b"forbidden")
            if not 0 < n <= _limit(headers) or len(body) != n:
                return _resp(413, b"too large")
            try:
                with sess.lock:
                    out = self._handle(sess, json.loads(body))
            except Exception:
                if self.debug:
                    traceback.print_exc()
                return _resp(400, b"bad request")
            return _resp(200, json.dumps(out).encode("utf-8"), "application/json")
        return _resp(405, b"method not allowed")

    @property
    def wsgi(self):
        """A WSGI application: gunicorn module:app.wsgi  (keep one worker, sessions live in memory)."""
        from http import HTTPStatus

        def application(environ, start_response):
            try:
                n = int(environ.get("CONTENT_LENGTH") or 0)
            except ValueError:
                n = 0
            headers = {k[5:].replace("_", "-").lower(): v for k, v in environ.items() if k.startswith("HTTP_")}
            body = environ["wsgi.input"].read(n) if 0 < n <= _limit(headers) else b""
            headers["content-length"] = str(n)
            target = environ.get("PATH_INFO", "/") + ("?" + environ["QUERY_STRING"] if environ.get("QUERY_STRING") else "")
            status, hdrs, out = self.dispatch(environ["REQUEST_METHOD"], target, headers, body)
            start_response(f"{status} {HTTPStatus(status).phrase}", hdrs + [("Content-Length", str(len(out)))])
            return [out]
        return application

    # ---- running
    def start(self, host="127.0.0.1", port=0):
        """Start the server in the background. Returns the address to open."""
        app = self

        class H(BaseHTTPRequestHandler):
            def version_string(self):
                return "apks"

            def log_message(self, *a):
                pass

            def _go(self, method):
                try:
                    n = int(self.headers.get("Content-Length") or 0)
                except ValueError:
                    n = -1
                headers = {k.lower(): v for k, v in self.headers.items()}
                body = self.rfile.read(n) if method == "POST" and 0 < n <= _limit(headers) else b""
                status, hdrs, out = app.dispatch(method, self.path, headers, body)
                self.send_response(status)
                for k, v in hdrs:
                    self.send_header(k, v)
                self.send_header("Content-Length", str(len(out)))
                self.end_headers()
                if method != "HEAD":
                    self.wfile.write(out)

            def do_GET(self):
                self._go("GET")

            def do_POST(self):
                self._go("POST")

        self.server = ThreadingHTTPServer((host, port), H)
        self.port = self.server.server_address[1]
        loop = host in ("127.0.0.1", "localhost", "::1")
        self._hosts = {f"127.0.0.1:{self.port}", f"localhost:{self.port}"} if loop else None
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        return f"http://127.0.0.1:{self.port}/" + (f"?t={self.launch_token}" if self.private else "")

    def stop(self):
        if self.server:
            self.server.shutdown()
            self.server.server_close()
            self.server = None

    def run(self, host="127.0.0.1", port=0, window=None, open_browser=True, private=None):
        """Open the app. Native window if pywebview is installed (Windows, Mac, Linux), else your browser.
        host="0.0.0.0" lets other devices on your network open it (then no launch token is needed)."""
        if os.environ.get("APKS_MODE"):  # preview, build and wsgi modes never start a server
            return self
        o = _targets.OVERRIDES
        host, port = o.get("host", host), o.get("port", port)
        window, open_browser = o.get("window", window), o.get("open_browser", open_browser)
        private = o.get("private", private)
        loop = host in ("127.0.0.1", "localhost", "::1")
        self.private = loop if private is None else bool(private)
        url = self.start(host, port)
        self.started = True
        print("apks_pytoon app is running. Open this address if no window appears:\n ", url, flush=True)
        if not loop and not self.private:
            print("  WARNING: everyone who can reach this computer on the network can open the app.")
        webview = None
        if (_targets.platform_name() != "android") if window is None else window:
            try:
                import webview
            except ImportError:
                webview = None
        try:
            if webview:
                try:
                    webview.create_window(self.title, url, width=420, height=760)
                    webview.start()
                except Exception:          # e.g. WebView2 or .NET missing
                    traceback.print_exc()
                    webview = None
            if not webview:
                if open_browser:
                    try:
                        webbrowser.open(url)
                    except Exception:
                        pass
                threading.Event().wait()
        except KeyboardInterrupt:
            pass
        finally:
            self.stop()
        return self
