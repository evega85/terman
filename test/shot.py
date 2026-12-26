#!/usr/bin/python3
"""hidden-shot FILE.png: picture of the hidden desktop. Works only inside hidden-test, so it can never catch the real screen."""
import os, sys, threading
import dbus
from PIL import Image

if len(sys.argv) != 2 or not os.environ.get("HIDDEN_TEST") or \
        os.environ.get("XDG_RUNTIME_DIR") != os.environ["HIDDEN_TEST"] + "/run":
    sys.exit("hidden-shot: use it inside hidden-test, with one file name")
r, w = os.pipe()
data = bytearray()
def read():
    with os.fdopen(r, "rb") as f:
        data.extend(f.read())
t = threading.Thread(target=read); t.start()
try:
    kwin = dbus.Interface(dbus.SessionBus().get_object("org.kde.KWin", "/org/kde/KWin/ScreenShot2"), "org.kde.KWin.ScreenShot2")
    info = kwin.CaptureWorkspace(dbus.Dictionary({"include-cursor": True}, signature="sv"), dbus.types.UnixFd(w), timeout=15)
finally:
    os.close(w)
t.join(15)
size = (int(info["width"]), int(info["height"]))
Image.frombuffer("RGB", size, bytes(data), "raw", "BGRX", int(info["stride"]), 1).save(sys.argv[1], "PNG")
