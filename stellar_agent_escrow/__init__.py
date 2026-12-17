"""Stellar Agent Escrow (`stellar-agent-escrow`).

Deterministic agent payment escrow state machine, Stellar ClaimableBalance
predicate policy engine, Horizon receipt verifier, and zero-key HTML audit
dashboard generator for Stellar Hacks: Full Orbit.
"""

from .dashboard import contains_stellar_secret, generate_audit_html, write_audit_report
from .predicates import (
    EscrowPredicatePolicy,
    PredicateEvaluation,
    build_claimants,
    build_escrow_predicates,
    describe_predicate_xdr,
    evaluate_claim_eligibility,
)
from .state_machine import (
    ALLOWED_TRANSITIONS,
    TERMINAL_STATES,
    EscrowContract,
    EscrowError,
    EscrowState,
    EscrowTimeoutError,
    EscrowValidationError,
    InvalidTransitionError,
    TransitionEvent,
)
from .verifier import (
    ReceiptAuditReport,
    VerificationCheck,
    load_receipts,
    verify_receipts_live,
    verify_receipts_offline,
)

__version__ = "0.2.0"

__all__ = [
    "ALLOWED_TRANSITIONS",
    "EscrowContract",
    "EscrowError",
    "EscrowPredicatePolicy",
    "EscrowState",
    "EscrowTimeoutError",
    "EscrowValidationError",
    "InvalidTransitionError",
    "PredicateEvaluation",
    "ReceiptAuditReport",
    "TERMINAL_STATES",
    "TransitionEvent",
    "VerificationCheck",
    "__version__",
    "build_claimants",
    "build_escrow_predicates",
    "contains_stellar_secret",
    "describe_predicate_xdr",
    "evaluate_claim_eligibility",
    "generate_audit_html",
    "load_receipts",
    "verify_receipts_live",
    "verify_receipts_offline",
    "write_audit_report",
]
