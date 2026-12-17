from __future__ import annotations

import copy
from pathlib import Path
import sys

from stellar_sdk import Keypair

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from stellar_agent_escrow.verifier import load_receipts, verify_receipts_offline


def _real_receipts() -> dict:
    return load_receipts(ROOT / "stellar_testnet_receipts.json")


def test_real_testnet_receipts_pass_all_checks():
    report = verify_receipts_offline(_real_receipts())
    assert report.valid is True
    assert report.passed_count == 8
    assert report.failed_count == 0
    assert report.summary["escrow_released_xlm"] == "25.0000000"
    assert report.summary["escrow_refunded_xlm"] == "10.0000000"
    assert report.summary["client_net_delta_xlm"] == "-25.0000300"
    assert report.summary["agent_net_delta_xlm"] == "24.9999900"


def test_verifier_detects_secret_seed_leak():
    data = copy.deepcopy(_real_receipts())
    data["leaked_seed"] = Keypair.random().secret
    report = verify_receipts_offline(data)
    assert report.valid is False
    failed = {c.name for c in report.checks if not c.passed}
    assert "zero_secret_leakage" in failed


def test_verifier_detects_tampered_balance_id_linkage():
    data = copy.deepcopy(_real_receipts())
    data["transactions"]["escrow_release"]["balance_id"] = "00000000" + ("f" * 64)
    report = verify_receipts_offline(data)
    assert report.valid is False
    failed = {c.name for c in report.checks if not c.passed}
    assert "claimable_balance_linkage" in failed


def test_verifier_detects_ledger_regression():
    data = copy.deepcopy(_real_receipts())
    data["transactions"]["escrow_release"]["ledger"] = 6281900
    report = verify_receipts_offline(data)
    assert report.valid is False
    failed = {c.name for c in report.checks if not c.passed}
    assert "ledger_monotonicity" in failed


def test_verifier_detects_stroop_conservation_mismatch():
    data = copy.deepcopy(_real_receipts())
    data["accounts"]["agent_balance_after_xlm"] = "10050.0000000"
    report = verify_receipts_offline(data)
    assert report.valid is False
    failed = {c.name for c in report.checks if not c.passed}
    assert "stroop_balance_conservation" in failed


def test_verifier_detects_invalid_tx_hash_and_url():
    data = copy.deepcopy(_real_receipts())
    data["transactions"]["escrow_fund"]["tx_hash"] = "badhash"
    report = verify_receipts_offline(data)
    assert report.valid is False
    failed = {c.name for c in report.checks if not c.passed}
    assert "transaction_hashes_and_urls" in failed
