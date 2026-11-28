"""Where the CLI's ``webbrowser.open`` ends up during a test.

The ``browser_slot`` fixture of ``tests/cli/conftest.py`` routes every
``webbrowser.open`` here. A test that requested the ``browser`` fixture gets
its :class:`tests._fake_browser.FakeBrowser`; any other test fails, because a
run that opens a real browser is never what a test meant.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Optional

from tests._fake_browser import (
    FakeBrowser,
)


class UnexpectedBrowserError(AssertionError):
    """A run opened a browser in a test that did not request ``browser``."""


@dataclass
class BrowserSlot:
    """Where ``webbrowser.open`` is routed: the fake browser, or nowhere."""

    browser: Optional[FakeBrowser] = None
    refused: list[str] = field(default_factory=list)

    def open(self, url: str, *args: object, **kwargs: object) -> bool:
        if self.browser is not None:
            return self.browser.navigate(url)
        self.refused.append(url)
        raise UnexpectedBrowserError(
            "the CLI opened a browser; request the 'browser' fixture"
        )
