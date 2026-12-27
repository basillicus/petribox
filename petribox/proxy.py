"""
The optional key proxy: dishes use a model endpoint without holding its key.

An agent can read whatever is inside its dish, so the only key it cannot leak
is one that is not there. Caddy runs on the host, listens on the address the
dishes already know the host by (the Incus bridge), and adds the real key to
each request on its way to the endpoint:

    dish --(placeholder key)--> Caddy on the host --(real key)--> endpoint

The key comes from a command (`secret-tool lookup ...`) each time Caddy
starts, and reaches it through its environment: never argv, never a file.
Settings live in $XDG_CONFIG_HOME/petribox/proxy.toml, written by
`petribox proxy setup`; the hand-written config.toml is left alone.
"""

from __future__ import annotations

import ipaddress
import json
import os
import re
import shutil
import socket
import subprocess
import tempfile
import tomllib
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlsplit

from . import incus, secrets

PLACEHOLDER = "added-by-petribox-proxy"  # what dishes send instead of a key
HEALTH = "/petribox-health"
PORT = 4180
KEY_ENV = "PETRIBOX_PROXY_KEY"
# API style -> (header the endpoint reads the key from, its value, variables for the dish)
APIS = {
    "openai": ("Authorization", "Bearer {env.%s}" % KEY_ENV, "OPENAI_BASE_URL", "OPENAI_API_KEY"),
    "anthropic": ("X-Api-Key", "{env.%s}" % KEY_ENV, "ANTHROPIC_BASE_URL", "ANTHROPIC_API_KEY"),
}


class ProxyError(RuntimeError):
    """The proxy could not be set up, started or stopped."""


@dataclass
class Settings:
    url: str
    key_cmd: str
    api: str = "openai"
    port: int = PORT
    enabled: bool = True
    header: str = ""  # an endpoint's own key header; blank: the usual one for `api`


# ---------------------------------------------------------------------------
# Settings
# ---------------------------------------------------------------------------
def settings_path() -> Path:
    return secrets.user_config_path().with_name("proxy.toml")


def check_url(url: str, api: str) -> str:
    """The endpoint's base URL, tidied. Strict, as it ends up in a Caddyfile."""
    url = url.strip().rstrip("/")
    try:
        parts = urlsplit(url)
        parts.port  # noqa: B018  (raises on a bad port)
    except ValueError as exc:
        raise ProxyError(f"not a usable address: {url} ({exc})") from exc
    if (parts.scheme not in ("http", "https") or parts.query or parts.fragment
            or not re.fullmatch(r"[A-Za-z0-9.-]+(:\d+)?", parts.netloc)
            or not re.fullmatch(r"(/[A-Za-z0-9._~-]+)*", parts.path)):
        raise ProxyError(f"not a usable address: {url} (expected something like https://llm.example.org/v1)")
    if parts.scheme == "http" and parts.hostname not in ("localhost", "127.0.0.1"):
        raise ProxyError(f"{url} would send your key unencrypted; use https")
    # Anthropic clients add /v1 themselves.
    return url.removesuffix("/v1") if api == "anthropic" else url


def check_header(name: str, api: str) -> str:
    """Blank for the API's usual header, else the endpoint's own."""
    name = name.strip()
    if not re.fullmatch(r"[A-Za-z0-9-]*", name):
        raise ProxyError(f"not a header name: {name}")
    return "" if name.lower() == APIS[api][0].lower() else name


def load() -> Settings | None:
    path = settings_path()
    if not path.exists():
        return None
    try:
        data = tomllib.loads(path.read_text())
        s = Settings(**data)
    except (tomllib.TOMLDecodeError, TypeError) as exc:
        raise ProxyError(f"{path}: {exc}; run petribox proxy setup again") from exc
    if s.api not in APIS:
        raise ProxyError(f"{path}: api must be one of {', '.join(APIS)}")
    s.url, s.header = check_url(s.url, s.api), check_header(s.header, s.api)
    return s


def save(s: Settings) -> None:
    path = settings_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    lines = ["# Written by `petribox proxy`. The key itself is never stored here."]
    lines += [f"{k} = {json.dumps(v, ensure_ascii=False)}" for k, v in vars(s).items()]
    path.write_text("\n".join(lines) + "\n")


# ---------------------------------------------------------------------------
# Addresses
# ---------------------------------------------------------------------------
def bridge() -> ipaddress.IPv4Interface:
    """The host's address on the network the dishes are on."""
    name = incus.run("profile", "device", "get", "default", "eth0", "network",
                     check=False).stdout.strip() or "incusbr0"
    value = incus.run("network", "get", name, "ipv4.address").stdout.strip()
    try:
        return ipaddress.IPv4Interface(value)
    except ValueError as exc:
        raise ProxyError(f"the Incus network {name} has no IPv4 address") from exc


def dish_env(s: Settings) -> dict[str, str]:
    """What a dish needs to use the proxy: its address and a placeholder key."""
    _, _, url_var, key_var = APIS[s.api]
    return {url_var: f"http://{bridge().ip}:{s.port}{urlsplit(s.url).path}", key_var: PLACEHOLDER}


# ---------------------------------------------------------------------------
# Caddy
# ---------------------------------------------------------------------------
def run_dir() -> Path:
    base = os.environ.get("XDG_RUNTIME_DIR")
    path = Path(base) / "petribox" if base else Path(tempfile.gettempdir()) / f"petribox-{os.getuid()}"
    path.mkdir(mode=0o700, exist_ok=True)
    if path.stat().st_uid != os.getuid():
        raise ProxyError(f"{path} belongs to someone else")
    return path


def caddyfile(s: Settings, net: ipaddress.IPv4Interface, admin: Path) -> str:
    parts = urlsplit(s.url)
    header, value, *_ = APIS[s.api]
    rule = f'header_up {header} "{value}"'
    if s.header:  # the bare key in the endpoint's own header, and no placeholder
        rule = f'header_up -{header}\n\t\t\theader_up {s.header} "{{env.{KEY_ENV}}}"'
    allowed = f"path {parts.path} {parts.path}/*" if parts.path else "path /*"
    return f"""{{
	admin unix/{admin}
	auto_https off
}}
http://:{s.port} {{
	bind {net.ip}
	# Only the dishes and this computer, even if the network routes others here.
	@outside not remote_ip {net.network}
	respond @outside 403
	respond {HEALTH} ok 200
	@api {allowed}
	handle @api {{
		reverse_proxy {parts.scheme}://{parts.netloc} {{
			header_up Host {parts.netloc}
			{rule}
		}}
	}}
	respond 403
}}
"""


def is_running() -> bool:
    with socket.socket(socket.AF_UNIX) as sock:
        try:
            sock.connect(str(run_dir() / "caddy.sock"))
            return True
        except OSError:
            return False


def start(s: Settings) -> None:
    if not shutil.which("caddy"):
        raise ProxyError("the proxy needs Caddy, a small web server. Install the 'caddy' package "
                         "(https://caddyserver.com/docs/install), then: petribox proxy on")
    key = secrets.run_source(s.key_cmd)
    if not key.isprintable():
        raise ProxyError("the key command printed more than one line")
    net, folder = bridge(), run_dir()
    stop()
    (folder / "caddy.sock").unlink(missing_ok=True)
    config, log = folder / "Caddyfile", folder / "caddy.log"
    config.write_text(caddyfile(s, net, folder / "caddy.sock"))
    # `caddy start` returns once it is serving. Its output goes to a file: the
    # background process keeps it open, so a pipe would never end.
    # XDG_CONFIG_HOME: where Caddy autosaves its config; not over the user's own.
    # (`persist_config off` would do, but Ubuntu 24.04's Caddy 2.6 lacks it.)
    with log.open("w") as out:
        proc = subprocess.run(["caddy", "start", "--config", str(config), "--adapter", "caddyfile"],
                              env={**os.environ, KEY_ENV: key, "XDG_CONFIG_HOME": str(folder)}, stdin=subprocess.DEVNULL,
                              stdout=out, stderr=out)
    if proc.returncode != 0:
        lines = log.read_text().strip().splitlines()
        raise ProxyError(f"Caddy did not start: {lines[-1] if lines else 'no output'} (log: {log})")


def stop() -> bool:
    """True if it was running."""
    if not is_running():
        return False
    proc = subprocess.run(["caddy", "stop", "--address", f"unix/{run_dir() / 'caddy.sock'}"],
                          capture_output=True, text=True)
    if proc.returncode != 0:
        raise ProxyError(f"Caddy did not stop: {proc.stderr.strip()}")
    return True


def ensure_running() -> Settings | None:
    """The settings if the proxy is on, started if needed (after a reboot)."""
    s = load()
    if not s or not s.enabled:
        return None
    if not is_running():
        start(s)
    return s


def reachable_from(name: str, s: Settings) -> bool:
    return incus.run("exec", name, "--", "curl", "-fsS", "--noproxy", "*", "-o", "/dev/null", "--max-time", "5",
                     f"http://{bridge().ip}:{s.port}{HEALTH}", check=False).returncode == 0
