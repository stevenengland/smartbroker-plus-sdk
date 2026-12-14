"""Architecture invariant: the test suite reaches the SDK through its public surface.

A test that imports ``smartbroker_plus_sdk._transport`` pins an implementation
detail the SDK is free to move, so a refactor that keeps every public promise
still breaks the suite, and the suite stops telling a reader what the package
actually guarantees. A test reaches the SDK through ``smartbroker_plus_sdk``,
``.trading``, ``.market``, ``.account`` and ``.exceptions`` instead, or through
a public seam such as an injected transport.

A reference is internal when a component of its dotted path below the package
starts with a single underscore while the path still names a *module*: the
package, one of its public sub-namespaces, or anything under a private
component. Dunders are not private by that reading:
``smartbroker_plus_sdk.__main__`` is the documented ``python -m`` entry point.
A private attribute of a public class or enum, such as
``OrderState._value2member_map_``, is out of scope: the guard polices which
modules a test reaches, not which attributes it reads off public objects.

The guard sees a reference in

- an import, absolute or under ``if TYPE_CHECKING:``, at any nesting;
- attribute access, and ``getattr`` / ``hasattr`` / ``setattr`` / ``delattr``
  with a constant name, off a name an ``import`` or a ``from … import`` bound
  to the package or to a public sub-namespace, resolved in its lexical scope
  so that a parameter or local of the same name shadows the import;
- a string handed to the import machinery (``import_module``, ``__import__``
  with its ``fromlist``, ``find_spec``, ``run_module``), to mockito's patching
  calls, or to ``monkeypatch.setattr`` / ``delattr``, positionally or by
  keyword, with ``package=`` resolving a relative name. Each call is known by
  its name, ``f()`` or ``m.f()``, or through a direct import alias such as
  ``from importlib import import_module as load``;
- a ``sys.modules`` lookup by key: subscript, ``get`` / ``pop`` /
  ``setdefault``, and ``monkeypatch.setitem`` / ``delitem``.

A string counts when it is a literal, a module-level constant, or a
concatenation or f-string built only from those.

Its limits are honest ones. A string computed at run time, a constant defined
inside a function or class, a name rebound after its import, ``sys.modules``
reached under another name, and any other indirection is invisible to a syntax
walk; review is the backstop for those. Any other string literal is left
alone, deliberately: logger names such as
``"smartbroker_plus_sdk._transport._http_transport"`` passed to
``logging.getLogger`` or ``caplog.at_level(logger=…)`` are a logging contract,
and a ``sys.modules`` membership probe or a walk over its keys asserts that a
module was *not* loaded. Relative imports are not the SDK's.

``tests/architecture/`` is exempt for good: structural tests assert on the
module graph itself, which has no public spelling. Because it is exempt, no
other test module may import from it either, or an exempt helper would carry
internals out to the rest of the suite.

The sweep also covers ``tools/``, whose sandbox modules the suite imports.
An operator tool there may be allowed named internal modules for good; none
is today, since the sandbox cache preflight ``tools/sandbox_credential.py``
reads the issuer from the public token row (old#898). An allowance lists the
exact modules, so any other internal reference in that file fails like one
anywhere else, and it fails as soon as the allowed reference is gone. Issue
old#702 migrated the rest of the suite; there is no backlog and no other tier.

It covers ``examples/`` as well, with no allowance: a reader copies an
example, so an internal reference there would be taught.
"""

import pkgutil

import smartbroker_plus_sdk
from tests.architecture import (
    _public_surface_detector as detector,
)


def test_no_test_module_reaches_into_internal_modules() -> None:
    violations = detector.violations_of(detector.references_by_file())
    assert not violations, (
        "test module references an internal smartbroker_plus_sdk module; import "
        "it from the public surface, export the symbol from the public surface, "
        f"or rewrite the test through a public seam: {violations}"
    )


def test_no_test_module_imports_the_exempt_tree() -> None:
    laundered = [
        f"{path}:{ref.line} {ref.module}"
        for path, tree in detector.swept_trees().items()
        for ref in detector.architecture_imports(tree, detector.package_of(path))
    ]
    assert not laundered, (
        "test module imports from tests/architecture, whose exemption would carry "
        "internals out to the rest of the suite; move the test into "
        f"tests/architecture or reach the SDK through its public surface: {laundered}"
    )


def test_the_tool_allowances_never_overstate() -> None:
    listed = {
        path: allowance.modules for path, allowance in detector.TOOL_ALLOWANCES.items()
    }
    stale = detector.stale_entries(listed, detector.references_by_file())
    assert not stale, f"tool allowance no longer needed; remove it: {stale}"


def test_the_sweep_reaches_the_modules_it_claims_to_cover() -> None:
    """An empty sweep would satisfy the invariant without checking anything."""
    swept = detector.swept_modules()

    assert "tests/sandbox/conftest.py" in swept
    assert "tools/sandbox_credential.py" in swept
    assert "examples/sync_quickstart.py" in swept
    assert all(path.startswith(("tests/", "tools/", "examples/")) for path in swept)


def test_the_public_modules_are_the_package_s_public_submodules() -> None:
    """A new public sub-namespace must be followed like the existing ones."""
    shipped = {
        f"{detector.PACKAGE}.{info.name}"
        for info in pkgutil.iter_modules(smartbroker_plus_sdk.__path__)
        if not detector.is_private(info.name)
    }

    assert shipped == detector.PUBLIC_MODULES
