"""JavaScript as Python functions. Values are JSON-escaped; nothing is ever eval'd."""
import re

from ._safe import URL_ATTRS, bad_attr_name, js_str, safe_url
from .core import Node


class Code(str):
    """JavaScript text built by this library. Only Code is accepted by script()."""


unsafe_js = Code  # explicit opt-out: your own trusted JavaScript text


def _join(parts):
    for part in parts:
        if not isinstance(part, Code):
            raise TypeError("expected JS.*(...) actions. For your own trusted code use unsafe_js('...')")
    return "".join(parts)


def _each(sel, body):
    return Code(f"document.querySelectorAll({js_str(sel)}).forEach(e=>{{{body}}});")


class JS:
    """Safe actions: JS.on("#btn", "click", JS.text("#out", "Hello"))"""

    @staticmethod
    def text(sel, value):
        return _each(sel, f"e.textContent={js_str(value)}")

    @staticmethod
    def value(sel, value):
        return _each(sel, f"e.value={js_str(value)}")

    @staticmethod
    def add_class(sel, name):
        return _each(sel, f"e.classList.add({js_str(name)})")

    @staticmethod
    def remove_class(sel, name):
        return _each(sel, f"e.classList.remove({js_str(name)})")

    @staticmethod
    def toggle_class(sel, name):
        return _each(sel, f"e.classList.toggle({js_str(name)})")

    @staticmethod
    def show(sel):
        return _each(sel, "e.hidden=false")

    @staticmethod
    def hide(sel):
        return _each(sel, "e.hidden=true")

    @staticmethod
    def toggle(sel):
        return _each(sel, "e.hidden=!e.hidden")

    @staticmethod
    def focus(sel):
        return _each(sel, "e.focus()")

    @staticmethod
    def scroll_to(sel):
        return _each(sel, 'e.scrollIntoView({behavior:"smooth"})')

    @staticmethod
    def set_attr(sel, name, value):
        n = str(name).lower()
        if bad_attr_name(n):
            raise ValueError(f"attribute not allowed: {name!r}")
        if n in URL_ATTRS and not safe_url(value):
            raise ValueError(f"unsafe URL in {name}")
        return _each(sel, f"e.setAttribute({js_str(n)},{js_str(value)})")

    @staticmethod
    def prevent():
        return Code("ev.preventDefault();")

    @staticmethod
    def alert(message):
        return Code(f"alert({js_str(message)});")

    @staticmethod
    def log(message):
        return Code(f"console.log({js_str(message)});")

    @staticmethod
    def goto(url):
        if not safe_url(url):
            raise ValueError("unsafe URL")
        return Code(f"location.href={js_str(url)};")

    @staticmethod
    def copy(text):
        return Code(f"navigator.clipboard&&navigator.clipboard.writeText({js_str(text)});")

    @staticmethod
    def on(sel, event, *actions):
        if not re.match(r"^[a-z]+$", str(event)):
            raise ValueError(f"bad event name: {event!r}")
        return Code(f"document.querySelectorAll({js_str(sel)}).forEach(t=>t.addEventListener("
                    f"{js_str(event)},ev=>{{{_join(actions)}}}));")

    @staticmethod
    def ready(*actions):
        return Code('(f=>document.readyState==="loading"?document.addEventListener("DOMContentLoaded",f):f())'
                    "(()=>{" + _join(actions) + "});")


def js(*actions):
    """js(JS.on(...), JS.text(...)) -> code that runs when the page is ready."""
    return JS.ready(*actions)


def script(*codes, **attrs):
    """<script> tag. script(js(...)) for inline code, or script(src="app.js")."""
    if codes and "src" in attrs:
        raise ValueError("script() takes code or src=, not both")
    _join(codes)
    return Node("script", ["\n".join(codes)] if codes else [], attrs, _ok=True)
