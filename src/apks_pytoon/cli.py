"""The `apks` command. Files need NO imports: every apks_pytoon name is ready to use inside them.

    apks app.py                 phone-sized preview in the terminal
    apks run app.py             run the app (window or browser)
    apks new app.py             starter file (only tags)
    apks init myapp             starter project (pages, components, layout in separate files)
    apks build app.py           builds the program for THIS computer + writes folders for the targets the file imports
"""
import argparse
import ast
import os
import sys
import traceback

import apks_pytoon as _pkg
from . import _targets

_STARTER = '''\
# Run:  apks {name}        (no imports needed - every tag is ready to use)
header(h1("My First App"))

main(
    p("Hello World"),
    ul([li(item) for item in ["Milk", "Eggs", "Bread"]]),
    form(
        label("Your name", input_(type="text", placeholder="Type here")),
        label(input_(type="checkbox", checked=True), "Remember me"),
        button("Send", type="submit"),
    ),
    table(
        tr(th("Item"), th("Price")),
        tr(td("Milk"), td("$2")),
        tr(td("Eggs"), td("$3")),
    ),
    img(src="photo.png", alt="My photo"),
    video(src="movie.mp4"),
)

footer("Made with apks_pytoon")
'''

_PROJECT = {
    "app.py": '''\
# Run it:      apks run app.py      (opens a window or your browser)
# Preview it:  apks app.py          (a phone screen in the terminal)
# Build it:    add  import apks_pytoon.android  (or mac, windows, linux, web, everywhere)  then  apks build app.py
# No imports are needed: App, Component, div, css ... are ready to use in every file.

app = App("My App", state={"user": "friend"})
app.components_from("components")     # one file per component
app.pages_from("pages")               # one file per page: index.py is "/", about.py is "/about"
''',
    "components/counter.py": '''\
class Counter(Component):
    state = {"n": 0}                                  # every Counter has its own copy
    style = css(                                      # CSS lives next to the component and is scoped to it
        rule(".counter", bg="white", pad=14, radius=12, m=(12, 0), hover=dict(shadow=True)),
        rule(".counter p", size=22, m=(8, 0), mobile=dict(size=18)),
    )

    def add(self, ev):
        self.state["n"] += 1                          # only THIS counter is drawn again

    def render(self):
        return div(
            h3(self.props.get("label", "Counter")),
            p(f"Count: {self.state['n']}"),
            button("+1", on_click=self.add),
            cls="counter",
        )
''',
    "components/navbar.py": '''\
class Navbar(Component):
    def render(self):
        return nav(a("Home", to="/"), a("About", to="/about"))
''',
    "pages/_layout.py": '''\
def layout(content, s):                               # the frame around every page
    return div(Navbar(), content, footer("Made with apks_pytoon"))
''',
    "pages/index.py": '''\
title = "Home"


def hello(ev):
    name = ev.get("name") or "friend"                 # read the input that has id="name"
    ev.id("greeting").text(f"Hello {name}!")          # change the page directly, nothing is redrawn


def page(s):
    return main(
        h1("Home"),
        Counter(label="First"),
        Counter(label="Second"),                      # separate state, separate updates
        label("Your name", input_(id="name", placeholder="Type here")),
        button("Say hello", on_click=hello),
        p("", id="greeting"),
        a("About page", to="/about"),
    )
''',
    "pages/about.py": '''\
title = "About"


def page():
    return main(h1("About"), p("This page lives in its own file."), a("Back home", to="/"))
''',
}
_SHOWABLE = (_pkg.Node, _pkg.Document, list, tuple)
_TARGET_MODULES = ("android", "mac", "windows", "linux", "web", "ios", "desktop", "everywhere")


def _names():
    return {name: getattr(_pkg, name) for name in _pkg.__all__}


def _reset():
    """Forget targets and apps of an earlier run, so import apks_pytoon.android registers again."""
    _targets.TARGETS.clear()
    _targets.APPS.clear()
    _targets.OVERRIDES.clear()
    for n in _TARGET_MODULES:
        sys.modules.pop(f"apks_pytoon.{n}", None)
        if hasattr(_pkg, n):
            delattr(_pkg, n)


def _add_path(path):
    d = os.path.dirname(path)
    if d not in sys.path:
        sys.path.insert(0, d)


def run_file(path):
    """Run a file for the preview. Every top-level tag is collected, like HTML siblings.
    Returns the tags, a page(), or the App the file made."""
    path = os.path.abspath(path)
    with open(path, encoding="utf-8") as f:
        tree = ast.parse(f.read(), path)
    for i, node in enumerate(tree.body):
        if isinstance(node, ast.Expr) and not isinstance(node.value, ast.Constant):
            call = ast.Call(func=ast.Attribute(value=ast.Name(id="__apks_out__", ctx=ast.Load()),
                                               attr="append", ctx=ast.Load()),
                            args=[node.value], keywords=[])
            tree.body[i] = ast.copy_location(ast.Expr(value=call), node)
    ast.fix_missing_locations(tree)
    _reset()
    out = []
    g = _names()
    g.update({"__name__": "__main__", "__file__": path, "__apks_out__": out})
    _add_path(path)
    old = os.environ.get("APKS_MODE")
    os.environ["APKS_MODE"] = "preview"  # app.run() does nothing while previewing
    try:
        exec(compile(tree, path, "exec"), g)
    finally:
        if old is None:
            os.environ.pop("APKS_MODE", None)
        else:
            os.environ["APKS_MODE"] = old
    items = [x for x in out if isinstance(x, _SHOWABLE)]
    docs = [x for x in items if isinstance(x, _pkg.Document)]
    if docs:
        return docs[-1]
    if items:
        return items
    if _targets.APPS:
        return _targets.APPS[-1]
    for name in ("app", "screen", "ui"):
        if isinstance(g.get(name), _SHOWABLE):
            return g[name]
    raise SystemExit("Nothing to show. Write a tag such as  div(p('Hello'))  or create an  App  in the file.")


def run_file_as_main(path, **overrides):
    """Run a file like `python file.py`, with all names ready. If it makes an App but never runs it, run it."""
    path = os.path.abspath(path)
    _reset()
    _targets.OVERRIDES.update(overrides)
    g = _names()
    g.update({"__name__": "__main__", "__file__": path})
    _add_path(path)
    with open(path, encoding="utf-8") as f:
        code = compile(f.read(), path, "exec")
    exec(code, g)
    if _targets.APPS and not _targets.APPS[-1].started:
        _targets.APPS[-1].run()
    return g


def _write_files(root, files):
    for rel, text in files.items():
        p = os.path.join(root, rel)
        os.makedirs(os.path.dirname(p) or ".", exist_ok=True)
        with open(p, "w", encoding="utf-8", newline="\n") as f:
            f.write(text)


def _fail(msg, code=2):
    print(msg, file=sys.stderr)
    return code


def _preview(argv):
    ap = argparse.ArgumentParser(
        prog="apks", description="Preview an apks_pytoon file as a phone screen in the terminal.",
        epilog="Other commands:  apks run FILE | apks new FILE | apks init FOLDER | apks build FILE")
    ap.add_argument("file", help="python file written with tags or an App; no imports needed")
    ap.add_argument("--width", type=int, help="phone width in columns (default 40)")
    ap.add_argument("--page", metavar="/ROUTE", help="for an App: which page to draw (default /)")
    ap.add_argument("--html", metavar="OUT.html", help="also save the page as an HTML file (tag files only)")
    ap.add_argument("--browser", action="store_true", help="open the page in your web browser (tag files only)")
    ap.add_argument("--no-color", action="store_true")
    ap.add_argument("--version", action="version", version="apks_pytoon " + _pkg.__version__)
    a = ap.parse_args(argv)
    if not os.path.isfile(a.file):
        return _fail(f"file not found: {a.file}")
    try:
        result = run_file(a.file)
        _pkg.show(result, width=a.width, color=False if a.no_color else None, route=a.page)
    except SystemExit:
        raise
    except Exception:  # includes the security errors (for example javascript: links)
        traceback.print_exc()
        return 1
    if (a.html or a.browser) and hasattr(result, "_preview_tree"):
        return _fail("--html and --browser are for tag files. Use `apks run FILE` to open an App.")
    if a.html or a.browser:
        kids = result if isinstance(result, (list, tuple)) else [result]
        doc = result if isinstance(result, _pkg.Document) else _pkg.page(*kids, title=os.path.basename(a.file))
        if a.html:
            print("saved", doc.save(a.html))
        if a.browser:
            doc.browser()
    return 0


def _run(argv):
    ap = argparse.ArgumentParser(prog="apks run", description="Run an App (window if pywebview is installed, else browser).")
    ap.add_argument("file")
    ap.add_argument("--host", help="127.0.0.1 (default, private). 0.0.0.0 lets other devices on your network open it.")
    ap.add_argument("--port", type=int)
    ap.add_argument("--no-window", action="store_true", help="use the browser even if pywebview is installed")
    a = ap.parse_args(argv)
    if not os.path.isfile(a.file):
        return _fail(f"file not found: {a.file}")
    o = {}
    if a.host:
        o["host"] = a.host
    if a.port:
        o["port"] = a.port
    if a.no_window:
        o["window"] = False
    try:
        run_file_as_main(a.file, **o)
    except KeyboardInterrupt:
        pass
    except SystemExit:
        raise
    except Exception:
        traceback.print_exc()
        return 1
    return 0


def _build(argv):
    ap = argparse.ArgumentParser(prog="apks build", description="Write packaging folders for the platforms the file asks for.")
    ap.add_argument("file")
    ap.add_argument("--target", action="append", default=[], choices=list(_targets.ALL),
                    help="add a target (repeat it). Or put  import apks_pytoon.android  in the file.")
    ap.add_argument("--out", help="output folder (default: build/ next to the file)")
    ap.add_argument("--no-make", action="store_true", help="only write the folders, do not build the program")
    ap.add_argument("--name", help="app name (default: the title of the App)")
    ap.add_argument("--icon", metavar="LOGO.png", help="app logo (default: App(icon=...)). Use a square png")
    a = ap.parse_args(argv)
    if not os.path.isfile(a.file):
        return _fail(f"file not found: {a.file}")
    from .build import build
    try:
        made = build(a.file, a.target, a.out, make=not a.no_make, name=a.name, icon=a.icon)
    except SystemExit:
        raise
    except Exception:
        traceback.print_exc()
        return 1
    for t, root, files, built in made:
        print(f"{t:8} -> {root}\n         " + ", ".join(files))
        if built:
            print(f'         BUILT: "{built}"')
    if any(m[3] for m in made):
        print("\nYour program is ready (see BUILT above). Other platforms: a folder is written, build it on that system (README.txt).")
    else:
        print("\nFolders written. Open the README.txt in each one for the next command.")
    return 0


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    cmd = argv[0] if argv else ""
    if cmd == "new":
        name = argv[1] if len(argv) > 1 else "app.py"
        if os.path.exists(name):
            return _fail(f"{name} already exists")
        _write_files(".", {name: _STARTER.replace("{name}", name)})
        print(f"created {name}  ->  now run:  apks {name}")
        return 0
    if cmd == "init":
        name = argv[1] if len(argv) > 1 else "myapp"
        if os.path.exists(name):
            return _fail(f"{name} already exists")
        _write_files(name, _PROJECT)
        print(f"created folder {name}/\n  cd {name}\n  apks app.py        (preview in the terminal)\n  apks run app.py    (open the app)")
        return 0
    if cmd == "run":
        return _run(argv[1:])
    if cmd == "build":
        return _build(argv[1:])
    return _preview(argv)


if __name__ == "__main__":
    sys.exit(main())
