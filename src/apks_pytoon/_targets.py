"""Which platforms an app file asks for. Importing apks_pytoon.android (or mac, windows, linux, web) adds one."""
import os
import sys

TARGETS = []    # filled by importing apks_pytoon.android, .mac, ...
APPS = []       # every App created (the last one is used by the apks command)
OVERRIDES = {}  # run() options forced by a packaged app (host, port, window, ...)
ALL = ("android", "mac", "windows", "linux", "web", "ios")


def add(*names):
    for n in names:
        if n not in TARGETS:
            TARGETS.append(n)


def platform_name():
    """'android', 'mac', 'windows' or 'linux' - the device the code is running on."""
    if "ANDROID_ROOT" in os.environ and "ANDROID_DATA" in os.environ:
        return "android"
    p = sys.platform
    return "mac" if p == "darwin" else "windows" if p.startswith("win") else "linux"
