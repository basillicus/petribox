"""A screen of its own for a dish's graphical apps.

X11 lets every program on a screen see and control the others. So for a dish
you do not trust, its apps get a separate X server that shows as one window on
the desktop: Xephyr, or Xwayland where there is no Xephyr. It has its own
cookie, and the apps in it cannot reach the real screen.
"""

from __future__ import annotations

import os
import secrets as random
import shutil
import subprocess
import tempfile
from contextlib import contextmanager
from pathlib import Path

SIZE = "1280x800"


class ScreenError(RuntimeError):
    """The separate screen could not be opened."""


def server(title: str) -> list[str]:
    if shutil.which("Xephyr"):
        return ["Xephyr", "-screen", SIZE, "-resizeable", "-title", title, "-no-host-grab"]
    if os.environ.get("WAYLAND_DISPLAY") and shutil.which("Xwayland"):
        return ["Xwayland", "-geometry", SIZE, "-decorate"]
    raise ScreenError("--isolated needs Xephyr. Install it: the package is xserver-xephyr (Debian, Ubuntu), "
                      "xorg-x11-server-Xephyr (Fedora) or xorg-server-xephyr (Arch)")


def free_display() -> int:
    """A display number nobody uses. Never leave the choice to the X server
    (`-displayfd` alone): it starts at 0 without looking at lock files, and can
    remove the socket of the desktop's own display."""
    listening = Path("/proc/net/unix").read_text()

    def used(n: int) -> bool:
        path = f"/tmp/.X11-unix/X{n}"
        return os.path.lexists(path) or os.path.lexists(f"/tmp/.X{n}-lock") or f"{path}\n" in listening

    free = [n for n in range(50, 1000) if not used(n)]
    if not free:
        raise ScreenError("no free X display between :50 and :999")
    return random.choice(free)  # not the first: two screens can open at once


@contextmanager
def isolated(title: str):
    """Open the screen; yields the environment for programs that should use it."""
    if not shutil.which("xauth"):
        raise ScreenError("--isolated needs xauth on this computer (package xauth or xorg-xauth)")
    command = server(title)
    with tempfile.TemporaryDirectory(prefix="petribox-screen-") as tmp:
        auth, log = Path(tmp) / "auth", Path(tmp) / "log"
        cookie = random.token_hex(16)

        def allow(display: str) -> None:
            subprocess.run(["xauth", "-q", "-f", str(auth)], check=True, capture_output=True, text=True,
                           input=f"add {display} . {cookie}\n")  # stdin: a cookie does not belong on argv

        display = f":{free_display()}"
        allow(display)
        read_end, write_end = os.pipe()
        with log.open("w") as out:
            proc = subprocess.Popen([command[0], display, *command[1:], "-auth", str(auth), "-nolisten", "tcp",
                                     "-displayfd", str(write_end)],
                                    pass_fds=[write_end], stdout=out, stderr=out, stdin=subprocess.DEVNULL)
        os.close(write_end)
        with os.fdopen(read_end) as pipe:
            ready = pipe.readline().strip()  # its number once it is up; empty if it gave up
        try:
            if not ready:
                lines = log.read_text().strip().splitlines()
                raise ScreenError(f"{command[0]} did not start: {lines[-1] if lines else 'no output'}")
            env = {k: v for k, v in os.environ.items() if k != "WAYLAND_DISPLAY"}
            yield {**env, "DISPLAY": display, "XAUTHORITY": str(auth)}
        finally:
            proc.terminate()
            proc.wait()
