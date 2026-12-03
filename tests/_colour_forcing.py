"""The environment variables that force colour, or a terminal, onto a pipe."""

# Rich reads FORCE_COLOR and TTY_COMPATIBLE; Typer also forces a terminal
# under PY_COLORS and GITHUB_ACTIONS, which every Actions runner sets.
COLOUR_FORCING_ENV = ("FORCE_COLOR", "TTY_COMPATIBLE", "PY_COLORS", "GITHUB_ACTIONS")
