# Terminal Demo Recordings

This directory holds `.tape` source files and rendered `.gif` output files for
CLI walkthroughs created with [vhs](https://github.com/charmbracelet/vhs).

## Installing vhs

```bash
# macOS
brew install vhs

# Linux (Debian/Ubuntu)
sudo apt install vhs

# Or via Go
go install github.com/charmbracelet/vhs@latest
```

> vhs requires `ffmpeg` and a display (headless: set `DISPLAY=:99` with Xvfb).

## Authoring a Tape

A `.tape` file is a plain-text script that vhs executes in a pseudo-terminal.

Minimal example:

```tape
Output auth_login.gif

Set FontSize 14
Set Width 1200
Set Height 600

Type "smartbroker auth login" Sleep 500ms Enter
Sleep 3s
Type "smartbroker auth status" Sleep 500ms Enter
Sleep 2s
```

Key directives:

| Directive | Purpose |
|-----------|---------|
| `Output <file>` | Path of the rendered gif |
| `Set <key> <value>` | Terminal appearance (FontSize, Width, Height, Theme, …) |
| `Type "<text>"` | Keystroke input |
| `Sleep <duration>` | Pause (ms / s) |
| `Enter` | Press Return |
| `Ctrl+C` | Send interrupt |

Full directive reference: <https://github.com/charmbracelet/vhs#vhs-command-reference>

## Rendering

```bash
vhs docs/cast/auth_login.tape
# → produces docs/cast/auth_login.gif
```

Re-run any time to regenerate the gif from the tape source.

## Naming Conventions

| Pattern | Example |
|---------|---------|
| `<command>_<flavor>.tape` | `auth_login.tape`, `orders_list.tape` |
| `<command>_<flavor>.gif` | `auth_login.gif`, `orders_list.gif` |

Rendered gifs commit alongside their tape source in this directory.

## Example Tape

See [`auth_login.tape`](auth_login.tape) for a full working example.
