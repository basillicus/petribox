"""The key proxy: settings, the generated Caddyfile, and what dishes are given."""

import ipaddress
import types
from pathlib import Path

import pytest

from petribox import cli, incus, proxy, secrets

NET = ipaddress.IPv4Interface("10.0.0.1/24")


@pytest.fixture
def host(monkeypatch, tmp_path):
    """A host with a bridge, and a Caddy that only records what is asked of it."""
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config"))
    monkeypatch.setenv("XDG_RUNTIME_DIR", str(tmp_path))
    monkeypatch.setattr(proxy, "bridge", lambda: NET)
    state = types.SimpleNamespace(running=False, envs={}, starts=0)

    def start(s):
        state.running, state.starts = True, state.starts + 1

    def stop():
        state.running = False

    monkeypatch.setattr(proxy, "start", start)
    monkeypatch.setattr(proxy, "stop", stop)
    monkeypatch.setattr(proxy, "is_running", lambda: state.running)
    monkeypatch.setattr(proxy, "reachable_from", lambda name, s: True)
    monkeypatch.setattr(secrets, "read_env", lambda name, user: {"OTHER": "kept"})
    monkeypatch.setattr(secrets, "write_env", lambda name, user, env: state.envs.update({name: env}))
    monkeypatch.setattr(incus, "exists", lambda n: False)
    monkeypatch.setattr(incus, "has_snapshot", lambda n, s: True)
    monkeypatch.setattr(incus, "wait_for_agent", lambda n, timeout=300: None)
    monkeypatch.setattr(incus, "run", lambda *a, **k: types.SimpleNamespace(
        returncode=0, stdout="petri" if a[:2] == ("config", "get") else "", stderr=""))
    return state


SETUP = ["proxy", "setup", "--url", "https://llm.example.org/v1/", "--key-cmd", "printf real-key"]
NEW = ["new", "lab", "--from", "debian"]


def test_a_new_dish_gets_the_address_and_no_key(host):
    cli.main(SETUP)
    cli.main(NEW)
    assert host.envs["lab"] == {"OPENAI_BASE_URL": "http://10.0.0.1:4180/v1",
                                "OPENAI_API_KEY": proxy.PLACEHOLDER}
    assert "real-key" not in proxy.settings_path().read_text().replace("printf real-key", "")


def test_it_is_optional(host):
    cli.main(NEW)  # never set up
    cli.main(SETUP)
    cli.main([*NEW, "--no-proxy"])
    cli.main(["proxy", "off"])
    cli.main(NEW)
    assert host.envs == {} and not host.running
    cli.main(["proxy", "on"])
    cli.main(NEW)
    assert "lab" in host.envs


def test_it_comes_back_after_a_reboot(host):
    cli.main(SETUP)
    host.running = False
    cli.main(NEW)
    assert host.running and host.starts == 2


def test_a_key_handed_in_wins_over_the_proxy(host, monkeypatch):
    cli.main(SETUP)
    monkeypatch.setattr(secrets, "resolve", lambda key: "own")
    cli.main([*NEW, "--secret", "OPENAI_API_KEY"])
    assert host.envs["lab"] == {"OPENAI_API_KEY": "own"}
    cli.main([*NEW, "--secret", "GITHUB_TOKEN"])
    assert host.envs["lab"]["GITHUB_TOKEN"] == "own" and "OPENAI_BASE_URL" in host.envs["lab"]


def test_connect_keeps_the_other_secrets(host):
    cli.main(SETUP)
    cli.main(["proxy", "connect", "old"])
    assert host.envs["old"]["OTHER"] == "kept" and "OPENAI_BASE_URL" in host.envs["old"]


def test_a_failing_key_command_changes_nothing(host):
    with pytest.raises(SystemExit):
        cli.main([*SETUP[:-1], "false"])
    assert proxy.load() is None and not host.running


def test_the_caddyfile_names_the_key_but_does_not_contain_it():
    s = proxy.Settings("https://llm.example.org/v1", "printf real-key")
    text = proxy.caddyfile(s, NET, Path("/run/x.sock"))
    assert "bind 10.0.0.1" in text and "not remote_ip 10.0.0.0/24" in text
    assert "real-key" not in text and "{env.PETRIBOX_PROXY_KEY}" in text


@pytest.mark.parametrize("url", ["llm.example.org", "http://llm.example.org/v1", "https://a b/v1",
                                 "https://x/v1?k=1", "https://x/{env.HOME}", "https://u:p@x/v1", "https://x:bad"])
def test_unusable_addresses_are_refused(url):
    with pytest.raises(proxy.ProxyError):
        proxy.check_url(url, "openai")


def test_anthropic_clients_add_the_version_themselves():
    assert proxy.check_url("https://api.example.org/v1", "anthropic") == "https://api.example.org"


def test_an_endpoint_with_its_own_key_header(host):
    cli.main([*SETUP, "--header", "apikey"])
    text = proxy.caddyfile(proxy.load(), NET, Path("/run/x.sock"))
    assert 'header_up apikey "{env.PETRIBOX_PROXY_KEY}"' in text
    assert "header_up -Authorization" in text and "Bearer" not in text
    with pytest.raises(proxy.ProxyError):
        proxy.check_header("a b", "openai")
