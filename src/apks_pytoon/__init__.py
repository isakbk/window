"""apks_pytoon - write HTML, CSS and JS as Python functions (JSX-style). Secure by default, no dependencies."""
from .core import *  # noqa: F401,F403
from .core import __all__ as _core_all
from .script import JS, Code, js, script, unsafe_js
from .style import CSS, css, cssvar, media, rule, style, theme, unsafe_css
from .terminal import show, terminal
from .runtime import App, Component, Event
from ._targets import platform_name

__version__ = "0.4.1"
__all__ = list(_core_all) + ["JS", "Code", "js", "script", "unsafe_js",
                             "CSS", "css", "cssvar", "media", "rule", "style", "theme", "unsafe_css", "show", "terminal",
                             "App", "Component", "Event", "platform_name"]
