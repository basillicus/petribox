# petribox guide

The details behind the [README](../README.md): every command and setting, the
images that need extra steps, and what to do when something fails.

- [Commands](#commands)
- [Recipes](#recipes) and [extras](#extras)
- [Kali](#kali-as-a-vm), [Omarchy](#omarchy-as-a-vm) and [images without an agent](#images-without-an-agent)
- [Other platforms](#other-platforms)
- [Secrets and dotfiles](#secrets-and-dotfiles)
- [Working with GitHub](#working-with-github)
- [Graphical apps](#graphical-apps)
- [The key proxy](#the-key-proxy), and [LiteLLM](#litellm-for-budgets-and-several-providers) if you need more
- [Everything else is Incus](#everything-else-is-incus)
- [When something fails](#when-something-fails)
- [Host setup notes](#host-setup-notes)
- [Tests](#tests)

## Commands

| Command | What it does |
|---|---|
| `petribox recipes` | List recipes and whether their base is built |
| `petribox extras` | List extras: ssh, mise, node, uv, podman and agent CLIs |
| `petribox export-recipe RECIPE --to vagrant\|lima [-o DIR] [--force]` | Write the recipe as a Vagrantfile + provision.sh, or a Lima template (`--force` overwrites existing files) |
| `petribox import-image DISK.qcow2 ALIAS [--description D]` | Turn a VM disk image into a local Incus image a recipe can use as `image = "ALIAS"` (see [Kali](#kali-as-a-vm)) |
| `petribox build RECIPE [--rebuild\|--resume] [--timeout S]` | Create `pb-RECIPE` from the image, run `_common.sh` + extras + `provision.sh` as root, stop it, snapshot `clean`. `--resume` runs the script again on the existing base (after a recipe change), `--rebuild` starts over; `--timeout` is how long to wait for the guest agent (default 300 s) |
| `petribox new` | Ask: recipe or image, resources, extras, secrets, dotfiles, shared folders; print the equivalent command; offer to save an image setup as a recipe |
| `petribox new NAME --from RECIPE [--ephemeral] [--extra X]... [--secret KEY]... [--share DIR[:ro]]... [--cpus N] [--memory 8GiB] [--no-dotfiles]` | `incus copy pb-RECIPE/clean NAME` (building the base first if needed), start, install extras, hand in secrets, apply dotfiles, mount folders |
| `petribox new NAME --image IMAGE [--container] [--disk 40GiB] [--user U] ...` | No recipe: launch the image and set up the user on the spot (slower per dish; use a recipe for anything you repeat) |
| `petribox add NAME EXTRA...` | Install extras into an existing dish (only that dish; for every future one, add them to the recipe and `build --resume`) |
| `petribox start NAME...` / `stop NAME... [--force]` / `delete NAME... [--yes]` | Wrappers that print the `incus` command they run: `incus start`; `incus stop --timeout 60`, then `--force` if the guest ignores it (an ephemeral dish is then deleted); `incus delete --force`, after a question |
| `petribox list [--bases]` | Your dishes with recipe, state, IPv4, CPUs, and memory and disk as used / limit (`--bases` adds the `pb-*` bases). Live view: `incus top` |
| `petribox shell NAME [--gui\|--isolated] [CMD...]` | Login shell (or one command) as the dish user; with `--gui`, its graphical apps open on your screen, with `--isolated` in a separate window (see [Graphical apps](#graphical-apps)) |
| `petribox mount NAME DIR [DEST] [--read-only] [--device D]` | Share a host directory, by default at `~user/<dir name>` (device name from the dir name unless `--device`); remove with `incus config device remove NAME <device>` |
| `petribox secret NAME` / `NAME KEY...` / `NAME --unset KEY` | List (masked), set or remove a dish's secrets |

## Recipes

A recipe is a directory with `recipe.toml` and an optional `provision.sh`:

```toml
# ~/.config/petribox/recipes/webshop/recipe.toml
description = "Rocky 9 with Node for the Webshop project"
image = "images:rockylinux/9"   # any Incus image, or a local alias
vm = true                       # false = system container
cpus = 2
memory = "4GiB"
disk = "20GiB"
user = "petri"                  # the dish user, created if missing
extras = ["ssh", "node"]        # see `petribox extras`
```

```bash
# ~/.config/petribox/recipes/webshop/provision.sh  (runs as root)
pkg_install nodejs npm
as_user 'npm config set prefix ~/.local'
```

`provision.sh` runs after the built-in [`_common.sh`](../petribox/recipes/_common.sh)
and the extras. `_common.sh` waits for the network, creates the user with
passwordless sudo, and provides `pkg_update`, `pkg_install` (dnf, apt,
pacman or zypper), `as_user` (a command, or a script on stdin) and
`add_to_rc` (a line at the top of the user's `.bashrc`, and in `.zshenv`, so
non-interactive commands see it too). Recipes in `~/.config/petribox/recipes/`
override built-ins of the same name.

### Extras

An extra is a shell script in [`petribox/recipes/_extras/`](../petribox/recipes/_extras)
that installs one thing, with the same helpers as `provision.sh`. Use them in
a recipe (`extras = [...]`, baked into the base) or for one dish
(`--extra NAME`, installed after the copy, or later with `petribox add`).
Recipe extras are installed once into the base, so every dish has them
at no cost; `--extra` and `add` install into that one dish each time. Add your own as
`~/.config/petribox/extras/NAME.sh`:

```bash
# description: what it installs (shown by `petribox extras`)
# needs: node          # extras to install first
as_user 'npm install -g some-agent && mise reshim'
```

Pin versions with `NAME@VERSION`, in a recipe or with `--extra`:
`extras = ["node@24.22.1", "codex@0.164.0", "uv@0.13.5"]`. The script gets
it as `$VERSION`; extras whose installer has no version option (`ssh`,
`podman`, `hermes`, `picoclaw`) refuse a pin rather than ignore it. Pinned
extras give the same tools on every build; the image itself and its
packages still move.

Without a pin you get the latest version at the time of the install (`node`:
the latest LTS). A base keeps what it was built with: update it with
`petribox build NAME --resume`, or one dish by adding the extra again
(`petribox add DISH codex`). `mise` is the exception: once installed, it only
changes when you give a version.

When a dish must be identical for everyone, share the built base instead:

```bash
incus publish pb-webshop/clean --alias webshop-2026-10   # you
incus image export webshop-2026-10 ./webshop             # a file to hand over
incus image import ./webshop.tar.gz --alias webshop      # them; recipe: image = "webshop"
```

The `ssh` extra authorises your `~/.ssh/id_ed25519.pub` (or ecdsa, rsa) for
the dish user, and `new` then prints the `ssh user@ip` line. The agent
extras (`claude-code`, `codex`, `opencode`, `pi`, `openclaw`, `hermes`,
`picoclaw`) run each project's own installer. They are tested to install and
start on Debian 13.

Built-in recipes: `rocky`, `debian`, `arch`, `kali` (VM, from Kali's own
QEMU image; see [Kali](#kali-as-a-vm)), `kali-container`, `omarchy`
(untested, see its `recipe.toml`).

Image quirks are handled when petribox can see them: an image whose metadata
says it needs Secure Boot off (Arch's VM image) gets `security.secureboot=false`,
and Arch's keyring is refreshed before the first install. Anything else an
image needs goes in the recipe's `config` table, e.g.
`config = { "security.secureboot" = "false" }`, or on one dish with
`incus config set NAME key=value`.

No cloud-init: the plain images run `incus exec` from the start, and a base is
built once and copied, so nothing needs to happen on first boot.

### Kali as a VM

Incus's image server has Kali only as a container. For a VM, use Kali's
official QEMU image:

```bash
# from https://cdimage.kali.org/current/ : kali-linux-YYYY.N-qemu-amd64.7z (check SHA256SUMS)
bsdtar -xf kali-linux-YYYY.N-qemu-amd64.7z
petribox import-image kali-linux-YYYY.N-qemu-amd64.qcow2 kali-qemu
petribox build kali          # stops at the agent; see below
```

The image boots with legacy BIOS (the recipe sets `security.csm=true`) and
ships neither the Incus agent nor a running SSH server, so the build stops
and asks for the one manual step below. The `clean` snapshot keeps the agent,
so this happens once per base, not per dish.

### Omarchy as a VM

Omarchy publishes an official VM image; the `omarchy` recipe uses it and
needs no manual step:

```bash
curl -fsSL https://nightly.omarchy.org/stable/latest.json    # vm.url, vm.sha256
curl -fLO <vm.url> && echo "<vm.sha256>  omarchy-X.Y.Z.qcow2" | sha256sum -c
petribox import-image omarchy-X.Y.Z.qcow2 omarchy-qemu
petribox build omarchy
```

The image has sshd but no Incus agent. With `agent_via_ssh = true` in a
recipe, the first boot of the base gets a one-off SSH key and sudo rule
through the VM firmware (a systemd credential, as Omarchy's own `vm-boot`
does); petribox logs in, installs the agent, then stops the VM, removes the
firmware entry and deletes the key and rule, and checks that they are gone.
It needs systemd 252 or newer and an sshd that starts by default (Kali's
image does not start sshd, hence its manual step). Updates go through
`omarchy update -y`, since Omarchy refuses a plain `pacman -Syu`.

### Images without an agent

`import-image` works for any distro's VM disk image, but `incus exec` needs
the Incus agent inside. Install it once from the graphical console:

```bash
incus console pb-kali --type=vga    # log in (Kali: kali / kali), open a terminal
sudo -i                             # the agent drive is readable by root only
mount /dev/disk/by-label/incus-agent /mnt   # "mounted read-only" is expected
cd /mnt && ./install.sh && cd / && umount /mnt
systemctl start incus-agent
```

Then finish the build from the host: `petribox build kali --resume`.

## Other platforms

`petribox export-recipe webshop --to vagrant` writes `webshop-vagrant/`
(`Vagrantfile` and `provision.sh`); `--to lima` writes `webshop.yaml` for
`limactl start ./webshop.yaml`. The provisioning script is the one
`petribox build` runs (`_common.sh`, extras, `provision.sh`), so the same
recipe gives the same tools. The image becomes the matching Vagrant box or
Lima template (Debian, Ubuntu, Rocky, Alma, Fedora, Arch; Kali for Vagrant
only); for anything else, set `vagrant_box = "..."` or `lima_template = "..."`
in the recipe.

What does not carry over: secrets (hand them in your own way), fast copies
of a base (each machine is set up from scratch), and containers (the export
is always a VM). The Vagrant user is `vagrant`; in Lima it is your own user
name. The Lima export uses Lima's image-only templates, so unlike Lima's
defaults your home directory is **not** mounted into the VM. Some boxes and
images are x86-only (Kali), which matters on Apple Silicon.

For building images for many targets at once (VirtualBox, VMware, QEMU,
cloud), use [Packer](https://developer.hashicorp.com/packer) with the same
`provision.sh`.

## Secrets and dotfiles

```toml
# ~/.config/petribox/config.toml
[secrets]
OPENROUTER_API_KEY = { cmd = "secret-tool lookup service openrouter" }

[dotfiles]
repo = "https://github.com/alice/dotfiles.git"
```

`--secret KEY` runs the command on the host (or asks with a hidden prompt if
there is none), and writes `export KEY=...` to `~/.config/petribox/env`
(mode 0600) in the dish over the stdin of `incus exec`. The shell rc sources
it. Values never appear in host argv or in the instance config, so copies of
the *base* and `incus config show` never contain them; an export of the dish
itself does, because the file is on its disk.

An agent can read and send anything you hand in this way. To keep a model key
out of the dish, use the key proxy.

## Working with GitHub

Often a dish needs your files, not access to your account:

| The dish needs to... | Give it |
|---|---|
| Read notes or a knowledge base | `--share ./notes:ro`: it can't change them, not even as root |
| Work on a project, with an agent you trust | `--share ./project`, then review and push from your computer |
| Work on a project, with an agent you don't trust | Its own copy (below) |
| Push or open pull requests itself | A token for that one repository (below) |

Never give a dish your own GitHub login, your SSH key or your forwarded SSH
agent: they open everything you have access to.

### Its own copy of a project

A shared git folder has a catch: a program in the dish can add a git hook or
setting that runs **on your computer** the next time you use git there. With its
own copy, only commits come back, and you look at them first. The dish needs the
`ssh` extra; run this in your project:

```bash
petribox shell lab 'git init -q project'
git push petri@DISH-IP:project HEAD:refs/heads/start
petribox shell lab 'cd project && git switch -q -c agent start'
```

Let the agent commit its work to that `agent` branch, then:

```bash
git fetch petri@DISH-IP:project agent
git diff HEAD...FETCH_HEAD        # review, before you run any of it
git merge FETCH_HEAD
```

### A token for one repository

1. Create a [fine-grained token](https://github.com/settings/personal-access-tokens)
   for only that repository, with a short expiry. "Contents: read" is enough to
   clone; pushing needs "read and write", and pull requests their own permission.
2. Protect `main` on GitHub, so changes have to go through a pull request.
3. Hand it to a dish with the `gh` extra:

```bash
petribox add lab gh
petribox secret lab GH_TOKEN
```

In a new shell, `gh` and `git` over `https://github.com/...` both use it. An
agent can read this token, which is why it should open one repository and expire
soon. GitLab has project access tokens for the same purpose.

## Graphical apps

| You want | Use |
|---|---|
| One app's window among your own | `petribox shell lab --gui`, then start the app; or `petribox shell lab --gui APP` |
| The same, without access to your other windows | `petribox shell lab --isolated` |
| A web app that runs in the dish | `ssh -L 8080:127.0.0.1:8080 petri@DISH-IP`, then open `http://127.0.0.1:8080` |
| The whole screen of a VM | `incus console lab --type=vga` (needs a desktop installed in the VM) |

The first `--gui` installs what the dish needs, which is the `gui` extra. Put it
in a recipe (`extras = ["gui"]`) to have it ready in every dish. It works for
VMs and containers, from an X11 desktop or a Wayland one with Xwayland.

**For a dish you don't trust, use `--isolated`.** `--gui` uses SSH's X11
forwarding (`ssh -Y`), and X11 lets programs see and control each other's
windows. While you are connected, that includes your other X11 windows, though
not native Wayland ones. `--isolated` gives the dish a screen of its own, shown
as one window, and its apps can't reach anything outside it. The price is
comfort: apps in there have no title bars, so it suits one app at a time.

`--isolated` needs Xephyr on your computer (package `xserver-xephyr` on Debian
and Ubuntu, `xorg-server-xephyr` on Arch), or Xwayland on a Wayland desktop.

## The key proxy

Optional. The key stays on your computer; dishes get an address and a
placeholder:

```
dish --(placeholder)--> Caddy on your computer --(real key)--> your endpoint
```

| Command | What it does |
|---|---|
| `petribox proxy` | Show whether it is on, and what dishes are given |
| `petribox proxy setup` | Ask for the endpoint and the key, then turn it on. Without questions: `--url URL --key-cmd CMD [--api openai\|anthropic] [--header NAME] [--port N]` |
| `petribox proxy on` / `off` | Turn it on or off. Run `on` after changing the key |
| `petribox proxy connect NAME...` | Connect dishes you already have |
| `petribox new ... --no-proxy` | Leave one new dish out |

While it is on, `new` connects each dish by setting `OPENAI_BASE_URL` and
`OPENAI_API_KEY` in it (`ANTHROPIC_...` with `--api anthropic`). If you hand in
a key for the same API with `--secret`, that dish uses your key instead. After
a reboot, the proxy starts again with the next `petribox new`, `start` or
`shell`.

Most endpoints read the key from the `Authorization` header. If yours has its
own, such as `apikey`, give that name in the setup or with `--header apikey`.

Setup offers to save the key with `secret-tool`. Any command that prints a key
works too, such as `pass show llm`. petribox runs it each time the proxy starts
and never writes the key to a file. Settings are in
`~/.config/petribox/proxy.toml`.

What it does and doesn't protect:

- The proxy listens only on the dishes' network, and forwards only to your
  endpoint and the paths under its address.
- Every dish on that network can use the endpoint while the proxy is on, even
  with `--no-proxy`. Set a spending limit at your provider if it has one.
- It covers one model endpoint, not GitHub tokens or other secrets.

If a dish cannot reach it, the usual reason is the firewall on your computer;
petribox prints the `ufw` command to allow it.

### Agent settings for the proxy

Claude Code needs nothing more (with `--api anthropic`). The others want the
address in their own settings. Run these **inside the dish**, with your model's
name in place of `my-model`:

**Hermes**

```bash
hermes config set model.provider custom
hermes config set model.base_url "$OPENAI_BASE_URL"
hermes config set model.default my-model
```

**Codex** (your endpoint must support OpenAI's Responses API)

```bash
mkdir -p ~/.codex && cat > ~/.codex/config.toml <<EOF
model = "my-model"
model_provider = "proxy"

[model_providers.proxy]
name = "Key proxy"
base_url = "$OPENAI_BASE_URL"
env_key = "OPENAI_API_KEY"
EOF
```

**opencode** (then: `opencode -m proxy/my-model`)

```bash
mkdir -p ~/.config/opencode && cat > ~/.config/opencode/opencode.json <<EOF
{ "provider": { "proxy": {
    "npm": "@ai-sdk/openai-compatible", "name": "Key proxy",
    "options": { "baseURL": "$OPENAI_BASE_URL", "apiKey": "unused" },
    "models": { "my-model": {} } } } }
EOF
```

**Pi** (then: `pi --provider proxy --model my-model`)

```bash
mkdir -p ~/.pi/agent && cat > ~/.pi/agent/models.json <<EOF
{ "providers": { "proxy": {
    "baseUrl": "$OPENAI_BASE_URL", "api": "openai-completions",
    "apiKey": "unused", "models": [ { "id": "my-model" } ] } } }
EOF
```

These replace the agent's settings file, so in a dish where you already changed
it, add the lines by hand.

### LiteLLM, for budgets and several providers

petribox's proxy does one thing: it adds a key.
[LiteLLM](https://docs.litellm.ai/docs/simple_proxy) is a separate tool you can
run instead if you want spending limits or usage per dish, several providers
behind one address, or translation between API styles. It is more to look
after, and per-dish keys and budgets need a PostgreSQL database.

```yaml
# litellm.yaml
model_list:
  - model_name: my-model
    litellm_params:
      model: openai/my-model
      api_base: https://llm.example.org/v1
      api_key: os.environ/LLM_API_KEY
```

```bash
export LLM_API_KEY=$(secret-tool lookup service llm)
export LITELLM_MASTER_KEY=sk-choose-your-own
uvx --from 'litellm[proxy]' litellm --config litellm.yaml --port 4000 \
  --host "$(incus network get incusbr0 ipv4.address | cut -d/ -f1)"
```

Then give a dish the address (`http://` + that host + `:4000/v1`) and a key:
`petribox secret lab OPENAI_BASE_URL OPENAI_API_KEY`. The master key works for a
first try, but it also controls LiteLLM, so give dishes
[their own keys](https://docs.litellm.ai/docs/proxy/virtual_keys). The agent
settings above apply here too, with LiteLLM's key in place of `unused`.

## Everything else is Incus

| Task | Command |
|---|---|
| Start, stop, delete | `incus start lab`, `incus stop lab`, `incus delete -f lab` (what `petribox start/stop/delete` run) |
| Snapshot and roll back | `incus snapshot create lab before-upgrade`, `incus snapshot restore lab before-upgrade` |
| Copy files in, out | `incus file push -r ./src lab/home/petri/`, `incus file pull -r lab/home/petri/out ./` |
| Forward a port to the host | `incus config device add lab web proxy listen=tcp:127.0.0.1:8080 connect=tcp:127.0.0.1:8080` |
| Graphical console (VMs) | `incus console lab --type=vga` (needs `remote-viewer`: `sudo pacman -S virt-viewer` or your distro's virt-viewer) |
| Export, import | `incus export lab lab.tar.gz`, `incus import lab.tar.gz` |
| Move to another Incus host | `incus remote add other https://other.example.org:8443`, `incus move lab other:` |
| Resize | `incus config set lab limits.cpu=4 limits.memory=8GiB` |
| Remove a base | `petribox delete pb-arch` or `incus delete -f pb-arch` (dishes are full copies and keep working); `petribox new --from arch` rebuilds it when needed |
| Remove an image | `incus image list`, `incus image delete kali-qemu` (images from `images:` are a cache Incus expires by itself) |

## When something fails

Every error ends with what to try: known problems (Secure Boot, idmap,
missing agent, no network, package keyrings, full disk, ...) get their fix,
and every error gets the general moves: the instance log
(`incus info --show-log NAME`), its screen (`incus console NAME --type=vga`),
a root shell (`incus exec NAME -- bash`), and where settings go (a recipe's
`config = {...}` or `incus config set NAME key=value`). A failed build keeps
the base: fix the recipe, then `petribox build RECIPE --resume` to run the
setup again on it, or `--rebuild` to start over.

## Host setup notes

- **ufw** blocks DHCP on the Incus bridge, so instances get no IPv4. Allow it:
  `sudo ufw allow in on incusbr0 && sudo ufw route allow in on incusbr0 && sudo ufw route allow out on incusbr0`
- **Containers** need subordinate ids for root. If `incus launch` says
  "System doesn't have a functional idmap setup":
  `echo 'root:1000000:1000000000' | sudo tee -a /etc/subuid /etc/subgid && sudo systemctl restart incus`
- **Docker** on the same host can drop forwarded bridge traffic; see the Incus
  docs on "Prevent connectivity issues with Incus and Docker".

## Tests

```bash
uv run --with pytest --with pyyaml pytest -q
```
