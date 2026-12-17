from __future__ import annotations

from pathlib import Path
import sys

import pytest
from stellar_sdk import Keypair

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from stellar_agent_escrow.predicates import (
    EscrowPredicatePolicy,
    build_claimants,
    build_escrow_predicates,
    describe_predicate_xdr,
    evaluate_claim_eligibility,
)
from stellar_agent_escrow.state_machine import EscrowValidationError


def test_default_relative_predicates_and_xdr_roundtrip():
    agent_pred, client_pred = build_escrow_predicates(timeout_seconds=3600)
    agent_desc = describe_predicate_xdr(agent_pred)
    client_desc = describe_predicate_xdr(client_pred)

    assert agent_desc["xdr_type"] == "CLAIM_PREDICATE_UNCONDITIONAL"
    assert agent_desc["roundtrip_valid"] is True
    assert client_desc["xdr_type"] == "CLAIM_PREDICATE_NOT"
    assert client_desc["roundtrip_valid"] is True


def test_absolute_and_bounded_claim_window_predicates():
    agent_pred, client_pred = build_escrow_predicates(
        timeout_seconds=3600,
        claim_window_seconds=1800,
        dispute_grace_seconds=300,
        mode="absolute",
        created_unix=1797500000,
    )
    agent_desc = describe_predicate_xdr(agent_pred)
    client_desc = describe_predicate_xdr(client_pred)

    assert agent_desc["xdr_type"] == "CLAIM_PREDICATE_BEFORE_ABSOLUTE_TIME"
    assert agent_desc["roundtrip_valid"] is True
    assert client_desc["xdr_type"] == "CLAIM_PREDICATE_NOT"
    assert client_desc["roundtrip_valid"] is True


def test_policy_validation_errors():
    with pytest.raises(EscrowValidationError):
        EscrowPredicatePolicy(timeout_seconds=0)

    with pytest.raises(EscrowValidationError):
        EscrowPredicatePolicy(timeout_seconds=3600, mode="absolute", created_unix=None)

    with pytest.raises(EscrowValidationError):
        EscrowPredicatePolicy(timeout_seconds=600, claim_window_seconds=700)

    with pytest.raises(EscrowValidationError):
        EscrowPredicatePolicy(timeout_seconds=600, dispute_grace_seconds=-1)


def test_evaluate_claim_and_refund_eligibility():
    policy = EscrowPredicatePolicy(
        timeout_seconds=3600,
        claim_window_seconds=1800,
        dispute_grace_seconds=600,
    )
    # Client refund locked until 4200s
    early = evaluate_claim_eligibility(policy, 3600, "client_refund")
    assert early.eligible is False
    assert early.remaining_seconds == 600

    ready = evaluate_claim_eligibility(policy, 4200, "client_refund")
    assert ready.eligible is True
    assert ready.remaining_seconds == 0

    # Agent bounded claim window [0, 1800)
    in_window = evaluate_claim_eligibility(policy, 1799, "agent")
    assert in_window.eligible is True
    assert in_window.remaining_seconds == 1

    expired = evaluate_claim_eligibility(policy, 1800, "agent")
    assert expired.eligible is False


def test_build_claimants_validates_keys():
    kp1 = Keypair.random()
    kp2 = Keypair.random()
    claimants = build_claimants(kp1.public_key, kp2.public_key)
    assert len(claimants) == 2
    assert claimants[0].destination == kp1.public_key
    assert claimants[1].destination == kp2.public_key

    with pytest.raises(EscrowValidationError, match="never a secret seed"):
        build_claimants(kp1.secret, kp2.public_key)
