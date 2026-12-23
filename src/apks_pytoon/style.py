"""CSS as Python functions: rule(), media(), css(), style()."""
import re
import types

from ._safe import css_decls
from .core import Node


class CSS(str):
    """CSS text made by css()/rule()/media(). Only CSS is accepted by style()."""

    src = None  # how it was built (lets component styles be scoped)


unsafe_css = CSS  # explicit opt-out: your own trusted CSS text
_AT = re.compile(r"^@(media|supports|keyframes) [\w\s:\-(),.%]+$")


def _sel(selector):
    sel = str(selector).strip()
    if not sel or re.search(r"[{}<>;\\@]", sel):
        raise ValueError(f"bad css selector: {selector!r}")
    return sel


def _rules(rules):
    out = []
    for sel, body in rules.items():
        sel = str(sel).strip()
        if sel.startswith("@"):
            if not _AT.match(sel):
                raise ValueError(f"css at-rule not allowed: {sel!r}")
            out.append(f"{sel}{{{_rules(body)}}}")
        else:
            out.append(f"{_sel(sel)}{{{css_decls(body)}}}")
    return "\n".join(out)


_STATES = {"hover": ":hover", "focus": ":focus", "active": ":active", "disabled": ":disabled", "visited": ":visited",
           "first": ":first-child", "last": ":last-child", "before": "::before", "after": "::after"}
_SCREENS = {"mobile": "(max-width: 600px)", "tablet": "(max-width: 900px)", "desktop": "(min-width: 901px)",
            "dark": "(prefers-color-scheme: dark)", "print": "print"}


def rule(selector, **props):
    """rule(".card", bg="white", pad=16, radius=12, shadow=True, hover=dict(bg="#eee"), mobile=dict(pad=8))

    Short names: bg pad m radius size w h maxw minh.  Numbers are px.  pad=(8, 16) is "8px 16px".
    True shortcuts: center bold italic underline flex grid hidden pointer round border shadow.
    None and False are skipped, so  bold=is_active  just works.
    States: hover focus active disabled first last before after.  Screens: mobile tablet desktop dark print."""
    sel = _sel(selector)
    own = {k: v for k, v in props.items() if k not in _STATES and k not in _SCREENS}
    parts = []
    decl = css_decls(own)
    if decl:
        parts.append(f"{sel}{{{decl}}}")
    for k, sub in props.items():
        if k in _STATES:
            full = ", ".join(p.strip() + _STATES[k] for p in sel.split(","))
            parts.append(f"{full}{{{css_decls(sub)}}}")
        elif k in _SCREENS:
            parts.append(f"@media {_SCREENS[k]}{{{sel}{{{css_decls(sub)}}}}}")
    c = CSS("\n".join(parts))
    c.src = ("rule", str(selector).strip(), dict(props))
    return c


def _flat_parts(parts):
    for part in parts:
        if part is None or part is False:
            continue  # so  dark_mode and rule(...)  works
        if isinstance(part, (list, tuple, types.GeneratorType)):
            yield from _flat_parts(part)
        else:
            yield part


def css(*parts):
    """css(rule(...), media(...), {...}) joins rules. Lists, loops, None and False are accepted:
    css(rule(".a", pad=4), [rule(f".m{i}", m=i * 4) for i in range(5)], dark and rule("body", bg="#111"))"""
    parts = list(_flat_parts(parts))
    out = []
    for part in parts:
        if isinstance(part, CSS):
            out.append(str(part))
        elif isinstance(part, dict):
            out.append(_rules(part))
        else:
            raise TypeError("css() takes rule(...), media(...) or a dict. For your own CSS text use unsafe_css('...')")
    c = CSS("\n".join(out))
    c.src = ("list", parts)
    return c


def theme(**values):
    """theme(brand="#1f6feb", gap=12)  ->  variables. Use them with cssvar("brand")."""
    return rule(":root", **{"--" + k.replace("_", "-"): v for k, v in values.items()})


def cssvar(name, fallback=None):
    """bg=cssvar("brand")  ->  var(--brand)"""
    if not re.fullmatch(r"[\w\-]{1,40}", str(name)):
        raise ValueError("variable name may use letters, digits, _ and - only")
    n = str(name).replace("_", "-")
    return f"var(--{n})" if fallback is None else f"var(--{n}, {fallback})"


def media(condition, *rules):
    """media("(max-width: 600px)", rule(".card", padding="8px"))"""
    head = f"@media {condition}"
    if not _AT.match(head):
        raise ValueError(f"bad media condition: {condition!r}")
    c = CSS(f"{head}{{{css(*rules)}}}")
    c.src = ("media", str(condition), rules)
    return c


def style(*parts, **attrs):
    """<style> tag. style(rule(...), rule(...)) or style(css(...)). Put it in page(head=[style(...)])."""
    body = css(*parts)
    return Node("style", [str(body)] if body else [], attrs, _ok=True)


# ---- scoping (used by Component.style)
def _prefix(selector, prefix):
    out = []
    for part in str(selector).split(","):
        part = part.strip()
        out.append(part if part.startswith((":root", "html", "body")) else f"{prefix} {part}")
    return ", ".join(out)


def _scoped_dict(d, prefix):
    out = {}
    for sel, body in d.items():
        sel = str(sel).strip()
        if sel.startswith("@keyframes"):
            out[sel] = body
        elif sel.startswith("@"):
            out[sel] = _scoped_dict(body, prefix)
        else:
            out[_prefix(sel, prefix)] = body
    return out


def scope_css(c, prefix):
    """Put `prefix` in front of every selector, e.g. '[data-comp="Card"]'. Used for component styles."""
    src = getattr(c, "src", None)
    if src is None:
        raise ValueError("this CSS was made with unsafe_css() and cannot be scoped: use rule(), media() or css()")
    sub = lambda p: scope_css(p, prefix) if isinstance(p, CSS) else css(_scoped_dict(p, prefix))
    if src[0] == "rule":
        return rule(_prefix(src[1], prefix), **src[2])
    if src[0] == "media":
        return media(src[1], *[sub(r) for r in src[2]])
    return css(*[sub(p) for p in src[1]])
