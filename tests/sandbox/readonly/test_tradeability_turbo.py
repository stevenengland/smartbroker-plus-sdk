"""Readonly sandbox: turbo-certificate tradeability check (SDK + CLI parity).

A live readonly ``tradeability check`` on the vendor turbo-certificate
example ISIN. The unqualified sandbox test account is FTG-blocked
(``authorizedReasons: ["FTG_NOT_ACCEPTED"]``), and that framework-agreement
gate preempts the turbo-quiz gate, so ``TURBOCERTIFICATE_NOT_ALLOWED`` never
surfaces on this account — that combination is a documented Known Absence
(see the corpus README). The probe therefore asserts the provable half:
the ISIN resolves as a turbo certificate (``isTurboCertificate: true``) and
decodes into the ``Tradeability`` model. The committed fixture is guarded
network-free in ``tests/models/test_tradeability.py``.
"""

from __future__ import annotations

import os
import subprocess

from smartbroker_plus_sdk import SmartbrokerClient, Tradeability

# Vendor turbo-certificate example ISIN (B2B API documentation, section
# *Change Notes*); the only
# turbo-cert that resolves on the sandbox.
_TURBO_CERT_ISIN = "DE000GQ749P5"


def test_tradeability_turbo_certificate_flag_observed(
    sandbox_client: SmartbrokerClient, sandbox_portfolio_id: str
) -> None:
    result = sandbox_client.tradeability.check_tradeability(
        sandbox_portfolio_id, _TURBO_CERT_ISIN
    )

    assert isinstance(result, Tradeability)
    assert result.buy is not None
    assert result.buy.asset_details is not None
    assert result.buy.asset_details.is_turbo_certificate is True


def test_tradeability_turbo_check_cli() -> None:
    env = dict(os.environ)
    env["NO_COLOR"] = "1"
    env["SMARTBROKER_BASE_URL"] = os.environ["SB_SANDBOX_BASE_URL"]
    env["SMARTBROKER_ENV"] = os.environ.get("SB_SANDBOX_ENV") or "sand"
    env["SMARTBROKER_CLIENT_ID"] = os.environ["SB_SANDBOX_CLIENT_ID"]
    env["SMARTBROKER_CLIENT_SECRET"] = os.environ["SB_SANDBOX_CLIENT_SECRET"]
    env["SMARTBROKER_API_KEY"] = os.environ.get("SB_SANDBOX_API_KEY", "")
    auth_override = os.environ.get("SB_SANDBOX_AUTH_BASE_URL", "")
    if auth_override:
        env["SMARTBROKER_AUTH_BASE_URL"] = auth_override

    result = subprocess.run(
        [
            "sbplus",
            "-o",
            "table",
            "tradeability",
            "check",
            "--portfolio",
            os.environ["SB_SANDBOX_PORTFOLIO_ID"],
            "--isin",
            _TURBO_CERT_ISIN,
        ],
        capture_output=True,
        text=True,
        env=env,
        timeout=30,
        check=False,
        encoding="utf-8",
        errors="replace",
    )

    assert result.returncode == 0, f"stdout={result.stdout!r}\nstderr={result.stderr!r}"
    assert "Tradeable" in result.stdout
