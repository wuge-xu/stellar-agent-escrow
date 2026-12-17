# DoraHacks Submission Draft — Stellar Hacks: Full Orbit

- **Hackathon**: Stellar Hacks: Full Orbit ($10,000 XLM Prize Pool, Deadline `2026-12-29`)
- **Project Name**: `stellar-agent-escrow`
- **Public GitHub Repository**: https://github.com/wuge-xu/stellar-agent-escrow
- **Demo Video (1080p MP4, 98s)**: `docs/demo/stellar-agent-escrow-demo.mp4` ([GitHub raw/blob](https://github.com/wuge-xu/stellar-agent-escrow/blob/main/docs/demo/stellar-agent-escrow-demo.mp4))
- **Dashboard & Explorer Screenshots**: `docs/demo/audit_dashboard.png`, `docs/demo/stellar_expert_tx.png`
- **Live Horizon Verification Proof**: `examples/live_horizon_verification.json` (`9/9` checks passed, `6/6` Testnet txs confirmed at `2026-12-17T10:31:52.790009+00:00`)
- **Tagline**: Deterministic non-custodial escrow state machine, Stellar `ClaimableBalance` predicate engine, and zero-key Horizon audit dashboard for autonomous AI agents.

---

## Problem

As AI agents execute paid tasks for users and other agents, simple direct transfers expose both sides to counterparty risk: paying upfront lets a stalled or faulty agent keep funds, while paying on delivery exposes the agent to non-payment. Off-chain escrow databases introduce custody risk and lack cryptographic proof of fund locking, release, or timeout refunds.

## Solution

`stellar-agent-escrow` uses **Stellar native `ClaimableBalance` entries** and time-bounded **`ClaimPredicate` policies** paired with a **deterministic Python escrow state machine (`PENDING -> FUNDED -> VERIFIED -> RELEASED / DISPUTED / REFUNDED`)**, an **offline + live Horizon receipt verifier**, and a **zero-key static HTML audit dashboard**:

1. **On-Chain Escrow Primitive (`stellar_testnet_escrow.py`)**: Locks XLM on Stellar via `CreateClaimableBalance` with dual claimants (agent claim + client `NOT(before_relative_time(timeout))` refund fallback) and settles via `ClaimClaimableBalance`.
2. **Deterministic Lifecycle & Predicates (`stellar_agent_escrow/`)**: Enforces legal state transitions, prevents premature timeout refunds (`EscrowTimeoutError`), validates SEP-23 `G...` / `B...` StrKeys, and inspects XDR `ClaimPredicate` encodings.
3. **Stroop-Exact Audit & Visualization (`verifier.py`, `dashboard.py`)**: Reconciles client and agent balances down to 1 stroop (`0.0000001 XLM`), validates ledger monotonicity and `ClaimableBalance` ID linkage, and generates a zero-CDN static HTML audit dashboard with an embedded SVG state diagram.
4. **Zero-Key Security Model**: All tests, simulations, and reports run strictly without `.secrets` or persisted private keys, and built-in regex guards abort emission if any `S...` secret seed is ever detected.

---

## Verifiable Stellar Testnet Proofs (6 Live Transactions)

- **Network**: `Stellar Testnet` (`https://horizon-testnet.stellar.org`)
- **Client Account**: `GCQVBHDVCRHI33R3UFRW6IY5IEE3UN2L7EYECXBWTRQZT5M25JMR5YHN` (`10000.0000000` -> `9974.9999700` XLM)
- **Agent Account**: `GAMZCEYMYKBALT7BOW2XP4WFDYI5CBG3SRYMP4SA3GTFUTPROSMU3CYN` (`10000.0000000` -> `10024.9999900` XLM)

1. **Friendbot Fund Client (10,000 XLM)**: `cba3a8b49721972b0dabf4534dcbc2a7222cea68f1c0df703eac3271f3ca3176` — https://stellar.expert/explorer/testnet/tx/cba3a8b49721972b0dabf4534dcbc2a7222cea68f1c0df703eac3271f3ca3176
2. **Friendbot Fund Agent (10,000 XLM)**: `5af38588e994a0e5c14007a1913d5974e5f83d43996c552896488318bde8cd46` — https://stellar.expert/explorer/testnet/tx/5af38588e994a0e5c14007a1913d5974e5f83d43996c552896488318bde8cd46
3. **Escrow Fund 25 XLM (`CreateClaimableBalance`, Ledger `6281973`)**: `e9fa6195980bc0c0944ebbea3a78f0944072bce229763a516c8b380e7af9157a` — https://stellar.expert/explorer/testnet/tx/e9fa6195980bc0c0944ebbea3a78f0944072bce229763a516c8b380e7af9157a
4. **Escrow Release 25 XLM (`ClaimClaimableBalance`, Ledger `6281974`)**: `47212cf7e3ba4d61ec3c0d13f8d1e36ec5f18be54c5af018b9a7c7f5bd2962ef` — https://stellar.expert/explorer/testnet/tx/47212cf7e3ba4d61ec3c0d13f8d1e36ec5f18be54c5af018b9a7c7f5bd2962ef
5. **Escrow Refund Lock 10 XLM (`CreateClaimableBalance`, Ledger `6281975`)**: `2f3b94ef2dfc771de2775d3ddb0cb776db245e9c987c0861a7dc63f773ccde03` — https://stellar.expert/explorer/testnet/tx/2f3b94ef2dfc771de2775d3ddb0cb776db245e9c987c0861a7dc63f773ccde03
6. **Escrow Refund Claim 10 XLM (`ClaimClaimableBalance`, Ledger `6281976`)**: `083f4681cf29b302fb3bb1febeee0c73fdf07882a0bd42a64283d5648973c1e9` — https://stellar.expert/explorer/testnet/tx/083f4681cf29b302fb3bb1febeee0c73fdf07882a0bd42a64283d5648973c1e9

---

## Judge Verification Commands

```bash
pip install -r requirements.txt
pytest tests -q
python -m stellar_agent_escrow verify-receipts --receipts stellar_testnet_receipts.json --live
python -m stellar_agent_escrow render-report --receipts stellar_testnet_receipts.json --out examples/stellar_escrow_audit_report.html
```

## DoraHacks One-Shot Submission Checklist

- [x] Public GitHub repository live on `main`: https://github.com/wuge-xu/stellar-agent-escrow
- [x] 6 real Stellar Testnet transactions executed & re-verified live on Horizon (`9/9` checks passed, `2026-12-17T10:31:52.790009+00:00`)
- [x] Full test suite passing (`pytest tests -q` -> `23 passed`)
- [x] 1080p MP4 demo video (`docs/demo/stellar-agent-escrow-demo.mp4`, 98s) & high-res screenshots (`docs/demo/audit_dashboard.png`, `docs/demo/stellar_expert_tx.png`)
- [x] Zero-secret / PII leak scan passed (`scripts/leak_guard.py`)
- [ ] Submit BUIDL on DoraHacks (`https://dorahacks.io`) with repo URL, video upload/link, and 6 Testnet Tx hashes above

## Tech Stack

- Python 3.11+, `stellar-sdk` (XDR, `StrKey`, `ClaimableBalance`, Horizon `Server`), `httpx`, `pytest`
- Zero-dependency static HTML5 + inline SVG audit dashboard
