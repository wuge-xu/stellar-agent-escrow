# stellar-agent-escrow

**Deterministic Autonomous Agent Payment Escrow on Stellar (`ClaimableBalance` + Horizon Receipt Verification + Zero-Key Audit Dashboard)**

Built for **Stellar Hacks: Full Orbit**.

- **Repository**: https://github.com/wuge-xu/stellar-agent-escrow
- **Demo Video (1080p Narrated MP4, 98s)**: [`docs/demo/stellar-agent-escrow-demo.mp4`](docs/demo/stellar-agent-escrow-demo.mp4)
- **Live Horizon Verification Receipt**: [`examples/live_horizon_verification.json`](examples/live_horizon_verification.json) (`9/9` checks passed, `6/6` confirmed on `2026-12-17T10:31:52.790009+00:00`)

`stellar-agent-escrow` turns autonomous agent payments into a verifiable, non-custodial Stellar protocol lifecycle. Instead of trusting an off-chain intermediary or risking unrecoverable upfront transfers, clients lock XLM into native Stellar `ClaimableBalance` entries governed by time-bounded `ClaimPredicate` rules, enforce deterministic state transitions off-chain (`PENDING -> FUNDED -> VERIFIED -> RELEASED / DISPUTED / REFUNDED`), and verify every stroop and Horizon receipt in a zero-key local audit dashboard.

## Visual Proof (Audit Dashboard & Stellar Expert)

![Stellar Agent Escrow Audit Dashboard](docs/demo/audit_dashboard.png)

![Stellar Expert Live Testnet ClaimableBalance](docs/demo/stellar_expert_tx.png)

---

## Live On-Chain Stellar Testnet Proofs (6 Real Transactions)

Executed on **Stellar Testnet** (`https://horizon-testnet.stellar.org`) at `2026-12-16T15:05:34.960122+00:00` using ephemeral in-memory keypairs:

- **Client Account (Testnet)**: `GCQVBHDVCRHI33R3UFRW6IY5IEE3UN2L7EYECXBWTRQZT5M25JMR5YHN` (`10000.0000000` -> `9974.9999700` XLM; `-25.0000000` escrow + `-0.0000300` fees)
- **Agent Account (Testnet)**: `GAMZCEYMYKBALT7BOW2XP4WFDYI5CBG3SRYMP4SA3GTFUTPROSMU3CYN` (`10000.0000000` -> `10024.9999900` XLM; `+25.0000000` escrow - `0.0000100` fee)

| Step | Operation | Amount | Ledger | Tx Hash | Verification Links |
|---|---|---:|---:|---|---|
| 1 | Friendbot Fund Client | 10,000 XLM | — | `cba3a8b49721972b0dabf4534dcbc2a7222cea68f1c0df703eac3271f3ca3176` | [Horizon](https://horizon-testnet.stellar.org/transactions/cba3a8b49721972b0dabf4534dcbc2a7222cea68f1c0df703eac3271f3ca3176) · [Stellar Expert](https://stellar.expert/explorer/testnet/tx/cba3a8b49721972b0dabf4534dcbc2a7222cea68f1c0df703eac3271f3ca3176) |
| 2 | Friendbot Fund Agent | 10,000 XLM | — | `5af38588e994a0e5c14007a1913d5974e5f83d43996c552896488318bde8cd46` | [Horizon](https://horizon-testnet.stellar.org/transactions/5af38588e994a0e5c14007a1913d5974e5f83d43996c552896488318bde8cd46) · [Stellar Expert](https://stellar.expert/explorer/testnet/tx/5af38588e994a0e5c14007a1913d5974e5f83d43996c552896488318bde8cd46) |
| 3 | Escrow Fund (`CreateClaimableBalance`) | 25.0000000 XLM | `6281973` | `e9fa6195980bc0c0944ebbea3a78f0944072bce229763a516c8b380e7af9157a` | [Horizon](https://horizon-testnet.stellar.org/transactions/e9fa6195980bc0c0944ebbea3a78f0944072bce229763a516c8b380e7af9157a) · [Stellar Expert](https://stellar.expert/explorer/testnet/tx/e9fa6195980bc0c0944ebbea3a78f0944072bce229763a516c8b380e7af9157a) |
| 4 | Escrow Release (`ClaimClaimableBalance`) | 25.0000000 XLM | `6281974` | `47212cf7e3ba4d61ec3c0d13f8d1e36ec5f18be54c5af018b9a7c7f5bd2962ef` | [Horizon](https://horizon-testnet.stellar.org/transactions/47212cf7e3ba4d61ec3c0d13f8d1e36ec5f18be54c5af018b9a7c7f5bd2962ef) · [Stellar Expert](https://stellar.expert/explorer/testnet/tx/47212cf7e3ba4d61ec3c0d13f8d1e36ec5f18be54c5af018b9a7c7f5bd2962ef) |
| 5 | Escrow Refund Lock (`CreateClaimableBalance`) | 10.0000000 XLM | `6281975` | `2f3b94ef2dfc771de2775d3ddb0cb776db245e9c987c0861a7dc63f773ccde03` | [Horizon](https://horizon-testnet.stellar.org/transactions/2f3b94ef2dfc771de2775d3ddb0cb776db245e9c987c0861a7dc63f773ccde03) · [Stellar Expert](https://stellar.expert/explorer/testnet/tx/2f3b94ef2dfc771de2775d3ddb0cb776db245e9c987c0861a7dc63f773ccde03) |
| 6 | Escrow Refund Claim (`ClaimClaimableBalance`) | 10.0000000 XLM | `6281976` | `083f4681cf29b302fb3bb1febeee0c73fdf07882a0bd42a64283d5648973c1e9` | [Horizon](https://horizon-testnet.stellar.org/transactions/083f4681cf29b302fb3bb1febeee0c73fdf07882a0bd42a64283d5648973c1e9) · [Stellar Expert](https://stellar.expert/explorer/testnet/tx/083f4681cf29b302fb3bb1febeee0c73fdf07882a0bd42a64283d5648973c1e9) |

Canonical receipts and proof markdown: [`stellar_testnet_receipts.json`](stellar_testnet_receipts.json) · [`examples/live_horizon_verification.json`](examples/live_horizon_verification.json) · [`STELLAR_TESTNET_PROOF.md`](STELLAR_TESTNET_PROOF.md) · [`examples/stellar_escrow_audit_report.html`](examples/stellar_escrow_audit_report.html).

---

## Core Capabilities

1. **Deterministic Escrow State Machine (`stellar_agent_escrow/state_machine.py`)**
   - Enforces legal lifecycle transitions: `PENDING -> FUNDED -> VERIFIED -> RELEASED / DISPUTED / REFUNDED` (plus timeout-guarded `FUNDED -> REFUNDED` and dispute resolution `DISPUTED -> RELEASED / REFUNDED`).
   - Maintains an immutable `TransitionEvent` audit log, stroop-exact `Decimal` accounting, SEP-23 `StrKey` validation, and automatic secret-seed rejection.

2. **`ClaimableBalance` Predicate Engine (`stellar_agent_escrow/predicates.py`)**
   - Builds Stellar `ClaimPredicate` pairs in `relative` or `absolute` time modes (`predicate_unconditional`, `predicate_before_relative_time`, `predicate_before_absolute_time`, `predicate_not`).
   - Evaluates offline claim/refund eligibility at any elapsed timestamp and verifies `to_xdr_object()` / `from_xdr_object()` XDR roundtrips.

3. **Horizon Receipt Parser & Verifier (`stellar_agent_escrow/verifier.py`)**
   - Runs 8 deterministic offline audit checks on Stellar receipt bundles (zero-secret scan, schema integrity, StrKey validation, 64-hex Tx hash + Horizon/Explorer URL matching, `ClaimableBalance` ID linkage, ledger monotonicity, stroop-exact balance conservation, and state-machine reconstruction).
   - Supports `--live` confirmation against Horizon `/transactions/{hash}`.

4. **Zero-Key Local Static HTML Audit Dashboard (`stellar_agent_escrow/dashboard.py`)**
   - Generates a self-contained static HTML5 + inline SVG lifecycle dashboard with zero external network calls and hard regex guards refusing output if any `S...` Stellar secret seed or API key is ever present.

5. **Interactive & Scriptable CLI (`stellar_agent_escrow/cli.py`)**
   - Subcommands: `verify-receipts`, `render-report`, `simulate`, `inspect-predicates`, and `interactive`.

---

## Quickstart

```bash
python -m venv .venv
# Linux/macOS: source .venv/bin/activate
# Windows PowerShell: .venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

### Verify the 6 Real Testnet Receipts Offline

```bash
python -m stellar_agent_escrow verify-receipts --receipts stellar_testnet_receipts.json
```

Optional live Horizon confirmation:

```bash
python -m stellar_agent_escrow verify-receipts --receipts stellar_testnet_receipts.json --live
```

### Generate the Static HTML Audit & Lifecycle Dashboard

```bash
python -m stellar_agent_escrow render-report \
  --receipts stellar_testnet_receipts.json \
  --out examples/stellar_escrow_audit_report.html \
  --json-out examples/stellar_escrow_audit_report.json
```

### Run a Local Zero-Key Simulation or Inspect Predicates

```bash
python -m stellar_agent_escrow simulate --amount 42.5000000 --refund-amount 12.0000000 --timeout 1800
python -m stellar_agent_escrow inspect-predicates --timeout 3600 --elapsed 1200
python -m stellar_agent_escrow interactive
```

### Execute Live Testnet Lifecycle (Friendbot + Horizon)

```bash
python stellar_testnet_escrow.py
```

*(Generates ephemeral in-memory Testnet keypairs, funds via Friendbot, locks/releases 25 XLM, locks/refunds 10 XLM, and never writes secret seeds to disk.)*

---

## Running Tests

```bash
pytest tests -q
```

---

## Security & Zero-Key Guarantees

- No `.secrets/` directory, private keys, or `S...` secret seeds are ever persisted, printed, or embedded in artifacts.
- `validate_public_key()` and `build_claimants()` explicitly reject Stellar Ed25519 secret seeds (`StrKey.is_valid_ed25519_secret_seed`).
- `dashboard.py` and `verifier.py` scan serialized payloads and generated HTML for `S[A-Z2-7]{55}`, PEM blocks, and API token patterns before emitting files.

---

## Repository Layout

```text
stellar-agent-escrow/
├── stellar_agent_escrow/
│   ├── __init__.py
│   ├── __main__.py
│   ├── state_machine.py
│   ├── predicates.py
│   ├── verifier.py
│   ├── dashboard.py
│   └── cli.py
├── docs/
│   └── demo/
│       ├── audit_dashboard.png
│       ├── stellar_expert_tx.png
│       └── stellar-agent-escrow-demo.mp4
├── examples/
│   ├── live_horizon_verification.json
│   ├── stellar_escrow_audit_report.html
│   └── stellar_escrow_audit_report.json
├── scripts/
│   └── make_demo_video.py
├── tests/
│   ├── test_stellar_escrow.py
│   ├── test_state_machine.py
│   ├── test_predicates.py
│   ├── test_verifier.py
│   └── test_dashboard_and_cli.py
├── stellar_testnet_escrow.py
├── stellar_testnet_receipts.json
├── STELLAR_TESTNET_PROOF.md
├── ARCHITECTURE.md
├── DORAHACKS_SUBMISSION_DRAFT.md
├── pyproject.toml
├── requirements.txt
└── LICENSE
```

## License

MIT — see [LICENSE](LICENSE).
