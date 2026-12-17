from __future__ import annotations

import copy
import json
from pathlib import Path
import sys

import pytest
from stellar_sdk import Keypair

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from stellar_agent_escrow.cli import main as cli_main
from stellar_agent_escrow.dashboard import (
    contains_stellar_secret,
    generate_audit_html,
    write_audit_report,
)
from stellar_agent_escrow.verifier import load_receipts


def test_generate_audit_html_contains_all_6_tx_hashes_and_zero_secrets():
    receipts_path = ROOT / "stellar_testnet_receipts.json"
    receipts = load_receipts(receipts_path)
    html_text = generate_audit_html(receipts)

    assert "VERIFIED &amp; AUDIT PASSED" in html_text
    assert "<svg" in html_text
    assert "PENDING" in html_text
    assert "RELEASED" in html_text
    assert "REFUNDED" in html_text
    assert contains_stellar_secret(html_text) is None

    for tx in receipts["transactions"].values():
        assert tx["tx_hash"] in html_text
        assert tx["explorer_url"] in html_text


def test_dashboard_refuses_to_emit_secret_seed():
    receipts = copy.deepcopy(load_receipts(ROOT / "stellar_testnet_receipts.json"))
    receipts["accounts"]["note"] = Keypair.random().secret
    with pytest.raises(ValueError, match="Refusing to emit HTML report"):
        generate_audit_html(receipts)


def test_write_audit_report_outputs_html_and_json(tmp_path: Path):
    out_html = tmp_path / "audit.html"
    out_json = tmp_path / "audit.json"
    report = write_audit_report(
        receipts_path=ROOT / "stellar_testnet_receipts.json",
        out_html=out_html,
        out_json=out_json,
    )
    assert report.valid is True
    assert out_html.exists()
    assert out_json.exists()
    parsed = json.loads(out_json.read_text(encoding="utf-8"))
    assert parsed["valid"] is True
    assert parsed["passed_checks"] == 8


def test_cli_subcommands(tmp_path: Path, capsys):
    json_out = tmp_path / "verify.json"
    rc = cli_main(
        [
            "verify-receipts",
            "--receipts",
            str(ROOT / "stellar_testnet_receipts.json"),
            "--json-out",
            str(json_out),
        ]
    )
    assert rc == 0
    assert json_out.exists()

    html_out = tmp_path / "report.html"
    rc = cli_main(
        [
            "render-report",
            "--receipts",
            str(ROOT / "stellar_testnet_receipts.json"),
            "--out",
            str(html_out),
        ]
    )
    assert rc == 0
    assert "Stellar Testnet" in html_out.read_text(encoding="utf-8")

    sim_json = tmp_path / "sim_receipts.json"
    sim_html = tmp_path / "sim_report.html"
    rc = cli_main(
        [
            "simulate",
            "--amount",
            "42.5000000",
            "--refund-amount",
            "12.0000000",
            "--timeout",
            "1800",
            "--out-receipts",
            str(sim_json),
            "--out-html",
            str(sim_html),
        ]
    )
    assert rc == 0
    sim_data = json.loads(sim_json.read_text(encoding="utf-8"))
    assert contains_stellar_secret(json.dumps(sim_data)) is None
    assert sim_data["transactions"]["escrow_fund"]["amount_xlm"] == "42.5000000"
    assert sim_html.exists()

    capsys.readouterr()
    rc = cli_main(["inspect-predicates", "--timeout", "3600", "--elapsed", "1200"])
    assert rc == 0
    captured = capsys.readouterr().out
    pred_info = json.loads(captured)
    assert pred_info["client_refund_eligibility"]["eligible"] is False
    assert pred_info["client_refund_eligibility"]["remaining_seconds"] == 2400


def test_cli_interactive_menu_handles_choices_and_exit(monkeypatch, capsys):
    inputs = iter(["1", "4", "5"])
    monkeypatch.setattr("builtins.input", lambda _: next(inputs))
    rc = cli_main(["interactive"])
    assert rc == 0
    out = capsys.readouterr().out
    assert "Valid   : True (8/8 checks passed)" in out
    assert "client_refund_eligibility" in out
