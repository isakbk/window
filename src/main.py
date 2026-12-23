import os, sys, traceback
# listed here so that the packaged program contains them
from apks_pytoon import android, windows, mac, linux, ios, web, desktop, everywhere

for _n in ("stdout", "stderr"):      # a windowed .exe has no console
    if getattr(sys, _n) is None:
        setattr(sys, _n, open(os.devnull, "w"))

here = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))
os.chdir(here)
sys.path.insert(0, here)
try:
    from apks_pytoon.cli import run_file_as_main
    run_file_as_main(os.path.join(here, "app.py"), window=True)
except Exception:
    where = os.path.dirname(sys.executable) if getattr(sys, "frozen", False) else here
    with open(os.path.join(where, "apks_error.log"), "w") as f:
        f.write(traceback.format_exc())
    raise
