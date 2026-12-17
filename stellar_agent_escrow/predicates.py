"""Stellar ClaimableBalance predicate policy engine and timeout evaluator.

Provides:
- Parameterized predicate policy validation (`relative` or `absolute` time locks)
- Construction of `stellar_sdk.ClaimPredicate` & `Claimant` structures
- Offline claim/refund eligibility checks (e.g. preventing premature refund)
- XDR base64 serialization & roundtrip verification
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Literal

from stellar_sdk import Claimant, ClaimPredicate

from .state_machine import EscrowValidationError, validate_public_key

MAX_TIMEOUT_SECONDS = 365 * 86400  # 1 year upper sanity bound


@dataclass(frozen=True)
class EscrowPredicatePolicy:
    """Policy governing Stellar ClaimableBalance predicates for agent & client."""

    timeout_seconds: int = 3600
    claim_window_seconds: int | None = None
    dispute_grace_seconds: int = 0
    mode: Literal["relative", "absolute"] = "relative"
    created_unix: int | None = None

    def __post_init__(self) -> None:
        self.validate()

    def validate(self) -> None:
        """Validate predicate bounds and mode consistency."""
        if not isinstance(self.timeout_seconds, int) or self.timeout_seconds <= 0:
            raise EscrowValidationError(
                f"timeout_seconds must be a positive int, got {self.timeout_seconds!r}"
            )
        if self.timeout_seconds > MAX_TIMEOUT_SECONDS:
            raise EscrowValidationError(
                f"timeout_seconds ({self.timeout_seconds}) exceeds max {MAX_TIMEOUT_SECONDS}"
            )
        if not isinstance(self.dispute_grace_seconds, int) or self.dispute_grace_seconds < 0:
            raise EscrowValidationError(
                f"dispute_grace_seconds must be >= 0, got {self.dispute_grace_seconds!r}"
            )
        if self.mode not in ("relative", "absolute"):
            raise EscrowValidationError(f"Unsupported predicate mode: {self.mode!r}")
        if self.mode == "absolute" and (
            not isinstance(self.created_unix, int) or self.created_unix <= 0
        ):
            raise EscrowValidationError(
                "created_unix (positive epoch seconds) is required when mode='absolute'"
            )
        if self.claim_window_seconds is not None:
            if not isinstance(self.claim_window_seconds, int) or self.claim_window_seconds <= 0:
                raise EscrowValidationError(
                    f"claim_window_seconds must be positive, got {self.claim_window_seconds!r}"
                )
            if self.claim_window_seconds > self.effective_refund_unlock_seconds:
                raise EscrowValidationError(
                    "claim_window_seconds cannot exceed effective refund unlock horizon"
                )

    @property
    def effective_refund_unlock_seconds(self) -> int:
        """Total relative seconds before client refund predicate evaluates to true."""
        return self.timeout_seconds + self.dispute_grace_seconds

    def to_dict(self) -> dict[str, Any]:
        return {
            "timeout_seconds": self.timeout_seconds,
            "claim_window_seconds": self.claim_window_seconds,
            "dispute_grace_seconds": self.dispute_grace_seconds,
            "mode": self.mode,
            "created_unix": self.created_unix,
            "effective_refund_unlock_seconds": self.effective_refund_unlock_seconds,
        }


@dataclass(frozen=True)
class PredicateEvaluation:
    """Result of evaluating claim or refund eligibility at a given elapsed time."""

    role: str
    eligible: bool
    elapsed_seconds: int
    unlock_at_seconds: int
    remaining_seconds: int
    reason: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "role": self.role,
            "eligible": self.eligible,
            "elapsed_seconds": self.elapsed_seconds,
            "unlock_at_seconds": self.unlock_at_seconds,
            "remaining_seconds": self.remaining_seconds,
            "reason": self.reason,
        }


def build_escrow_predicates(
    timeout_seconds: int = 3600,
    claim_window_seconds: int | None = None,
    dispute_grace_seconds: int = 0,
    mode: Literal["relative", "absolute"] = "relative",
    created_unix: int | None = None,
) -> tuple[ClaimPredicate, ClaimPredicate]:
    """Build `(agent_predicate, client_refund_predicate)` using Stellar ClaimPredicates."""
    policy = EscrowPredicatePolicy(
        timeout_seconds=timeout_seconds,
        claim_window_seconds=claim_window_seconds,
        dispute_grace_seconds=dispute_grace_seconds,
        mode=mode,
        created_unix=created_unix,
    )
    refund_horizon = policy.effective_refund_unlock_seconds

    if policy.mode == "relative":
        if policy.claim_window_seconds is None:
            agent_pred = ClaimPredicate.predicate_unconditional()
        else:
            agent_pred = ClaimPredicate.predicate_before_relative_time(policy.claim_window_seconds)
        client_refund_pred = ClaimPredicate.predicate_not(
            ClaimPredicate.predicate_before_relative_time(refund_horizon)
        )
        return agent_pred, client_refund_pred

    assert policy.created_unix is not None
    refund_deadline_unix = policy.created_unix + refund_horizon
    if policy.claim_window_seconds is None:
        agent_pred = ClaimPredicate.predicate_unconditional()
    else:
        agent_pred = ClaimPredicate.predicate_before_absolute_time(
            policy.created_unix + policy.claim_window_seconds
        )
    client_refund_pred = ClaimPredicate.predicate_not(
        ClaimPredicate.predicate_before_absolute_time(refund_deadline_unix)
    )
    return agent_pred, client_refund_pred


def build_claimants(
    agent_public: str,
    client_public: str,
    policy: EscrowPredicatePolicy | None = None,
) -> list[Claimant]:
    """Validate keys and build `[agent_claimant, client_refund_claimant]`."""
    agent_key = validate_public_key(agent_public, role="agent")
    client_key = validate_public_key(client_public, role="client")
    if agent_key == client_key:
        raise EscrowValidationError("agent_public and client_public must be distinct")

    active_policy = policy or EscrowPredicatePolicy()
    agent_pred, client_refund_pred = build_escrow_predicates(
        timeout_seconds=active_policy.timeout_seconds,
        claim_window_seconds=active_policy.claim_window_seconds,
        dispute_grace_seconds=active_policy.dispute_grace_seconds,
        mode=active_policy.mode,
        created_unix=active_policy.created_unix,
    )
    return [
        Claimant(destination=agent_key, predicate=agent_pred),
        Claimant(destination=client_key, predicate=client_refund_pred),
    ]


def evaluate_claim_eligibility(
    policy: EscrowPredicatePolicy,
    elapsed_seconds: int,
    role: Literal["agent", "client_refund"],
) -> PredicateEvaluation:
    """Deterministically evaluate whether `role` can claim at `elapsed_seconds`."""
    if not isinstance(elapsed_seconds, int) or elapsed_seconds < 0:
        raise EscrowValidationError(
            f"elapsed_seconds must be a non-negative integer, got {elapsed_seconds!r}"
        )

    if role == "client_refund":
        unlock_at = policy.effective_refund_unlock_seconds
        if elapsed_seconds >= unlock_at:
            return PredicateEvaluation(
                role=role,
                eligible=True,
                elapsed_seconds=elapsed_seconds,
                unlock_at_seconds=unlock_at,
                remaining_seconds=0,
                reason=f"Refund unlocked: elapsed {elapsed_seconds}s >= {unlock_at}s",
            )
        remaining = unlock_at - elapsed_seconds
        return PredicateEvaluation(
            role=role,
            eligible=False,
            elapsed_seconds=elapsed_seconds,
            unlock_at_seconds=unlock_at,
            remaining_seconds=remaining,
            reason=f"Refund locked: {remaining}s remaining before timeout ({unlock_at}s)",
        )

    if role == "agent":
        if policy.claim_window_seconds is None:
            return PredicateEvaluation(
                role=role,
                eligible=True,
                elapsed_seconds=elapsed_seconds,
                unlock_at_seconds=0,
                remaining_seconds=0,
                reason="Agent predicate is unconditional",
            )
        if elapsed_seconds < policy.claim_window_seconds:
            return PredicateEvaluation(
                role=role,
                eligible=True,
                elapsed_seconds=elapsed_seconds,
                unlock_at_seconds=0,
                remaining_seconds=policy.claim_window_seconds - elapsed_seconds,
                reason=(
                    f"Agent within claim window ({elapsed_seconds}s < "
                    f"{policy.claim_window_seconds}s)"
                ),
            )
        return PredicateEvaluation(
            role=role,
            eligible=False,
            elapsed_seconds=elapsed_seconds,
            unlock_at_seconds=policy.claim_window_seconds,
            remaining_seconds=0,
            reason=(
                f"Agent claim window expired ({elapsed_seconds}s >= "
                f"{policy.claim_window_seconds}s)"
            ),
        )

    raise EscrowValidationError(f"Unknown claimant role: {role!r}")


def describe_predicate_xdr(predicate: ClaimPredicate) -> dict[str, Any]:
    """Serialize a ClaimPredicate to XDR base64 and verify roundtrip decoding."""
    xdr_obj = predicate.to_xdr_object()
    xdr_b64 = xdr_obj.to_xdr()
    roundtrip = ClaimPredicate.from_xdr_object(xdr_obj)
    return {
        "xdr_type": xdr_obj.type.name,
        "xdr_base64": xdr_b64,
        "roundtrip_valid": roundtrip.to_xdr_object().to_xdr() == xdr_b64,
    }
