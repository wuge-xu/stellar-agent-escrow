"""Deterministic escrow state machine for Stellar agent payments.

Lifecycle:
    PENDING -> FUNDED -> VERIFIED -> RELEASED / DISPUTED / REFUNDED
    FUNDED  -> DISPUTED / REFUNDED (timeout)
    DISPUTED -> RELEASED / REFUNDED

All Stellar keys stored on contracts are Ed25519 public keys (`G...`) only.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation, ROUND_DOWN
from enum import Enum
from typing import Any

from stellar_sdk import StrKey

_TX_HASH_RE = re.compile(r"^[0-9a-f]{64}$")
_HEX_BALANCE_ID_RE = re.compile(r"^[0-9a-f]{72}$")
_STROOP_QUANT = Decimal("0.0000001")


class EscrowError(ValueError):
    """Base error for deterministic escrow state machine failures."""


class InvalidTransitionError(EscrowError):
    """Raised when an illegal state transition is attempted."""


class EscrowValidationError(EscrowError):
    """Raised when contract parameters or cryptographic identifiers are invalid."""


class EscrowTimeoutError(EscrowError):
    """Raised when a timeout-guarded refund is attempted before expiry."""


class EscrowState(str, Enum):
    """Deterministic states of a Stellar agent escrow contract."""

    PENDING = "PENDING"
    FUNDED = "FUNDED"
    VERIFIED = "VERIFIED"
    RELEASED = "RELEASED"
    DISPUTED = "DISPUTED"
    REFUNDED = "REFUNDED"


TERMINAL_STATES: frozenset[EscrowState] = frozenset({EscrowState.RELEASED, EscrowState.REFUNDED})

ALLOWED_TRANSITIONS: dict[EscrowState, frozenset[EscrowState]] = {
    EscrowState.PENDING: frozenset({EscrowState.FUNDED}),
    EscrowState.FUNDED: frozenset({EscrowState.VERIFIED, EscrowState.DISPUTED, EscrowState.REFUNDED}),
    EscrowState.VERIFIED: frozenset({EscrowState.RELEASED, EscrowState.DISPUTED}),
    EscrowState.DISPUTED: frozenset({EscrowState.RELEASED, EscrowState.REFUNDED}),
    EscrowState.RELEASED: frozenset(),
    EscrowState.REFUNDED: frozenset(),
}


def utc_now_iso() -> str:
    """Return current UTC timestamp in ISO-8601 format."""
    return datetime.now(timezone.utc).isoformat()


def parse_utc_iso(ts: str) -> datetime:
    """Parse an ISO-8601 UTC timestamp string into a timezone-aware datetime."""
    dt = datetime.fromisoformat(ts)
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def validate_public_key(address: str, role: str = "account") -> str:
    """Validate that an address is a Stellar Ed25519 public key (`G...`) and never a secret seed."""
    if not isinstance(address, str) or not address:
        raise EscrowValidationError(f"{role} public key must be a non-empty string")
    if StrKey.is_valid_ed25519_secret_seed(address):
        raise EscrowValidationError(f"{role} must be a public key (G...), never a secret seed")
    if not StrKey.is_valid_ed25519_public_key(address):
        raise EscrowValidationError(f"Invalid Stellar Ed25519 public key for {role}: {address}")
    return address


def validate_tx_hash(tx_hash: str) -> str:
    """Validate a 64-char lowercase hex Stellar transaction hash."""
    if not isinstance(tx_hash, str) or not _TX_HASH_RE.fullmatch(tx_hash.strip().lower()):
        raise EscrowValidationError(f"Invalid Stellar transaction hash: {tx_hash!r}")
    return tx_hash.strip().lower()


def validate_balance_id(balance_id: str) -> str:
    """Validate a Stellar ClaimableBalance ID (72-char hex or SEP-23 StrKey `B...`)."""
    if not isinstance(balance_id, str) or not balance_id.strip():
        raise EscrowValidationError("balance_id must be a non-empty string")
    cleaned = balance_id.strip()
    if _HEX_BALANCE_ID_RE.fullmatch(cleaned.lower()):
        return cleaned.lower()
    if StrKey.is_valid_claimable_balance(cleaned):
        decoded = StrKey.decode_claimable_balance(cleaned)  # 1-byte type + 32-byte hash
        return ("000000" + decoded.hex()).lower()
    raise EscrowValidationError(f"Invalid Stellar ClaimableBalance ID: {balance_id!r}")


def balance_id_to_strkey(balance_id_hex: str) -> str:
    """Convert a canonical 72-char hex ClaimableBalance ID to SEP-23 StrKey (`B...`)."""
    norm = validate_balance_id(balance_id_hex)
    raw36 = bytes.fromhex(norm)
    # Horizon encodes ClaimableBalanceIDType as 4-byte uint32; SEP-23 StrKey uses 1-byte type + 32-byte hash
    return StrKey.encode_claimable_balance(raw36[3:])


def normalize_xlm_amount(amount: str | int | float | Decimal) -> Decimal:
    """Parse and normalize a positive XLM amount to 7-decimal stroop precision."""
    try:
        dec = Decimal(str(amount))
    except (InvalidOperation, ValueError) as exc:
        raise EscrowValidationError(f"Invalid XLM amount: {amount!r}") from exc
    if not dec.is_finite() or dec <= Decimal("0"):
        raise EscrowValidationError(f"Escrow amount must be positive, got {amount!r}")
    quantized = dec.quantize(_STROOP_QUANT, rounding=ROUND_DOWN)
    if quantized <= Decimal("0"):
        raise EscrowValidationError(f"Escrow amount below 1 stroop: {amount!r}")
    return quantized


@dataclass(frozen=True)
class TransitionEvent:
    """Immutable audit record of a single escrow state transition."""

    seq: int
    from_state: EscrowState
    to_state: EscrowState
    actor: str
    action: str
    timestamp_utc: str
    tx_hash: str | None = None
    note: str = ""
    metadata: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "seq": self.seq,
            "from_state": self.from_state.value,
            "to_state": self.to_state.value,
            "actor": self.actor,
            "action": self.action,
            "timestamp_utc": self.timestamp_utc,
            "tx_hash": self.tx_hash,
            "note": self.note,
            "metadata": dict(self.metadata),
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> TransitionEvent:
        return cls(
            seq=int(data["seq"]),
            from_state=EscrowState(data["from_state"]),
            to_state=EscrowState(data["to_state"]),
            actor=str(data["actor"]),
            action=str(data["action"]),
            timestamp_utc=str(data["timestamp_utc"]),
            tx_hash=data.get("tx_hash"),
            note=str(data.get("note", "")),
            metadata=dict(data.get("metadata", {})),
        )


@dataclass
class EscrowContract:
    """Deterministic escrow contract enforcing valid lifecycle transitions and timeout rules."""

    escrow_id: str
    client_public: str
    agent_public: str
    amount_xlm: Decimal
    timeout_seconds: int = 3600
    asset_code: str = "XLM"
    created_at_utc: str = field(default_factory=utc_now_iso)
    state: EscrowState = EscrowState.PENDING
    balance_id: str | None = None
    funded_at_utc: str | None = None
    proof_digest: str | None = None
    dispute_reason: str | None = None
    resolution_note: str | None = None
    history: list[TransitionEvent] = field(default_factory=list)

    def __post_init__(self) -> None:
        if not self.escrow_id or not isinstance(self.escrow_id, str):
            raise EscrowValidationError("escrow_id must be a non-empty string")
        self.client_public = validate_public_key(self.client_public, role="client")
        self.agent_public = validate_public_key(self.agent_public, role="agent")
        if self.client_public == self.agent_public:
            raise EscrowValidationError("client_public and agent_public must be distinct accounts")
        self.amount_xlm = normalize_xlm_amount(self.amount_xlm)
        if not isinstance(self.timeout_seconds, int) or self.timeout_seconds <= 0:
            raise EscrowValidationError(
                f"timeout_seconds must be a positive integer, got {self.timeout_seconds!r}"
            )
        if isinstance(self.state, str):
            self.state = EscrowState(self.state)
        if self.balance_id is not None:
            self.balance_id = validate_balance_id(self.balance_id)

    @property
    def is_terminal(self) -> bool:
        return self.state in TERMINAL_STATES

    def _assert_can_transition(self, target: EscrowState) -> None:
        allowed = ALLOWED_TRANSITIONS.get(self.state, frozenset())
        if target not in allowed:
            raise InvalidTransitionError(
                f"Cannot transition escrow '{self.escrow_id}' from {self.state.value} to {target.value}"
            )

    def _record_transition(
        self,
        target: EscrowState,
        actor: str,
        action: str,
        timestamp_utc: str | None = None,
        tx_hash: str | None = None,
        note: str = "",
        metadata: dict[str, Any] | None = None,
    ) -> TransitionEvent:
        self._assert_can_transition(target)
        event = TransitionEvent(
            seq=len(self.history) + 1,
            from_state=self.state,
            to_state=target,
            actor=actor,
            action=action,
            timestamp_utc=timestamp_utc or utc_now_iso(),
            tx_hash=tx_hash,
            note=note,
            metadata=metadata or {},
        )
        self.state = target
        self.history.append(event)
        return event

    def fund(
        self,
        tx_hash: str,
        balance_id: str,
        actor: str | None = None,
        funded_at_utc: str | None = None,
        note: str = "CreateClaimableBalance locked on Stellar",
    ) -> TransitionEvent:
        """Transition PENDING -> FUNDED once ClaimableBalance creation is confirmed."""
        clean_hash = validate_tx_hash(tx_hash)
        clean_balance_id = validate_balance_id(balance_id)
        ts = funded_at_utc or utc_now_iso()
        actor_key = validate_public_key(actor or self.client_public, role="funder")
        event = self._record_transition(
            EscrowState.FUNDED,
            actor=actor_key,
            action="FUND",
            timestamp_utc=ts,
            tx_hash=clean_hash,
            note=note,
            metadata={"balance_id": clean_balance_id, "amount_xlm": f"{self.amount_xlm:.7f}"},
        )
        self.balance_id = clean_balance_id
        self.funded_at_utc = ts
        return event

    def verify(
        self,
        proof_digest: str,
        actor: str | None = None,
        verified_at_utc: str | None = None,
        note: str = "Deliverable attestation verified",
    ) -> TransitionEvent:
        """Transition FUNDED -> VERIFIED after agent deliverable/receipt check passes."""
        if not isinstance(proof_digest, str) or len(proof_digest.strip()) < 8:
            raise EscrowValidationError("proof_digest must be at least 8 characters")
        actor_key = validate_public_key(actor or self.client_public, role="verifier")
        digest = proof_digest.strip()
        event = self._record_transition(
            EscrowState.VERIFIED,
            actor=actor_key,
            action="VERIFY",
            timestamp_utc=verified_at_utc,
            note=note,
            metadata={"proof_digest": digest},
        )
        self.proof_digest = digest
        return event

    def release(
        self,
        tx_hash: str,
        actor: str | None = None,
        released_at_utc: str | None = None,
        note: str = "ClaimClaimableBalance released to agent",
    ) -> TransitionEvent:
        """Transition VERIFIED (or resolved DISPUTED) -> RELEASED."""
        clean_hash = validate_tx_hash(tx_hash)
        actor_key = validate_public_key(actor or self.agent_public, role="claimer")
        event = self._record_transition(
            EscrowState.RELEASED,
            actor=actor_key,
            action="RELEASE",
            timestamp_utc=released_at_utc,
            tx_hash=clean_hash,
            note=note,
            metadata={"balance_id": self.balance_id, "amount_xlm": f"{self.amount_xlm:.7f}"},
        )
        if self.dispute_reason and not self.resolution_note:
            self.resolution_note = note
        return event

    def dispute(
        self,
        reason: str,
        actor: str,
        disputed_at_utc: str | None = None,
    ) -> TransitionEvent:
        """Transition FUNDED or VERIFIED -> DISPUTED with a mandatory audit reason."""
        if not isinstance(reason, str) or not reason.strip():
            raise EscrowValidationError("Dispute reason must be a non-empty string")
        actor_key = validate_public_key(actor, role="disputant")
        if actor_key not in {self.client_public, self.agent_public}:
            raise EscrowValidationError("Only client or agent may raise an escrow dispute")
        clean_reason = reason.strip()
        event = self._record_transition(
            EscrowState.DISPUTED,
            actor=actor_key,
            action="DISPUTE",
            timestamp_utc=disputed_at_utc,
            note=clean_reason,
            metadata={"reason": clean_reason},
        )
        self.dispute_reason = clean_reason
        return event

    def refund(
        self,
        tx_hash: str,
        actor: str | None = None,
        refunded_at_utc: str | None = None,
        elapsed_seconds: int | None = None,
        enforce_timeout: bool = True,
        note: str = "ClaimClaimableBalance refunded to client",
    ) -> TransitionEvent:
        """Transition FUNDED (after timeout) or DISPUTED -> REFUNDED."""
        clean_hash = validate_tx_hash(tx_hash)
        actor_key = validate_public_key(actor or self.client_public, role="refunder")
        ts = refunded_at_utc or utc_now_iso()

        if self.state == EscrowState.FUNDED and enforce_timeout:
            if elapsed_seconds is None:
                if self.funded_at_utc is None:
                    raise EscrowTimeoutError("Missing funded_at_utc to evaluate timeout")
                delta = parse_utc_iso(ts) - parse_utc_iso(self.funded_at_utc)
                elapsed_seconds = int(delta.total_seconds())
            if elapsed_seconds < self.timeout_seconds:
                remaining = self.timeout_seconds - elapsed_seconds
                raise EscrowTimeoutError(
                    f"Timeout not reached for direct refund: elapsed={elapsed_seconds}s < "
                    f"timeout={self.timeout_seconds}s ({remaining}s remaining)"
                )

        event = self._record_transition(
            EscrowState.REFUNDED,
            actor=actor_key,
            action="REFUND",
            timestamp_utc=ts,
            tx_hash=clean_hash,
            note=note,
            metadata={
                "balance_id": self.balance_id,
                "amount_xlm": f"{self.amount_xlm:.7f}",
                "elapsed_seconds": elapsed_seconds,
            },
        )
        if self.dispute_reason and not self.resolution_note:
            self.resolution_note = note
        return event

    def to_dict(self) -> dict[str, Any]:
        """Serialize contract state and full transition audit log to a JSON-safe dict."""
        return {
            "escrow_id": self.escrow_id,
            "client_public": self.client_public,
            "agent_public": self.agent_public,
            "amount_xlm": f"{self.amount_xlm:.7f}",
            "asset_code": self.asset_code,
            "timeout_seconds": self.timeout_seconds,
            "created_at_utc": self.created_at_utc,
            "state": self.state.value,
            "balance_id": self.balance_id,
            "funded_at_utc": self.funded_at_utc,
            "proof_digest": self.proof_digest,
            "dispute_reason": self.dispute_reason,
            "resolution_note": self.resolution_note,
            "history": [evt.to_dict() for evt in self.history],
        }

    def to_json(self, indent: int = 2) -> str:
        """Serialize contract to formatted JSON string."""
        return json.dumps(self.to_dict(), indent=indent, ensure_ascii=False)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> EscrowContract:
        """Rehydrate an EscrowContract from a serialized dictionary."""
        history = [TransitionEvent.from_dict(item) for item in data.get("history", [])]
        return cls(
            escrow_id=str(data["escrow_id"]),
            client_public=str(data["client_public"]),
            agent_public=str(data["agent_public"]),
            amount_xlm=Decimal(str(data["amount_xlm"])),
            timeout_seconds=int(data.get("timeout_seconds", 3600)),
            asset_code=str(data.get("asset_code", "XLM")),
            created_at_utc=str(data["created_at_utc"]),
            state=EscrowState(data["state"]),
            balance_id=data.get("balance_id"),
            funded_at_utc=data.get("funded_at_utc"),
            proof_digest=data.get("proof_digest"),
            dispute_reason=data.get("dispute_reason"),
            resolution_note=data.get("resolution_note"),
            history=history,
        )

    @classmethod
    def from_receipts(cls, receipts: dict[str, Any]) -> list[EscrowContract]:
        """Reconstruct deterministic EscrowContract instances from a receipts bundle."""
        accounts = receipts["accounts"]
        txs = receipts["transactions"]
        ts = str(receipts.get("timestamp_utc") or utc_now_iso())
        client_pub = str(accounts["client_public"])
        agent_pub = str(accounts["agent_public"])
        contracts: list[EscrowContract] = []

        if "escrow_fund" in txs and "escrow_release" in txs:
            fund = txs["escrow_fund"]
            rel = txs["escrow_release"]
            release_contract = cls(
                escrow_id="escrow-release-25xlm",
                client_public=client_pub,
                agent_public=agent_pub,
                amount_xlm=Decimal(str(fund["amount_xlm"])),
                timeout_seconds=3600,
                created_at_utc=ts,
            )
            release_contract.fund(
                tx_hash=str(fund["tx_hash"]),
                balance_id=str(fund["balance_id"]),
                funded_at_utc=ts,
                note=f"Funded on ledger {fund.get('ledger')}",
            )
            release_contract.verify(
                proof_digest=f"horizon-tx:{rel['tx_hash'][:16]}",
                actor=client_pub,
                verified_at_utc=ts,
                note="Agent deliverable verified before ClaimClaimableBalance",
            )
            release_contract.release(
                tx_hash=str(rel["tx_hash"]),
                actor=agent_pub,
                released_at_utc=ts,
                note=f"Claimed by agent on ledger {rel.get('ledger')}",
            )
            contracts.append(release_contract)

        if "escrow_refund_lock" in txs and "escrow_refund_claim" in txs:
            rlock = txs["escrow_refund_lock"]
            rclaim = txs["escrow_refund_claim"]
            refund_contract = cls(
                escrow_id="escrow-refund-10xlm",
                client_public=client_pub,
                agent_public=agent_pub,
                amount_xlm=Decimal(str(rlock["amount_xlm"])),
                timeout_seconds=3600,
                created_at_utc=ts,
            )
            refund_contract.fund(
                tx_hash=str(rlock["tx_hash"]),
                balance_id=str(rlock["balance_id"]),
                funded_at_utc=ts,
                note=f"Refund fallback locked on ledger {rlock.get('ledger')}",
            )
            refund_contract.dispute(
                reason="Task cancelled / expiry fallback triggered",
                actor=client_pub,
                disputed_at_utc=ts,
            )
            refund_contract.refund(
                tx_hash=str(rclaim["tx_hash"]),
                actor=client_pub,
                refunded_at_utc=ts,
                enforce_timeout=False,
                note=f"Reclaimed by client on ledger {rclaim.get('ledger')}",
            )
            contracts.append(refund_contract)

        return contracts
