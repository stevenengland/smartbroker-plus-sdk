## Dotfiles Extension
the setup of this devcontainer supports that you bring in your own dotfiles from a public GitHub repository. To use this feature, you need to add the following configuration to your local settings.json (not the project settings):

```json
{
  "dotfiles.repository": "your-github-id/your-dotfiles-repo",
  "dotfiles.targetPath": "~/dotfiles",
  "dotfiles.installCommand": "install.sh"
}
```

## Password-gated sudo (optional)

By default the `vscode` user has passwordless sudo (`NOPASSWD:ALL`), so any
process running as `vscode` — including an autonomous agent — becomes root by
asking. To make `sudo` ask for a password instead, run once in a real
terminal, as `vscode` and without `sudo`:

```bash
git status
git diff .devcontainer/
.devcontainer/harden-sudo.sh
```

The first two commands are part of the procedure: the script lives in the
workspace, which an agent can write to, so look at what you are about to run.

> **Docker stops working after every container restart.** The
> `docker-outside-of-docker` feature's entrypoint runs as `vscode` and uses
> `sudo` to set up the Docker socket each time the container starts. Once sudo
> asks for a password, that step fails without a word: VS Code still opens, but
> `docker` — and with it the E2E tier — cannot reach the daemon. After each
> restart, start the socket proxy yourself, typing the password:
>
> ```bash
> sudo sh -c 'rm -f /tmp/vscr-docker-from-docker.pid && /usr/local/share/docker-init.sh'
> ```
>
> The stale pid file has to go first: after a restart it can name an unrelated
> process, and the entrypoint then believes the proxy is already running. A
> rebuild needs none of this, because it starts from passwordless sudo again.

The script only works on the stock set-up: `/etc/sudoers.d/vscode` holding
exactly `vscode ALL=(root) NOPASSWD:ALL`, no login password for `vscode`, and
no other sudoers rule for it. Anything else it refuses before asking for a
password. It prompts you for a password (read from the terminal, **never
stored in any image layer**) and then, in one root shell started while sudo is
still passwordless, sets it as the `vscode` login password, replaces the rule
with one that asks for it on every call and keeps no sudo timestamp, and
checks the result: sudo must now refuse to run without a password, accept the
one you typed, and grant nothing else. If any of that fails, the same root
shell puts the stock rule and the locked password back, so the rollback never
depends on the new rule working. The script refuses to run without a terminal
or as another user. When sudo already asks for a password it changes nothing,
and says that it did not check whether your password opens sudo (`sudo -v`
does).

### What it does not protect against

Treat this as a speed bump, not a security boundary:

- **The Docker socket is a second way to root.** `devcontainer.json` enables
  the `docker-outside-of-docker` feature, which gives `vscode` the host's
  Docker daemon. A process can start a container that mounts any path as
  root, without ever calling `sudo`.
- **The password can be captured.** A process running as `vscode` can put a
  wrapper in front of `sudo` — a shell alias or function, or a file earlier on
  `PATH` — and collect the password the next time you type it.
- **First to lock it wins.** During container setup `vscode` keeps
  passwordless sudo, because `post-create.sh` needs it. Whatever ran as
  `vscode` before you ran the script could have done anything as root. Run it
  yourself, early, right after setup.

Every `sudo` asks for the password, including each one inside a script you
run, because the rule keeps no timestamp: a process cannot ride on the
password you typed a minute ago.

### Undoing it

```bash
.devcontainer/harden-sudo.sh --undo
```

It asks for the current password, puts `vscode ALL=(root) NOPASSWD:ALL` back,
locks the login password again, and removes its hash from `/etc/shadow-`,
where `usermod` keeps a copy of the previous shadow database.

If you have forgotten the password, nothing inside the container will let you
in. Rebuild it (**Dev Containers: Rebuild Container**), which recreates it from
the image with passwordless sudo and no password.

## Docker Compose Override

`.devcontainer/docker-compose.override.yml` is git-ignored, so personal volume
mounts never reach a commit.

`devcontainer.json` names that file in `dockerComposeFile`, and Compose refuses
to resolve a stack whose file list has a hole. `.devcontainer/init-override.sh`
runs on the host before Compose resolves anything and seeds a neutral copy from
the tracked `docker-compose.override.yml.example` when the override is absent.
It never overwrites one that already exists, so whatever you put there survives
rebuilds and pulls.

Assistant configuration belongs here now: the tracked Compose file no longer
carries those volumes. Re-declare the ones you want, for example

```yaml
services:
  devcontainer:
    volumes:
      - claude-config:/home/vscode/.claude

volumes:
  claude-config:
    name: claude-config
```

## Bash on a Windows Host

The seed runs through `bash`, so a Windows host needs one on the path. Git Bash,
installed with Git for Windows, is the dependable choice.

Watch out for `bash.exe` in `System32`. It is not a shell: it is the launcher
for the Windows Subsystem for Linux, `System32` usually sits early on the path,
and on a machine where WSL is enabled but no distribution is installed it fails
with

```text
Windows Subsystem for Linux has no installed distributions
```

The container then never starts, because Compose is left without the override
file it was told to resolve, and the error says nothing about either. Install a
WSL distribution, or put the `bin` directory of Git for Windows ahead of
`System32` on the path.
