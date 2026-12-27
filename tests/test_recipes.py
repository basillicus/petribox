"""Recipe loading, overrides and the assembled provisioning script."""

import pytest

from petribox import recipes


def _write(root, name, toml, provision=None):
    d = root / "petribox" / "recipes" / name
    d.mkdir(parents=True)
    (d / "recipe.toml").write_text(toml)
    if provision is not None:
        (d / "provision.sh").write_text(provision)
    return d


def test_builtin_recipes_load():
    names = {r.name for r in recipes.all_recipes()}
    assert {"rocky", "debian", "arch"} <= names
    for r in recipes.all_recipes():
        assert r.image and r.base == "pb-" + r.name


def test_user_recipe_overrides_builtin(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    _write(tmp_path, "rocky", 'image = "images:rockylinux/10"\ncpus = 8\n', "echo mine\n")
    r = recipes.find("rocky")
    assert (r.image, r.cpus, r.vm) == ("images:rockylinux/10", 8, True)
    script = r.script()
    assert script.index("PB_USER") < script.index("echo mine")  # _common.sh first


def test_unknown_key_is_rejected(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    _write(tmp_path, "bad", 'image = "x"\nram = 4096\n')
    with pytest.raises(recipes.RecipeError, match="ram"):
        recipes.find("bad")


def test_missing_recipe(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    with pytest.raises(recipes.RecipeError):
        recipes.find("nope")


def test_extras_resolve_with_dependencies_first():
    names = [e.name for e, _ in recipes.resolve_extras(["codex", "ssh", "node"])]
    assert names == ["mise", "node", "codex", "ssh"]


def test_extras_detect_loops(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    d = tmp_path / "petribox" / "extras"
    d.mkdir(parents=True)
    (d / "a.sh").write_text("# needs: b\n")
    (d / "b.sh").write_text("# needs: a\n")
    with pytest.raises(recipes.RecipeError, match="loop"):
        recipes.resolve_extras(["a"])


def test_every_builtin_extra_has_a_description_and_known_needs():
    extras = recipes.all_extras()
    for e in extras.values():
        assert e.description, e.name
        assert set(e.needs) <= set(extras), e.name


def test_saved_recipe_loads_back(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    r = recipes.Recipe(name="debian-13", dir=tmp_path, image="images:debian/13", vm=False,
                       description='Debian "quick"', extras=["ssh", "node"])
    recipes.save(r)
    back = recipes.find("debian-13")
    assert (back.image, back.vm, back.extras, back.description) == \
        ("images:debian/13", False, ["ssh", "node"], 'Debian "quick"')
    assert "== extra: mise" in back.script()


def test_extras_take_a_pinned_version():
    resolved = [(e.name, v) for e, v in recipes.resolve_extras(["codex@0.164.0", "node@24.22.1"])]
    assert resolved == [("mise", ""), ("node", "24.22.1"), ("codex", "0.164.0")]
    script = recipes.provision_script(["node@24.22.1"])
    assert "VERSION=24.22.1" in script and "== extra: node@24.22.1" in script


def test_extras_that_cannot_be_pinned_say_so():
    with pytest.raises(recipes.RecipeError, match="cannot be pinned"):
        recipes.resolve_extras(["ssh@9.9"])
    with pytest.raises(recipes.RecipeError, match="pinned twice"):
        recipes.resolve_extras(["node@22", "node@24"])


def test_adding_an_extra_again_updates_it():
    """An "already installed? skip" check would also ignore a pin. mise, which
    other extras need, keeps what is there, but only without a pin."""
    extras = recipes.all_extras()
    for name in ("claude-code", "opencode", "uv"):
        assert "command -v" not in extras[name].path.read_text(), name
    assert "[ -z '$VERSION' ] && command -v mise" in extras["mise"].path.read_text()
