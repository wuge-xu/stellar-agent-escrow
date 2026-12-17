# Architecture — `stellar-agent-escrow`

## 1. Design Goals

Autonomous AI agents transacting over APIs and task marketplaces need an escrow primitive that is:
1. **Non-custodial on-chain**: Funds are held directly by Stellar ledger protocol entries (`ClaimableBalance`), never in a centralized custodian wallet.
2. **Timeout-safe**: Clients can deterministically reclaim locked XLM if an agent stalls past the deadline, enforced natively by Stellar `ClaimPredicate` rules.
3. **Auditable offline & online**: Every state transition and Horizon receipt can be verified deterministically down to 1 stroop (`0.0000001 XLM`).
4. **Zero-key safe**: Verification, simulation, and HTML audit generation never read or emit Ed25519 secret seeds (`S...`).

---

## 2. System Layers

```text
+-------------------------------------------------------------------+
| CLI & Local Dashboard (cli.py, dashboard.py)                      |
|  - verify-receipts / render-report / simulate / inspect / menu    |
|  - Zero-CDN static HTML5 + inline SVG audit report                |
+---------------------------------+---------------------------------+
                                  |
+---------------------------------v---------------------------------+
| Horizon Receipt Verifier (verifier.py)                            |
|  - 8 deterministic offline checks (StrKey, Tx, BalanceID, Stroop) |
|  - Optional live Horizon /transactions/{hash} confirmation        |
+---------------------------------+---------------------------------+
                                  |
+---------------------------------v---------------------------------+
| Escrow Core (state_machine.py & predicates.py)                    |
|  - EscrowContract: PENDING->FUNDED->VERIFIED->RELEASED/DISPUTED/  |
|                    REFUNDED                                       |
|  - EscrowPredicatePolicy: relative/absolute XDR ClaimPredicates   |
+---------------------------------+---------------------------------+
                                  |
+---------------------------------v---------------------------------+
| Stellar Testnet Settlement (stellar_testnet_escrow.py)            |
|  - Friendbot + CreateClaimableBalance + ClaimClaimableBalance     |
+-------------------------------------------------------------------+
```

---

## 3. Deterministic State Machine (`state_machine.py`)

```text
  [PENDING]
      |
      | fund(tx_hash, balance_id)
      v
  [FUNDED] -----------------------------+
      | \                               |
      |  \ dispute(reason)              | refund() [requires elapsed >= timeout_seconds]
      |   v                             |
      | [DISPUTED] ---------------------+
      |   |      \                      |
      |   |       \ release()           v
      |   |        +-------------> [RELEASED] (terminal)
      |   |                             ^
      v   |                             |
  [VERIFIED] ---------------------------+
      \                                 |
       +--> dispute(reason) -> [DISPUTED]
                                        |
                                        +--> refund() -> [REFUNDED] (terminal)
```

### Invariants Enforced
- **Terminal finality**: `RELEASED` and `REFUNDED` accept zero outbound transitions (`InvalidTransitionError`).
- **Timeout guard**: Direct `FUNDED -> REFUNDED` raises `EscrowTimeoutError` if `elapsed_seconds < timeout_seconds`.
- **Stroop precision**: Amounts are normalized via `Decimal` to 7 decimal places (`0.0000001 XLM`).
- **Key hygiene**: `validate_public_key()` rejects Ed25519 secret seeds (`S...`) and enforces distinct client/agent accounts.

---

## 4. Stellar `ClaimableBalance` Predicate Policy (`predicates.py`)

When `CreateClaimableBalance` is submitted on Stellar, two `Claimant` entries are attached:
1. **Agent Claimant**:
   - Default policy: `ClaimPredicate.predicate_unconditional()` (or bounded `predicate_before_relative_time(claim_window_seconds)` / `predicate_before_absolute_time(deadline)`).
2. **Client Refund Claimant**:
   - Relative timeout: `ClaimPredicate.predicate_not(ClaimPredicate.predicate_before_relative_time(timeout_seconds + dispute_grace_seconds))`
   - Absolute timeout: `ClaimPredicate.predicate_not(ClaimPredicate.predicate_before_absolute_time(created_unix + timeout_seconds + dispute_grace_seconds))`

Horizon returns a 72-character hex `balance_id` (4-byte `ClaimableBalanceIDType` + 32-byte SHA-256 hash). `balance_id_to_strkey()` converts the 33-byte payload (`raw36[3:]`) into a SEP-23 `B...` StrKey for cross-tool verification.

---

## 5. Offline Verification Pipeline (`verifier.py`)

`verify_receipts_offline()` executes 8 deterministic checks without network access:
1. `zero_secret_leakage`: Rejects any `S[A-Z2-7]{55}` seed in the payload.
2. `schema_top_level`: Verifies `network`, `horizon_url`, `accounts`, `transactions`.
3. `public_key_strkey`: Validates `client_public` and `agent_public` as distinct `G...` Ed25519 StrKeys.
4. `transaction_hashes_and_urls`: Validates 64-hex hashes and Horizon / Stellar Expert URLs across all 6 steps.
5. `claimable_balance_linkage`: Verifies `escrow_fund.balance_id == escrow_release.balance_id` and `escrow_refund_lock.balance_id == escrow_refund_claim.balance_id` with distinct IDs.
6. `ledger_monotonicity`: Verifies non-decreasing ledger sequence across the 4 escrow transactions (`6281973 -> 6281974 -> 6281975 -> 6281976`).
7. `stroop_balance_conservation`: Confirms exact stroop conservation (`client delta = -25.0000300 XLM`, `agent delta = +24.9999900 XLM`, accounting for 3 client tx fees of 100 stroops each and 1 agent tx fee of 100 stroops).
8. `state_machine_reconstruction`: Reconstructs both terminal `EscrowContract` instances (`RELEASED` and `REFUNDED`).

---

## 6. Mainnet & Soroban Extension Path

- **Mainnet**: Swap `Network.TESTNET_NETWORK_PASSPHRASE` / Horizon URL for Stellar Public Network, and use hardware/wallet signer callbacks (SEP-7 / Freighter) instead of ephemeral keypairs.
- **Soroban**: Replace or augment `ClaimableBalance` with a Soroban escrow contract storing `proof_digest` on-chain for multi-milestone releases and arbiter voting.
