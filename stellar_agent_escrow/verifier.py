"""Horizon receipt parser and offline/live verifier for Stellar Agent Escrow."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any

import httpx
from stellar_sdk import StrKey

from .state_machine import (
    EscrowContract,
    EscrowValidationError,
    balance_id_to_strkey,
    utc_now_iso,
    validate_balance_id,
    validate_public_key,
    validate_tx_hash,
)

EXPECTED_TX_ORDER = (
    "friendbot_client",
    "friendbot_agent",
    "escrow_fund",
    "escrow_release",
    "escrow_refund_lock",
    "escrow_refund_claim",
)

_SECRET_SEED_RE = re.compile(r"\bS[A-Z2-7]{55}\b")
_MAX_REASONABLE_FEE_XLM = Decimal("0.1000000")


@dataclass(frozen=True)
class VerificationCheck:
    """Single deterministic verification check outcome."""

    name: str
    passed: bool
    detail: str
    severity: str = "info"

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "passed": self.passed,
            "detail": self.detail,
            "severity": self.severity,
        }


@dataclass
class ReceiptAuditReport:
    """Aggregated verification report for a Stellar escrow receipt bundle."""

    valid: bool
    network: str
    horizon_url: str
    timestamp_utc: str
    checks: list[VerificationCheck] = field(default_factory=list)
    summary: dict[str, Any] = field(default_factory=dict)
    transactions: list[dict[str, Any]] = field(default_factory=list)
    escrows: list[dict[str, Any]] = field(default_factory=list)

    @property
    def passed_count(self) -> int:
        return sum(1 for c in self.checks if c.passed)

    @property
    def failed_count(self) -> int:
        return sum(1 for c in self.checks if not c.passed)

    def to_dict(self) -> dict[str, Any]:
        return {
            "valid": self.valid,
            "network": self.network,
            "horizon_url": self.horizon_url,
            "timestamp_utc": self.timestamp_utc,
            "passed_checks": self.passed_count,
            "total_checks": len(self.checks),
            "checks": [c.to_dict() for c in self.checks],
            "summary": self.summary,
            "transactions": self.transactions,
            "escrows": self.escrows,
        }

    def to_json(self, indent: int = 2) -> str:
        return json.dumps(self.to_dict(), indent=indent, ensure_ascii=False)


def load_receipts(path: str | Path) -> dict[str, Any]:
    """Load and parse a Stellar escrow receipts JSON file."""
    p = Path(path)
    data = json.loads(p.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError(f"Expected JSON object in {p}, got {type(data).__name__}")
    return data


def _safe_decimal(val: Any) -> Decimal | None:
    try:
        d = Decimal(str(val))
        return d if d.is_finite() else None
    except (InvalidOperation, ValueError):
        return None


def verify_receipts_offline(receipts: dict[str, Any]) -> ReceiptAuditReport:
    """Verify structure, StrKeys, ClaimableBalance linkage, ledgers, and stroop math offline."""
    checks: list[VerificationCheck] = []
    network = str(receipts.get("network", "Unknown"))
    horizon_url = str(receipts.get("horizon_url", "")).rstrip("/")
    timestamp_utc = str(receipts.get("timestamp_utc", ""))

    # 1. Zero-secret check across entire payload
    serialized = json.dumps(receipts, ensure_ascii=False)
    has_secret = bool(_SECRET_SEED_RE.search(serialized))
    checks.append(
        VerificationCheck(
            name="zero_secret_leakage",
            passed=not has_secret,
            detail="No Stellar S... secret seeds found in receipt payload"
            if not has_secret
            else "Detected potential Stellar secret seed (S...) in receipt payload",
            severity="info" if not has_secret else "error",
        )
    )

    # 2. Required top-level sections
    accounts = receipts.get("accounts")
    txs = receipts.get("transactions")
    schema_ok = isinstance(accounts, dict) and isinstance(txs, dict) and bool(horizon_url)
    checks.append(
        VerificationCheck(
            name="schema_top_level",
            passed=schema_ok,
            detail="Top-level network, horizon_url, accounts, and transactions present"
            if schema_ok
            else "Missing required top-level receipt fields",
            severity="info" if schema_ok else "error",
        )
    )
    if not schema_ok:
        return ReceiptAuditReport(
            valid=False,
            network=network,
            horizon_url=horizon_url,
            timestamp_utc=timestamp_utc,
            checks=checks,
        )

    assert isinstance(accounts, dict) and isinstance(txs, dict)

    # 3. Validate Client & Agent public keys
    client_pub = str(accounts.get("client_public", ""))
    agent_pub = str(accounts.get("agent_public", ""))
    keys_ok = False
    key_detail = ""
    try:
        validate_public_key(client_pub, role="client")
        validate_public_key(agent_pub, role="agent")
        if client_pub == agent_pub:
            raise EscrowValidationError("client_public and agent_public must be distinct")
        keys_ok = True
        key_detail = f"Valid distinct Ed25519 public keys ({client_pub[:8]}... / {agent_pub[:8]}...)"
    except EscrowValidationError as exc:
        key_detail = str(exc)
    checks.append(
        VerificationCheck(
            name="public_key_strkey",
            passed=keys_ok,
            detail=key_detail,
            severity="info" if keys_ok else "error",
        )
    )

    # 4. Validate all 6 transactions & Explorer URL consistency
    missing_steps = [step for step in EXPECTED_TX_ORDER if step not in txs]
    tx_errors: list[str] = []
    normalized_txs: list[dict[str, Any]] = []

    for step in EXPECTED_TX_ORDER:
        rec = txs.get(step)
        if not isinstance(rec, dict):
            tx_errors.append(f"{step}: missing record")
            continue
        raw_hash = rec.get("tx_hash")
        try:
            tx_hash = validate_tx_hash(str(raw_hash))
        except EscrowValidationError as exc:
            tx_errors.append(f"{step}: {exc}")
            tx_hash = str(raw_hash or "")

        h_url = str(rec.get("horizon_tx_url", ""))
        e_url = str(rec.get("explorer_url", ""))
        if tx_hash and not h_url.endswith(f"/transactions/{tx_hash}"):
            tx_errors.append(f"{step}: horizon_tx_url does not match tx_hash")
        if tx_hash and not e_url.endswith(f"/tx/{tx_hash}"):
            tx_errors.append(f"{step}: explorer_url does not match tx_hash")

        if step == "friendbot_client" and rec.get("account") != client_pub:
            tx_errors.append("friendbot_client: account mismatch with client_public")
        if step == "friendbot_agent" and rec.get("account") != agent_pub:
            tx_errors.append("friendbot_agent: account mismatch with agent_public")

        balance_strkey = None
        if "balance_id" in rec and rec["balance_id"]:
            try:
                norm_bid = validate_balance_id(str(rec["balance_id"]))
                balance_strkey = balance_id_to_strkey(norm_bid)
            except EscrowValidationError as exc:
                tx_errors.append(f"{step}: {exc}")

        normalized_txs.append(
            {
                "step": step,
                "tx_hash": tx_hash,
                "ledger": rec.get("ledger"),
                "amount_xlm": rec.get("amount_xlm", "10000.0000000"),
                "balance_id": rec.get("balance_id"),
                "balance_strkey": balance_strkey,
                "horizon_tx_url": h_url,
                "explorer_url": e_url,
            }
        )

    tx_ok = not missing_steps and not tx_errors
    checks.append(
        VerificationCheck(
            name="transaction_hashes_and_urls",
            passed=tx_ok,
            detail=(
                f"All {len(EXPECTED_TX_ORDER)} transactions have valid 64-hex hashes and Horizon/Explorer URLs"
                if tx_ok
                else "; ".join(missing_steps + tx_errors)
            ),
            severity="info" if tx_ok else "error",
        )
    )

    # 5. ClaimableBalance ID linkage
    fund_bid = str((txs.get("escrow_fund") or {}).get("balance_id", ""))
    rel_bid = str((txs.get("escrow_release") or {}).get("balance_id", ""))
    rlock_bid = str((txs.get("escrow_refund_lock") or {}).get("balance_id", ""))
    rclaim_bid = str((txs.get("escrow_refund_claim") or {}).get("balance_id", ""))

    bid_ok = False
    bid_detail = ""
    try:
        norm_fund_bid = validate_balance_id(fund_bid)
        norm_rel_bid = validate_balance_id(rel_bid)
        norm_rlock_bid = validate_balance_id(rlock_bid)
        norm_rclaim_bid = validate_balance_id(rclaim_bid)
        if norm_fund_bid != norm_rel_bid:
            bid_detail = "escrow_fund and escrow_release balance_id mismatch"
        elif norm_rlock_bid != norm_rclaim_bid:
            bid_detail = "escrow_refund_lock and escrow_refund_claim balance_id mismatch"
        elif norm_fund_bid == norm_rlock_bid:
            bid_detail = "Release and refund escrows must have distinct ClaimableBalance IDs"
        else:
            bid_ok = True
            bid_detail = (
                f"ClaimableBalance IDs verified & linked (release={norm_fund_bid[:16]}..., "
                f"refund={norm_rlock_bid[:16]}...)"
            )
    except EscrowValidationError as exc:
        bid_detail = str(exc)

    checks.append(
        VerificationCheck(
            name="claimable_balance_linkage",
            passed=bid_ok,
            detail=bid_detail,
            severity="info" if bid_ok else "error",
        )
    )

    # 6. Ledger monotonicity
    escrow_steps = ("escrow_fund", "escrow_release", "escrow_refund_lock", "escrow_refund_claim")
    ledgers: list[tuple[str, int]] = []
    ledger_err = ""
    for step in escrow_steps:
        val = (txs.get(step) or {}).get("ledger")
        if not isinstance(val, int) or val <= 0:
            ledger_err = f"{step}: invalid or missing ledger number ({val!r})"
            break
        ledgers.append((step, val))
    if not ledger_err:
        for i in range(1, len(ledgers)):
            if ledgers[i][1] < ledgers[i - 1][1]:
                ledger_err = (
                    f"Ledger regression: {ledgers[i][0]} ({ledgers[i][1]}) < "
                    f"{ledgers[i - 1][0]} ({ledgers[i - 1][1]})"
                )
                break
    ledger_ok = not ledger_err
    checks.append(
        VerificationCheck(
            name="ledger_monotonicity",
            passed=ledger_ok,
            detail=(
                "Monotonic escrow ledger sequence: "
                + " -> ".join(f"{s}@{n}" for s, n in ledgers)
                if ledger_ok
                else ledger_err
            ),
            severity="info" if ledger_ok else "error",
        )
    )

    # 7. Stroop-level balance conservation & fee accounting
    c_before = _safe_decimal(accounts.get("client_balance_before_xlm"))
    c_after = _safe_decimal(accounts.get("client_balance_after_xlm"))
    a_before = _safe_decimal(accounts.get("agent_balance_before_xlm"))
    a_after = _safe_decimal(accounts.get("agent_balance_after_xlm"))
    rel_amt = _safe_decimal((txs.get("escrow_release") or {}).get("amount_xlm"))
    ref_amt = _safe_decimal((txs.get("escrow_refund_claim") or {}).get("amount_xlm"))
    fund_amt = _safe_decimal((txs.get("escrow_fund") or {}).get("amount_xlm"))
    rlock_amt = _safe_decimal((txs.get("escrow_refund_lock") or {}).get("amount_xlm"))

    math_ok = False
    math_detail = ""
    client_delta = Decimal("0")
    agent_delta = Decimal("0")
    client_fee = Decimal("0")
    agent_fee = Decimal("0")

    if None in (c_before, c_after, a_before, a_after, rel_amt, ref_amt, fund_amt, rlock_amt):
        math_detail = "Missing or invalid decimal balance/amount fields"
    else:
        assert (
            c_before is not None
            and c_after is not None
            and a_before is not None
            and a_after is not None
            and rel_amt is not None
            and ref_amt is not None
            and fund_amt is not None
            and rlock_amt is not None
        )
        client_delta = c_after - c_before
        agent_delta = a_after - a_before
        client_fee = (-rel_amt) - client_delta
        agent_fee = rel_amt - agent_delta

        if fund_amt != rel_amt:
            math_detail = f"escrow_fund ({fund_amt}) != escrow_release ({rel_amt})"
        elif rlock_amt != ref_amt:
            math_detail = f"escrow_refund_lock ({rlock_amt}) != escrow_refund_claim ({ref_amt})"
        elif not (Decimal("0") < client_fee <= _MAX_REASONABLE_FEE_XLM):
            math_detail = f"Unexpected client fee implied by balance delta: {client_fee} XLM"
        elif not (Decimal("0") < agent_fee <= _MAX_REASONABLE_FEE_XLM):
            math_detail = f"Unexpected agent fee implied by balance delta: {agent_fee} XLM"
        else:
            math_ok = True
            math_detail = (
                f"Stroop conservation verified: client delta {client_delta:.7f} XLM "
                f"(-{rel_amt:.7f} escrow - {client_fee:.7f} fees), agent delta "
                f"+{agent_delta:.7f} XLM (+{rel_amt:.7f} escrow - {agent_fee:.7f} fee)"
            )

    checks.append(
        VerificationCheck(
            name="stroop_balance_conservation",
            passed=math_ok,
            detail=math_detail,
            severity="info" if math_ok else "error",
        )
    )

    # 8. State-machine reconstruction check
    escrows_data: list[dict[str, Any]] = []
    sm_ok = False
    sm_detail = ""
    if keys_ok and tx_ok and bid_ok:
        try:
            contracts = EscrowContract.from_receipts(receipts)
            escrows_data = [c.to_dict() for c in contracts]
            sm_ok = len(contracts) == 2 and all(c.is_terminal for c in contracts)
            sm_detail = (
                f"Reconstructed {len(contracts)} terminal escrow contracts: "
                + ", ".join(f"{c.escrow_id}={c.state.value}" for c in contracts)
            )
        except Exception as exc:
            sm_detail = f"State machine reconstruction failed: {exc}"
    else:
        sm_detail = "Skipped state machine reconstruction due to prior structural failures"

    checks.append(
        VerificationCheck(
            name="state_machine_reconstruction",
            passed=sm_ok,
            detail=sm_detail,
            severity="info" if sm_ok else "error",
        )
    )

    all_passed = all(c.passed for c in checks)
    summary = {
        "total_transactions": len(normalized_txs),
        "client_public": client_pub,
        "agent_public": agent_pub,
        "client_balance_before_xlm": str(accounts.get("client_balance_before_xlm", "")),
        "client_balance_after_xlm": str(accounts.get("client_balance_after_xlm", "")),
        "agent_balance_before_xlm": str(accounts.get("agent_balance_before_xlm", "")),
        "agent_balance_after_xlm": str(accounts.get("agent_balance_after_xlm", "")),
        "escrow_released_xlm": f"{rel_amt:.7f}" if rel_amt is not None else "0.0000000",
        "escrow_refunded_xlm": f"{ref_amt:.7f}" if ref_amt is not None else "0.0000000",
        "client_net_delta_xlm": f"{client_delta:.7f}",
        "agent_net_delta_xlm": f"{agent_delta:.7f}",
        "client_fees_xlm": f"{client_fee:.7f}",
        "agent_fees_xlm": f"{agent_fee:.7f}",
    }

    return ReceiptAuditReport(
        valid=all_passed,
        network=network,
        horizon_url=horizon_url,
        timestamp_utc=timestamp_utc,
        checks=checks,
        summary=summary,
        transactions=normalized_txs,
        escrows=escrows_data,
    )


def verify_receipts_live(
    receipts: dict[str, Any],
    timeout_seconds: float = 15.0,
    proxy_url: str | None = None,
) -> ReceiptAuditReport:
    """Run offline checks first, then confirm every transaction on live Horizon."""
    report = verify_receipts_offline(receipts)
    txs = receipts.get("transactions", {})
    live_errors: list[str] = []
    confirmed = 0

    with httpx.Client(proxy=proxy_url, timeout=timeout_seconds) as client:
        for step in EXPECTED_TX_ORDER:
            rec = txs.get(step, {})
            url = rec.get("horizon_tx_url")
            if not url:
                live_errors.append(f"{step}: missing horizon_tx_url")
                continue
            try:
                resp = client.get(str(url))
                resp.raise_for_status()
                payload = resp.json()
                if payload.get("hash") != rec.get("tx_hash"):
                    live_errors.append(f"{step}: Horizon hash mismatch")
                elif payload.get("successful") is not True:
                    live_errors.append(f"{step}: Horizon successful != true")
                else:
                    confirmed += 1
            except Exception as exc:
                live_errors.append(f"{step}: {exc}")

    live_ok = confirmed == len(EXPECTED_TX_ORDER) and not live_errors
    verified_at = utc_now_iso()
    report.summary["live_verified_at_utc"] = verified_at
    report.summary["live_confirmed_transactions"] = confirmed
    report.checks.append(
        VerificationCheck(
            name="horizon_live_confirmation",
            passed=live_ok,
            detail=(
                f"Confirmed {confirmed}/{len(EXPECTED_TX_ORDER)} transactions successful on live Horizon at {verified_at}"
                if live_ok
                else "; ".join(live_errors)
            ),
            severity="info" if live_ok else "error",
        )
    )
    report.valid = report.valid and live_ok
    return report
