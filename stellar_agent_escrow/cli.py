"""Interactive & scriptable CLI entrypoint for `stellar-agent-escrow`."""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from decimal import Decimal
from pathlib import Path
from typing import Sequence

from stellar_sdk import Keypair

from .dashboard import contains_stellar_secret, write_audit_report
from .predicates import (
    EscrowPredicatePolicy,
    build_escrow_predicates,
    describe_predicate_xdr,
    evaluate_claim_eligibility,
)
from .state_machine import EscrowContract, utc_now_iso
from .verifier import load_receipts, verify_receipts_live, verify_receipts_offline

PACKAGE_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_RECEIPTS = PACKAGE_ROOT / "stellar_testnet_receipts.json"
DEFAULT_HTML_OUT = PACKAGE_ROOT / "examples" / "stellar_escrow_audit_report.html"


def _deterministic_hex(seed_label: str, length: int) -> str:
    digest = hashlib.sha256(seed_label.encode("utf-8")).hexdigest()
    while len(digest) < length:
        digest += hashlib.sha256(digest.encode("utf-8")).hexdigest()
    return digest[:length]


def build_simulated_receipts(
    release_amount_xlm: str = "25.0000000",
    refund_amount_xlm: str = "10.0000000",
    timeout_seconds: int = 3600,
) -> dict:
    """Generate a zero-secret simulated 6-tx receipt bundle using ephemeral in-memory keys."""
    # Ephemeral keys stay strictly in memory; only public keys are extracted.
    client_pub = Keypair.random().public_key
    agent_pub = Keypair.random().public_key

    rel_amt = Decimal(release_amount_xlm).quantize(Decimal("0.0000001"))
    ref_amt = Decimal(refund_amount_xlm).quantize(Decimal("0.0000001"))
    if rel_amt <= 0 or ref_amt <= 0:
        raise ValueError("Simulation amounts must be positive")

    fee_stroop = Decimal("0.0000100")
    client_before = Decimal("10000.0000000")
    agent_before = Decimal("10000.0000000")
    client_after = client_before - rel_amt - (fee_stroop * 3)
    agent_after = agent_before + rel_amt - fee_stroop

    horizon_base = "https://horizon-testnet.stellar.org"
    explorer_base = "https://stellar.expert/explorer/testnet/tx"

    def make_tx_hash(step: str) -> str:
        return _deterministic_hex(f"{client_pub}:{agent_pub}:{step}:{rel_amt}:{ref_amt}", 64)

    rel_balance_id = "00000000" + _deterministic_hex(f"rel-bal:{client_pub}:{agent_pub}", 64)
    ref_balance_id = "00000000" + _deterministic_hex(f"ref-bal:{client_pub}:{agent_pub}", 64)

    h_fc = make_tx_hash("friendbot_client")
    h_fa = make_tx_hash("friendbot_agent")
    h_fund = make_tx_hash("escrow_fund")
    h_rel = make_tx_hash("escrow_release")
    h_rlock = make_tx_hash("escrow_refund_lock")
    h_rclaim = make_tx_hash("escrow_refund_claim")

    receipts = {
        "network": "Stellar Testnet (Local Simulation)",
        "horizon_url": horizon_base,
        "timestamp_utc": utc_now_iso(),
        "simulation": True,
        "predicate_timeout_seconds": timeout_seconds,
        "accounts": {
            "client_public": client_pub,
            "agent_public": agent_pub,
            "client_balance_before_xlm": f"{client_before:.7f}",
            "client_balance_after_xlm": f"{client_after:.7f}",
            "agent_balance_before_xlm": f"{agent_before:.7f}",
            "agent_balance_after_xlm": f"{agent_after:.7f}",
        },
        "transactions": {
            "friendbot_client": {
                "account": client_pub,
                "tx_hash": h_fc,
                "ledger": None,
                "horizon_tx_url": f"{horizon_base}/transactions/{h_fc}",
                "explorer_url": f"{explorer_base}/{h_fc}",
            },
            "friendbot_agent": {
                "account": agent_pub,
                "tx_hash": h_fa,
                "ledger": None,
                "horizon_tx_url": f"{horizon_base}/transactions/{h_fa}",
                "explorer_url": f"{explorer_base}/{h_fa}",
            },
            "escrow_fund": {
                "amount_xlm": f"{rel_amt:.7f}",
                "balance_id": rel_balance_id,
                "tx_hash": h_fund,
                "ledger": 7000001,
                "horizon_tx_url": f"{horizon_base}/transactions/{h_fund}",
                "explorer_url": f"{explorer_base}/{h_fund}",
            },
            "escrow_release": {
                "amount_xlm": f"{rel_amt:.7f}",
                "balance_id": rel_balance_id,
                "tx_hash": h_rel,
                "ledger": 7000002,
                "horizon_tx_url": f"{horizon_base}/transactions/{h_rel}",
                "explorer_url": f"{explorer_base}/{h_rel}",
            },
            "escrow_refund_lock": {
                "amount_xlm": f"{ref_amt:.7f}",
                "balance_id": ref_balance_id,
                "tx_hash": h_rlock,
                "ledger": 7000003,
                "horizon_tx_url": f"{horizon_base}/transactions/{h_rlock}",
                "explorer_url": f"{explorer_base}/{h_rlock}",
            },
            "escrow_refund_claim": {
                "amount_xlm": f"{ref_amt:.7f}",
                "balance_id": ref_balance_id,
                "tx_hash": h_rclaim,
                "ledger": 7000004,
                "horizon_tx_url": f"{horizon_base}/transactions/{h_rclaim}",
                "explorer_url": f"{explorer_base}/{h_rclaim}",
            },
        },
    }

    # Drive EscrowContract state machine to verify deterministic transitions
    contracts = EscrowContract.from_receipts(receipts)
    receipts["simulated_escrows"] = [c.to_dict() for c in contracts]
    return receipts


def _cmd_verify(args: argparse.Namespace) -> int:
    receipts = load_receipts(args.receipts)
    report = (
        verify_receipts_live(receipts, proxy_url=args.proxy)
        if args.live
        else verify_receipts_offline(receipts)
    )
    if args.json_out:
        out_path = Path(args.json_out)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(report.to_json(indent=2), encoding="utf-8")

    print(f"Network : {report.network}")
    print(f"Valid   : {report.valid} ({report.passed_count}/{len(report.checks)} checks passed)")
    for chk in report.checks:
        tag = "PASS" if chk.passed else "FAIL"
        print(f"  [{tag}] {chk.name}: {chk.detail}")
    return 0 if report.valid else 1


def _cmd_render_report(args: argparse.Namespace) -> int:
    report = write_audit_report(
        receipts_path=args.receipts,
        out_html=args.out,
        out_json=args.json_out,
        title=args.title,
    )
    print(f"HTML report written to: {Path(args.out).resolve()}")
    if args.json_out:
        print(f"JSON report written to: {Path(args.json_out).resolve()}")
    print(f"Audit status: {'VALID' if report.valid else 'INVALID'} ({report.passed_count}/{len(report.checks)})")
    return 0 if report.valid else 1


def _cmd_simulate(args: argparse.Namespace) -> int:
    receipts = build_simulated_receipts(
        release_amount_xlm=args.amount,
        refund_amount_xlm=args.refund_amount,
        timeout_seconds=args.timeout,
    )
    payload_text = json.dumps(receipts, indent=2, ensure_ascii=False)
    leaked = contains_stellar_secret(payload_text)
    if leaked is not None:
        raise ValueError(f"Secret guard tripped in simulation: {leaked}")

    report = verify_receipts_offline(receipts)
    if args.out_receipts:
        rp = Path(args.out_receipts)
        rp.parent.mkdir(parents=True, exist_ok=True)
        rp.write_text(payload_text, encoding="utf-8")
        print(f"Simulated receipts written to: {rp.resolve()}")

    if args.out_html:
        from .dashboard import generate_audit_html

        html_text = generate_audit_html(
            receipts,
            report=report,
            title="Stellar Agent Escrow — Local Simulation Audit Report",
        )
        hp = Path(args.out_html)
        hp.parent.mkdir(parents=True, exist_ok=True)
        hp.write_text(html_text, encoding="utf-8")
        print(f"Simulated HTML report written to: {hp.resolve()}")

    if not args.out_receipts and not args.out_html:
        print(payload_text)
    else:
        print(
            f"Simulation verified: {report.valid} ({report.passed_count}/{len(report.checks)} checks)"
        )
    return 0 if report.valid else 1


def _cmd_inspect_predicates(args: argparse.Namespace) -> int:
    policy = EscrowPredicatePolicy(
        timeout_seconds=args.timeout,
        claim_window_seconds=args.claim_window,
        dispute_grace_seconds=args.dispute_grace,
        mode=args.mode,
        created_unix=args.created_unix,
    )
    agent_pred, client_pred = build_escrow_predicates(
        timeout_seconds=policy.timeout_seconds,
        claim_window_seconds=policy.claim_window_seconds,
        dispute_grace_seconds=policy.dispute_grace_seconds,
        mode=policy.mode,
        created_unix=policy.created_unix,
    )
    agent_eval = evaluate_claim_eligibility(policy, args.elapsed, "agent")
    client_eval = evaluate_claim_eligibility(policy, args.elapsed, "client_refund")

    output = {
        "policy": policy.to_dict(),
        "agent_predicate": describe_predicate_xdr(agent_pred),
        "client_refund_predicate": describe_predicate_xdr(client_pred),
        "evaluation_at_elapsed_seconds": args.elapsed,
        "agent_eligibility": agent_eval.to_dict(),
        "client_refund_eligibility": client_eval.to_dict(),
    }
    print(json.dumps(output, indent=2, ensure_ascii=False))
    return 0


def _cmd_interactive() -> int:
    print("=== Stellar Agent Escrow — Interactive Console ===")
    print("Zero-key local mode: no .secrets or private keys are read or written.\n")
    menu = (
        "Select an action:\n"
        "  [1] Verify real Testnet receipts offline (stellar_testnet_receipts.json)\n"
        "  [2] Generate static HTML audit report -> examples/stellar_escrow_audit_report.html\n"
        "  [3] Run local zero-key state machine simulation\n"
        "  [4] Inspect ClaimableBalance predicates (timeout=3600s, elapsed=120s vs 3600s)\n"
        "  [5] Exit\n"
    )
    while True:
        print(menu)
        try:
            choice = input("Enter choice [1-5]: ").strip()
        except EOFError:
            return 0

        if choice == "1":
            ns = argparse.Namespace(receipts=str(DEFAULT_RECEIPTS), json_out=None, live=False, proxy=None)
            _cmd_verify(ns)
            print()
        elif choice == "2":
            ns = argparse.Namespace(
                receipts=str(DEFAULT_RECEIPTS),
                out=str(DEFAULT_HTML_OUT),
                json_out=None,
                title="Stellar Agent Escrow — Live Testnet Audit Dashboard",
            )
            _cmd_render_report(ns)
            print()
        elif choice == "3":
            ns = argparse.Namespace(
                amount="25.0000000",
                refund_amount="10.0000000",
                timeout=3600,
                out_receipts=None,
                out_html=None,
            )
            _cmd_simulate(ns)
            print()
        elif choice == "4":
            for elapsed in (120, 3600):
                ns = argparse.Namespace(
                    timeout=3600,
                    claim_window=None,
                    dispute_grace=0,
                    elapsed=elapsed,
                    mode="relative",
                    created_unix=None,
                )
                _cmd_inspect_predicates(ns)
            print()
        elif choice in ("5", "q", "quit", "exit"):
            return 0
        else:
            print(f"Unknown choice: {choice!r}\n")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="stellar-agent-escrow",
        description="Deterministic Stellar Agent Escrow CLI, verifier & HTML audit generator.",
    )
    sub = parser.add_subparsers(dest="command")

    p_verify = sub.add_parser("verify-receipts", help="Verify Horizon transaction receipts JSON")
    p_verify.add_argument("--receipts", default=str(DEFAULT_RECEIPTS))
    p_verify.add_argument("--json-out", default=None)
    p_verify.add_argument("--live", action="store_true", help="Also confirm txs against live Horizon")
    p_verify.add_argument("--proxy", default=None)

    p_report = sub.add_parser("render-report", help="Render static zero-key HTML audit dashboard")
    p_report.add_argument("--receipts", default=str(DEFAULT_RECEIPTS))
    p_report.add_argument("--out", default=str(DEFAULT_HTML_OUT))
    p_report.add_argument("--json-out", default=None)
    p_report.add_argument(
        "--title", default="Stellar Agent Escrow — Audit & Lifecycle Dashboard"
    )

    p_sim = sub.add_parser("simulate", help="Run zero-key local escrow simulation")
    p_sim.add_argument("--amount", default="25.0000000")
    p_sim.add_argument("--refund-amount", default="10.0000000")
    p_sim.add_argument("--timeout", type=int, default=3600)
    p_sim.add_argument("--out-receipts", default=None)
    p_sim.add_argument("--out-html", default=None)

    p_pred = sub.add_parser(
        "inspect-predicates", help="Inspect ClaimableBalance predicates and XDR encoding"
    )
    p_pred.add_argument("--timeout", type=int, default=3600)
    p_pred.add_argument("--claim-window", type=int, default=None)
    p_pred.add_argument("--dispute-grace", type=int, default=0)
    p_pred.add_argument("--elapsed", type=int, default=0)
    p_pred.add_argument("--mode", choices=("relative", "absolute"), default="relative")
    p_pred.add_argument("--created-unix", type=int, default=None)

    sub.add_parser("interactive", help="Launch interactive walkthrough menu")
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(list(argv) if argv is not None else None)
    if args.command is None or args.command == "interactive":
        return _cmd_interactive()
    if args.command == "verify-receipts":
        return _cmd_verify(args)
    if args.command == "render-report":
        return _cmd_render_report(args)
    if args.command == "simulate":
        return _cmd_simulate(args)
    if args.command == "inspect-predicates":
        return _cmd_inspect_predicates(args)
    parser.print_help()
    return 2


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
