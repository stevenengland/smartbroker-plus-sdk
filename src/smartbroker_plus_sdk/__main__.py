"""Entry point for ``python -m smartbroker_plus_sdk``."""

from smartbroker_plus_sdk._cli import _entrypoint


def main() -> None:
    """Run the sbplus CLI, exactly as the console script does."""
    _entrypoint.main()


if __name__ == "__main__":
    main()
