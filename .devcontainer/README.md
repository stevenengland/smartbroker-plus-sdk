## Dotfiles Extension
the setup of this devcontainer supports that you bring in your own dotfiles from a public GitHub repository. To use this feature, you need to add the following configuration to your local settings.json (not the project settings):

```json
{
  "dotfiles.repository": "your-github-id/your-dotfiles-repo",
  "dotfiles.targetPath": "~/dotfiles",
  "dotfiles.installCommand": "install.sh"
}
```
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
