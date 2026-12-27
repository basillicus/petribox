# petribox

**A fresh Linux machine whenever you want one, and no regrets when you're done with it.**

Some things you'd rather not run on your own computer: a coding agent with
free rein, an install script from the internet, an upgrade that might go
wrong. petribox gives each of them a little Linux machine of its own, called
a *dish*. Experiment in it, break it, throw it away. Then grow another.

![Creating a dish, running a command in it, and stopping it](docs/demo/quickstart.gif)

## Why you might like it

- **Your computer stays clean.** What you install in a dish stays in the
  dish. It sees only the folders you choose to share.
- **You set things up once.** Describe your ideal machine in a short recipe,
  and every new dish starts as a ready-made copy of it.
- **Your tools come along.** Add Node, uv, Podman, SSH or a coding agent by
  name, and bring your dotfiles too.
- **There's no lock-in.** Dishes are ordinary
  [Incus](https://linuxcontainers.org/incus/) machines, so everything Incus
  can do still works.

Already use Incus? petribox takes care of the setup you'd otherwise repeat for
every machine: your user, your tools, your dotfiles and your keys. For
everything else, keep using `incus` as you always have.

## Get started

You need Linux, [Incus](https://linuxcontainers.org/incus/docs/main/installing/)
up and running, and [uv](https://docs.astral.sh/uv/). From a copy of this
repository:

```bash
uv tool install .
petribox new
```

petribox asks a few questions and makes your first dish. The first one from a
recipe takes a few minutes to prepare; after that, new ones are quick copies.

![petribox asking what kind of dish to make](docs/demo/wizard.gif)

Then step inside:

```bash
petribox shell lab       # use the name you chose
```

## Things to do with a dish

**Let a coding agent loose on one project.** It can install whatever it likes
and has full control of the dish, but the only folder of yours it sees is the
one you share:

```bash
petribox new helper --from debian --extra claude-code --share ./my-project
```

Changes in a shared folder are real changes to your files, so commit your
work first. For notes or documents the agent should only read, add `:ro`:
`--share ./notes:ro`. For anything on GitHub, see
[how to give it access safely](docs/guide.md#working-with-github).

**Try something you don't quite trust.** This dish deletes itself when it stops:

```bash
petribox new mystery --from debian --ephemeral
petribox shell mystery
petribox stop mystery    # gone
```

**Check that your project works on another Linux.** Same project, different
system:

```bash
petribox new on-rocky --from rocky --share ./my-project
petribox new on-arch --from arch --share ./my-project
```

**Use its graphical apps on your own screen.** A plot, an editor, a whole
desktop app: the window opens next to your others, while the app runs in the
dish.

```bash
petribox shell lab --gui
petribox shell lab --isolated    # for a dish you don't quite trust
```

With `--gui`, apps can also see and control some of your other windows. With
`--isolated`, they're kept inside
[one separate window](docs/guide.md#graphical-apps).

**Take a risk, with a way back.** Save the dish before a big change, and
return to that moment if it goes badly:

```bash
incus snapshot create lab before-upgrade
incus snapshot restore lab before-upgrade
```

## Virtual machine or container?

A dish can be either, and you use both the same way:

- **A virtual machine** is the usual choice, and what most built-in recipes
  make. It's the better wall between a dish and your computer, so pick it for
  agents and anything you don't trust.
- **A container** is lighter and starts faster, because it shares your
  computer's kernel. It's great for quick experiments with things you trust.

For a container, pick "image" in `petribox new` and it will ask, or say so
directly:

```bash
petribox new quick --image images:debian/13 --container
```

In your own recipe, add `vm = false`.

## Everyday commands

| To... | Run |
|---|---|
| See your dishes | `petribox list` |
| Open one | `petribox shell lab` |
| Add a tool, or update it | `petribox add lab codex` |
| Share a folder | `petribox mount lab ./my-project` |
| Share one it can read but not change | `petribox mount lab ./notes --read-only` |
| Stop it, start it again | `petribox stop lab`, `petribox start lab` |
| Delete it | `petribox delete lab` |
| See which systems and tools are available | `petribox recipes`, `petribox extras` |

![Adding a tool, sharing a folder, connecting and deleting](docs/demo/daily.gif)

## Make it yours

Found a setup you like? Turn it into a recipe. It's one small file:

```toml
# ~/.config/petribox/recipes/webshop/recipe.toml
description = "Everything the Webshop project needs"
image = "images:debian/13"
extras = ["node", "uv", "claude-code"]
```

```bash
petribox new shop1 --from webshop
```

Need more than the extras offer? Put a `provision.sh` next to it with your own
setup commands. The [guide](docs/guide.md#recipes) shows how.

## Passwords and API keys

Give a dish a key without typing it into a command or a recipe:

```bash
petribox secret lab OPENROUTER_API_KEY
```

petribox asks for the value, or
[fetches it from your password manager](docs/guide.md#secrets-and-dotfiles).
It's simple, and fine for a key with a spending limit that you can easily
replace. Just remember that anything running in the dish can read it, agents
included.

### Keep your key out of the dish

An agent can't leak a key it never had. Turn on the **key proxy** and your
model API key stays on your computer: dishes send their requests through it,
and the key is added on the way out.

```bash
petribox proxy setup     # asks for your endpoint and key, once
petribox proxy off       # changed your mind? "on" brings it back
```

| Turn it on if... | Skip it if... |
|---|---|
| you run agents you don't fully trust | your key has a low limit and is easy to replace |
| you make many dishes and have one key | you log in to your agent with an account |
| your endpoint is private or belongs to your company | you only need keys for other things, like GitHub |

While it's on, dishes can still *use* your model, and spend, but they can't
take the key with them. It needs [Caddy](https://caddyserver.com/docs/install),
a small web server that petribox runs for you. Claude Code works with it right
away; other agents need
[one small setting](docs/guide.md#agent-settings-for-the-proxy).

## Good to know

- **On macOS or Windows?** petribox itself needs Linux, but it can
  [export a recipe](docs/guide.md#other-platforms) for Vagrant or Lima.
- **Want Kali or Omarchy?** Both work, with
  [a little preparation](docs/guide.md#kali-as-a-vm).
- **Something went wrong?** Errors come with a suggestion of what to try. If a
  dish has no network, look at the [host setup notes](docs/guide.md#host-setup-notes)
  first: it's often the firewall.

Everything else is in the [guide](docs/guide.md).
