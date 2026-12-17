from __future__ import annotations

import json
from decimal import Decimal
from pathlib import Path
import sys

import pytest
from stellar_sdk import Keypair, StrKey

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from stellar_agent_escrow.state_machine import (
    EscrowContract,
    EscrowState,
    EscrowTimeoutError,
    EscrowValidationError,
    InvalidTransitionError,
    balance_id_to_strkey,
)


def _pair() -> tuple[str, str]:
    # Ephemeral public keys generated in memory; secret seeds never retained.
    return Keypair.random().public_key, Keypair.random().public_key


def _tx(ch: str) -> str:
    return ch * 64


def _bal(ch: str) -> str:
    return "00000000" + (ch * 64)


def test_happy_path_release_and_json_roundtrip():
    client, agent = _pair()
    c = EscrowContract(
        escrow_id="escrow-1",
        client_public=client,
        agent_public=agent,
        amount_xlm=Decimal("25"),
        timeout_seconds=3600,
    )
    assert c.state == EscrowState.PENDING
    assert not c.is_terminal

    c.fund(tx_hash=_tx("a"), balance_id=_bal("1"))
    assert c.state == EscrowState.FUNDED

    c.verify(proof_digest="sha256:deadbeef1234")
    assert c.state == EscrowState.VERIFIED

    c.release(tx_hash=_tx("b"))
    assert c.state == EscrowState.RELEASED
    assert c.is_terminal
    assert len(c.history) == 3

    raw = c.to_json()
    rehydrated = EscrowContract.from_dict(json.loads(raw))
    assert rehydrated.state == EscrowState.RELEASED
    assert rehydrated.amount_xlm == Decimal("25.0000000")
    assert [e.action for e in rehydrated.history] == ["FUND", "VERIFY", "RELEASE"]


def test_timeout_refund_guards_premature_claim():
    client, agent = _pair()
    c = EscrowContract(
        escrow_id="escrow-timeout",
        client_public=client,
        agent_public=agent,
        amount_xlm=Decimal("10"),
        timeout_seconds=3600,
    )
    c.fund(tx_hash=_tx("c"), balance_id=_bal("2"), funded_at_utc="2026-12-17T00:00:00+00:00")

    with pytest.raises(EscrowTimeoutError, match="Timeout not reached"):
        c.refund(
            tx_hash=_tx("d"),
            refunded_at_utc="2026-12-17T00:30:00+00:00",
        )
    assert c.state == EscrowState.FUNDED

    c.refund(
        tx_hash=_tx("d"),
        refunded_at_utc="2026-12-17T01:00:00+00:00",
    )
    assert c.state == EscrowState.REFUNDED
    assert c.is_terminal


def test_dispute_resolution_paths():
    client, agent = _pair()
    # Dispute -> Refund
    c1 = EscrowContract(
        escrow_id="escrow-d1",
        client_public=client,
        agent_public=agent,
        amount_xlm=Decimal("10"),
    )
    c1.fund(tx_hash=_tx("1"), balance_id=_bal("a"))
    c1.dispute(reason="Deliverable hash mismatch", actor=client)
    assert c1.state == EscrowState.DISPUTED
    c1.refund(tx_hash=_tx("2"), enforce_timeout=True)
    assert c1.state == EscrowState.REFUNDED

    # Verified -> Dispute -> Release (arbiter overrides in favor of agent)
    c2 = EscrowContract(
        escrow_id="escrow-d2",
        client_public=client,
        agent_public=agent,
        amount_xlm=Decimal("15"),
    )
    c2.fund(tx_hash=_tx("3"), balance_id=_bal("b"))
    c2.verify(proof_digest="sha256:cafebabe9999")
    c2.dispute(reason="Late challenge", actor=client)
    c2.release(tx_hash=_tx("4"), note="Dispute resolved in agent favor")
    assert c2.state == EscrowState.RELEASED


def test_invalid_transitions_rejected():
    client, agent = _pair()
    c = EscrowContract(
        escrow_id="escrow-bad",
        client_public=client,
        agent_public=agent,
        amount_xlm=Decimal("5"),
    )
    with pytest.raises(InvalidTransitionError):
        c.verify(proof_digest="sha256:12345678")
    with pytest.raises(InvalidTransitionError):
        c.release(tx_hash=_tx("e"))

    c.fund(tx_hash=_tx("e"), balance_id=_bal("3"))
    c.verify(proof_digest="sha256:12345678")
    c.release(tx_hash=_tx("f"))

    with pytest.raises(InvalidTransitionError):
        c.refund(tx_hash=_tx("0"), enforce_timeout=False)
    with pytest.raises(InvalidTransitionError):
        c.dispute(reason="Too late", actor=client)


def test_validation_guards_reject_secrets_and_bad_inputs():
    ephemeral = Keypair.random()
    other = Keypair.random().public_key

    with pytest.raises(EscrowValidationError, match="never a secret seed"):
        EscrowContract("e1", ephemeral.secret, other, Decimal("10"))

    with pytest.raises(EscrowValidationError, match="distinct"):
        EscrowContract("e2", ephemeral.public_key, ephemeral.public_key, Decimal("10"))

    with pytest.raises(EscrowValidationError, match="positive"):
        EscrowContract("e3", ephemeral.public_key, other, Decimal("0"))

    c = EscrowContract("e4", ephemeral.public_key, other, Decimal("10"))
    with pytest.raises(EscrowValidationError, match="transaction hash"):
        c.fund(tx_hash="not-a-hash", balance_id=_bal("1"))

    strkey_bal = balance_id_to_strkey(_bal("4"))
    assert StrKey.is_valid_claimable_balance(strkey_bal)
    c.fund(tx_hash=_tx("a"), balance_id=strkey_bal)
    assert c.balance_id == _bal("4")


def test_from_receipts_reconstructs_real_testnet_contracts():
    receipts = json.loads((ROOT / "stellar_testnet_receipts.json").read_text(encoding="utf-8"))
    contracts = EscrowContract.from_receipts(receipts)
    assert len(contracts) == 2
    assert contracts[0].state == EscrowState.RELEASED
    assert contracts[0].amount_xlm == Decimal("25.0000000")
    assert contracts[1].state == EscrowState.REFUNDED
    assert contracts[1].amount_xlm == Decimal("10.0000000")
