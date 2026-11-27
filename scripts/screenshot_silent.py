#!/usr/bin/env python3
"""Silent full-screen screenshot on GNOME Wayland.

`gnome-screenshot` calls the Shell screenshot method with `flash=true`, which
plays the white shutter animation. This calls the same method with
`flash=false`. The Shell only allows that call from a process owning the
`org.gnome.Screenshot` bus name, so this short-lived process requests the name
for the duration of the call. It uses compositor-native capture, so native
Wayland windows are included; X11 root grabbers see only XWayland clients.

    screenshot_silent.py OUT.png

Exit status is non-zero when the Shell call is unavailable.
"""
import os
import sys

from gi.repository import Gio, GLib


def main(argv):
    if len(argv) != 2:
        sys.exit("usage: screenshot_silent.py OUT.png")
    out = os.path.abspath(argv[1])
    os.makedirs(os.path.dirname(out), exist_ok=True)
    try:
        conn = Gio.bus_get_sync(Gio.BusType.SESSION, None)
    except GLib.Error as e:
        sys.exit(f"no session bus: {e.message}")

    loop = GLib.MainLoop()
    state = {"owned": False}

    def acquired(_connection, _name):
        state["owned"] = True
        loop.quit()

    Gio.bus_own_name_on_connection(
        conn, "org.gnome.Screenshot", Gio.BusNameOwnerFlags.NONE,
        acquired, None)
    GLib.timeout_add(1500, loop.quit)
    loop.run()

    try:
        res = conn.call_sync(
            "org.gnome.Shell.Screenshot", "/org/gnome/Shell/Screenshot",
            "org.gnome.Shell.Screenshot", "Screenshot",
            GLib.Variant("(bbs)", (False, False, out)),
            GLib.VariantType("(bs)"), 0, -1, None)
    except GLib.Error as e:
        sys.exit(f"silent screenshot failed: {e.message}")
    ok, used = res.unpack()
    if not ok:
        sys.exit("silent screenshot failed")
    if used != out:
        os.replace(used, out)


if __name__ == "__main__":
    main(sys.argv)
