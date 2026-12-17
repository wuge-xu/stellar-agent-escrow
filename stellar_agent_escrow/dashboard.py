"""Zero-key local static HTML audit report & lifecycle dashboard generator."""

from __future__ import annotations

import html
import json
import re
from pathlib import Path
from typing import Any

from .predicates import EscrowPredicatePolicy, build_escrow_predicates, describe_predicate_xdr
from .verifier import ReceiptAuditReport, load_receipts, verify_receipts_offline

_FORBIDDEN_SECRET_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("Stellar Ed25519 Secret Seed", re.compile(r"\bS[A-Z2-7]{55}\b")),
    ("Private Key PEM Block", re.compile(r"-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----")),
    ("OpenAI/DeepSeek API Key", re.compile(r"\bsk-[A-Za-z0-9_-]{20,}\b")),
    ("Google API Key", re.compile(r"\bAIza[0-9A-Za-z\-_]{30,}\b")),
    ("GitHub Token", re.compile(r"\b(?:ghp|gho|ghu|ghs|ghr)_[A-Za-z0-9]{20,}\b")),
)


def contains_stellar_secret(text: str) -> str | None:
    """Return matching secret label if any sensitive secret pattern is found, else None."""
    for label, pattern in _FORBIDDEN_SECRET_PATTERNS:
        if pattern.search(text):
            return label
    return None


def _esc(val: Any) -> str:
    return html.escape(str(val if val is not None else ""), quote=True)


def _step_label(step: str) -> str:
    labels = {
        "friendbot_client": "1. Friendbot Fund Client",
        "friendbot_agent": "2. Friendbot Fund Agent",
        "escrow_fund": "3. Escrow Fund (CreateClaimableBalance)",
        "escrow_release": "4. Escrow Release (ClaimClaimableBalance)",
        "escrow_refund_lock": "5. Escrow Refund Lock (CreateClaimableBalance)",
        "escrow_refund_claim": "6. Escrow Refund Claim (ClaimClaimableBalance)",
    }
    return labels.get(step, step)


def _render_state_diagram_svg() -> str:
    return """
<svg viewBox="0 0 880 230" width="100%" height="230" role="img" aria-label="Escrow State Machine Lifecycle">
  <defs>
    <marker id="arrow-ok" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse">
      <path d="M 0 1 L 10 5 L 0 9 z" fill="#38bdf8"/>
    </marker>
    <marker id="arrow-warn" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse">
      <path d="M 0 1 L 10 5 L 0 9 z" fill="#f59e0b"/>
    </marker>
    <marker id="arrow-refund" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse">
      <path d="M 0 1 L 10 5 L 0 9 z" fill="#a78bfa"/>
    </marker>
  </defs>

  <!-- Edges -->
  <line x1="150" y1="65" x2="225" y2="65" stroke="#38bdf8" stroke-width="2.2" marker-end="url(#arrow-ok)"/>
  <line x1="365" y1="65" x2="440" y2="65" stroke="#38bdf8" stroke-width="2.2" marker-end="url(#arrow-ok)"/>
  <line x1="580" y1="65" x2="665" y2="65" stroke="#38bdf8" stroke-width="2.2" marker-end="url(#arrow-ok)"/>

  <!-- Dispute / Refund paths -->
  <path d="M 295 95 L 295 168 L 440 168" fill="none" stroke="#f59e0b" stroke-width="2" stroke-dasharray="5,4" marker-end="url(#arrow-warn)"/>
  <path d="M 510 95 L 510 138" fill="none" stroke="#f59e0b" stroke-width="2" stroke-dasharray="5,4" marker-end="url(#arrow-warn)"/>
  <line x1="580" y1="168" x2="665" y2="168" stroke="#a78bfa" stroke-width="2.2" marker-end="url(#arrow-refund)"/>
  <path d="M 580 156 Q 630 120 672 92" fill="none" stroke="#38bdf8" stroke-width="1.8" stroke-dasharray="4,3" marker-end="url(#arrow-ok)"/>
  <path d="M 295 95 Q 350 212 665 184" fill="none" stroke="#a78bfa" stroke-width="1.8" stroke-dasharray="4,4" marker-end="url(#arrow-refund)"/>

  <!-- Nodes -->
  <rect x="20" y="38" width="130" height="54" rx="10" fill="#1e293b" stroke="#64748b" stroke-width="1.8"/>
  <text x="85" y="63" text-anchor="middle" fill="#e2e8f0" font-size="13" font-weight="700">PENDING</text>
  <text x="85" y="80" text-anchor="middle" fill="#94a3b8" font-size="10">Contract Init</text>

  <rect x="230" y="38" width="135" height="54" rx="10" fill="#0f2942" stroke="#38bdf8" stroke-width="2"/>
  <text x="297" y="63" text-anchor="middle" fill="#bae6fd" font-size="13" font-weight="700">FUNDED</text>
  <text x="297" y="80" text-anchor="middle" fill="#7dd3fc" font-size="10">ClaimableBalance</text>

  <rect x="445" y="38" width="135" height="54" rx="10" fill="#0f2942" stroke="#38bdf8" stroke-width="2"/>
  <text x="512" y="63" text-anchor="middle" fill="#bae6fd" font-size="13" font-weight="700">VERIFIED</text>
  <text x="512" y="80" text-anchor="middle" fill="#7dd3fc" font-size="10">Proof Digest OK</text>

  <rect x="670" y="38" width="170" height="54" rx="10" fill="#064e3b" stroke="#34d399" stroke-width="2.2"/>
  <text x="755" y="63" text-anchor="middle" fill="#d1fae5" font-size="13" font-weight="700">RELEASED</text>
  <text x="755" y="80" text-anchor="middle" fill="#6ee7b7" font-size="10">Agent Claimed (25 XLM)</text>

  <rect x="445" y="141" width="135" height="54" rx="10" fill="#451a03" stroke="#f59e0b" stroke-width="2"/>
  <text x="512" y="166" text-anchor="middle" fill="#fde68a" font-size="13" font-weight="700">DISPUTED</text>
  <text x="512" y="183" text-anchor="middle" fill="#fcd34d" font-size="10">Cancel / Arbiter</text>

  <rect x="670" y="141" width="170" height="54" rx="10" fill="#2e1065" stroke="#a78bfa" stroke-width="2.2"/>
  <text x="755" y="166" text-anchor="middle" fill="#ede9fe" font-size="13" font-weight="700">REFUNDED</text>
  <text x="755" y="183" text-anchor="middle" fill="#c4b5fd" font-size="10">Client Reclaimed (10 XLM)</text>

  <!-- Edge Labels -->
  <text x="188" y="57" text-anchor="middle" fill="#7dd3fc" font-size="10">fund()</text>
  <text x="403" y="57" text-anchor="middle" fill="#7dd3fc" font-size="10">verify()</text>
  <text x="622" y="57" text-anchor="middle" fill="#6ee7b7" font-size="10">release()</text>
  <text x="368" y="161" text-anchor="middle" fill="#fcd34d" font-size="10">dispute()</text>
  <text x="622" y="161" text-anchor="middle" fill="#c4b5fd" font-size="10">refund()</text>
  <text x="440" y="216" text-anchor="middle" fill="#c4b5fd" font-size="10">timeout elapsed &gt;= 3600s -> refund()</text>
</svg>
"""


def generate_audit_html(
    receipts: dict[str, Any],
    report: ReceiptAuditReport | None = None,
    title: str = "Stellar Agent Escrow — Audit & Lifecycle Dashboard",
) -> str:
    """Render a self-contained zero-key static HTML audit report from receipts."""
    raw_leaked = contains_stellar_secret(json.dumps(receipts, ensure_ascii=False))
    if raw_leaked is not None:
        raise ValueError(f"Refusing to emit HTML report: detected {raw_leaked}")
    audit = report or verify_receipts_offline(receipts)
    summary = audit.summary

    policy = EscrowPredicatePolicy(timeout_seconds=3600)
    agent_pred, client_pred = build_escrow_predicates(timeout_seconds=policy.timeout_seconds)
    agent_xdr = describe_predicate_xdr(agent_pred)
    client_xdr = describe_predicate_xdr(client_pred)

    status_badge_cls = "badge-pass" if audit.valid else "badge-fail"
    status_label = "VERIFIED &amp; AUDIT PASSED" if audit.valid else "AUDIT ATTENTION REQUIRED"

    tx_rows_html = []
    for tx in audit.transactions:
        tx_hash = tx.get("tx_hash", "")
        bal_id = tx.get("balance_id") or "—"
        bal_strkey = tx.get("balance_strkey") or "—"
        ledger_val = tx.get("ledger") if tx.get("ledger") is not None else "Friendbot"
        tx_rows_html.append(
            f"""
            <tr>
              <td><strong>{_esc(_step_label(tx.get("step", "")))}</strong></td>
              <td class="mono">{_esc(tx.get("amount_xlm", ""))} XLM</td>
              <td class="mono">{_esc(ledger_val)}</td>
              <td class="mono hash-cell" title="{_esc(tx_hash)}">{_esc(tx_hash)}</td>
              <td class="mono hash-cell" title="{_esc(bal_strkey)}">{_esc(bal_id)}</td>
              <td>
                <a href="{_esc(tx.get("horizon_tx_url", "#"))}" target="_blank" rel="noopener noreferrer">Horizon</a>
                &middot;
                <a href="{_esc(tx.get("explorer_url", "#"))}" target="_blank" rel="noopener noreferrer">Explorer</a>
              </td>
            </tr>
            """
        )

    check_rows_html = []
    for chk in audit.checks:
        pill = (
            '<span class="pill pill-ok">PASS</span>'
            if chk.passed
            else '<span class="pill pill-err">FAIL</span>'
        )
        check_rows_html.append(
            f"""
            <tr>
              <td>{pill}</td>
              <td class="mono">{_esc(chk.name)}</td>
              <td>{_esc(chk.detail)}</td>
            </tr>
            """
        )

    escrow_cards_html = []
    for esc in audit.escrows:
        hist_items = []
        for evt in esc.get("history", []):
            tx_link = (
                f' &middot; <span class="mono">tx:{_esc(evt["tx_hash"][:12])}...</span>'
                if evt.get("tx_hash")
                else ""
            )
            hist_items.append(
                f"""
                <li>
                  <span class="mono">{_esc(evt["seq"])}. {_esc(evt["from_state"])} &rarr; <strong>{_esc(evt["to_state"])}</strong></span>
                  <span class="muted">[{_esc(evt["action"])}] {_esc(evt.get("note", ""))}{tx_link}</span>
                </li>
                """
            )
        state_val = esc.get("state", "UNKNOWN")
        state_cls = "pill-ok" if state_val == "RELEASED" else "pill-purple"
        escrow_cards_html.append(
            f"""
            <div class="subcard">
              <div class="subcard-head">
                <span class="mono"><strong>{_esc(esc.get("escrow_id"))}</strong></span>
                <span class="pill {state_cls}">{_esc(state_val)}</span>
              </div>
              <p class="muted">Amount: <strong>{_esc(esc.get("amount_xlm"))} {_esc(esc.get("asset_code", "XLM"))}</strong>
                 &middot; Balance ID: <span class="mono">{_esc((esc.get("balance_id") or "")[:20])}...</span></p>
              <ul class="history-list">
                {''.join(hist_items)}
              </ul>
            </div>
            """
        )

    html_doc = f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>{_esc(title)}</title>
  <style>
    :root {{
      --bg: #0b1120;
      --card: #111827;
      --subcard: #0f172a;
      --border: #1f2937;
      --text: #e5e7eb;
      --muted: #9ca3af;
      --accent: #38bdf8;
      --green: #34d399;
      --purple: #a78bfa;
      --red: #f87171;
    }}
    * {{ box-sizing: border-box; }}
    body {{
      margin: 0;
      padding: 28px 20px 48px;
      font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, Inter, sans-serif;
      background: var(--bg);
      color: var(--text);
      line-height: 1.5;
    }}
    .container {{ max-width: 1180px; margin: 0 auto; }}
    header {{
      display: flex;
      flex-wrap: wrap;
      justify-content: space-between;
      align-items: center;
      gap: 16px;
      margin-bottom: 24px;
      padding: 22px 24px;
      background: linear-gradient(135deg, #0f172a 0%, #111827 100%);
      border: 1px solid var(--border);
      border-radius: 14px;
    }}
    h1 {{ margin: 0 0 6px; font-size: 1.45rem; color: #f8fafc; }}
    h2 {{ margin: 0 0 14px; font-size: 1.08rem; color: #f1f5f9; }}
    .meta {{ color: var(--muted); font-size: 0.88rem; }}
    .badge {{
      padding: 8px 14px;
      border-radius: 999px;
      font-size: 0.82rem;
      font-weight: 700;
      letter-spacing: 0.04em;
    }}
    .badge-pass {{ background: rgba(52, 211, 153, 0.14); color: var(--green); border: 1px solid rgba(52, 211, 153, 0.4); }}
    .badge-fail {{ background: rgba(248, 113, 113, 0.14); color: var(--red); border: 1px solid rgba(248, 113, 113, 0.4); }}
    .kpi-grid {{
      display: grid;
      grid-template-columns: repeat(auto-fit, minmax(180px, 1fr));
      gap: 14px;
      margin-bottom: 22px;
    }}
    .kpi {{
      background: var(--card);
      border: 1px solid var(--border);
      border-radius: 12px;
      padding: 15px 16px;
    }}
    .kpi-label {{ font-size: 0.78rem; color: var(--muted); text-transform: uppercase; letter-spacing: 0.04em; }}
    .kpi-value {{ font-size: 1.25rem; font-weight: 700; margin-top: 6px; color: #f8fafc; }}
    .card {{
      background: var(--card);
      border: 1px solid var(--border);
      border-radius: 14px;
      padding: 20px 22px;
      margin-bottom: 22px;
    }}
    .grid-2 {{
      display: grid;
      grid-template-columns: repeat(auto-fit, minmax(340px, 1fr));
      gap: 16px;
    }}
    .subcard {{
      background: var(--subcard);
      border: 1px solid var(--border);
      border-radius: 10px;
      padding: 14px 16px;
    }}
    .subcard-head {{
      display: flex;
      justify-content: space-between;
      align-items: center;
      margin-bottom: 8px;
    }}
    .mono {{ font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace; font-size: 0.84rem; }}
    .muted {{ color: var(--muted); font-size: 0.86rem; }}
    .pill {{
      display: inline-block;
      padding: 2px 9px;
      border-radius: 999px;
      font-size: 0.74rem;
      font-weight: 700;
    }}
    .pill-ok {{ background: rgba(52, 211, 153, 0.16); color: var(--green); }}
    .pill-err {{ background: rgba(248, 113, 113, 0.16); color: var(--red); }}
    .pill-purple {{ background: rgba(167, 139, 250, 0.18); color: var(--purple); }}
    table {{ width: 100%; border-collapse: collapse; font-size: 0.88rem; }}
    th, td {{ text-align: left; padding: 10px 10px; border-bottom: 1px solid var(--border); vertical-align: top; }}
    th {{ color: var(--muted); font-weight: 600; font-size: 0.78rem; text-transform: uppercase; }}
    .hash-cell {{ max-width: 210px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }}
    a {{ color: var(--accent); text-decoration: none; }}
    a:hover {{ text-decoration: underline; }}
    .history-list {{ list-style: none; padding: 0; margin: 10px 0 0; }}
    .history-list li {{ padding: 6px 0; border-top: 1px dashed #1e293b; display: flex; flex-direction: column; gap: 2px; }}
    footer {{ text-align: center; color: var(--muted); font-size: 0.82rem; margin-top: 26px; }}
  </style>
</head>
<body>
  <div class="container">
    <header>
      <div>
        <h1>{_esc(title)}</h1>
        <div class="meta">
          Network: <strong>{_esc(audit.network)}</strong> &middot;
          Horizon: <span class="mono">{_esc(audit.horizon_url)}</span> &middot;
          Timestamp (UTC): <span class="mono">{_esc(audit.timestamp_utc)}</span>
        </div>
        <div class="meta">Zero-Key Local Audit: Public keys &amp; Horizon proofs only &mdash; zero secret seeds stored or exposed.</div>
      </div>
      <div class="badge {status_badge_cls}">{status_label}</div>
    </header>

    <section class="kpi-grid">
      <div class="kpi">
        <div class="kpi-label">On-Chain Txs</div>
        <div class="kpi-value">{_esc(summary.get("total_transactions", 0))}</div>
      </div>
      <div class="kpi">
        <div class="kpi-label">Escrow Released</div>
        <div class="kpi-value">{_esc(summary.get("escrow_released_xlm", "0"))} XLM</div>
      </div>
      <div class="kpi">
        <div class="kpi-label">Escrow Refunded</div>
        <div class="kpi-value">{_esc(summary.get("escrow_refunded_xlm", "0"))} XLM</div>
      </div>
      <div class="kpi">
        <div class="kpi-label">Client Net Delta</div>
        <div class="kpi-value">{_esc(summary.get("client_net_delta_xlm", "0"))} XLM</div>
      </div>
      <div class="kpi">
        <div class="kpi-label">Agent Net Delta</div>
        <div class="kpi-value">+{_esc(summary.get("agent_net_delta_xlm", "0"))} XLM</div>
      </div>
      <div class="kpi">
        <div class="kpi-label">Audit Checks</div>
        <div class="kpi-value">{audit.passed_count} / {len(audit.checks)}</div>
      </div>
    </section>

    <section class="card">
      <h2>Deterministic Escrow State Machine Lifecycle</h2>
      {_render_state_diagram_svg()}
    </section>

    <section class="card">
      <h2>Accounts, Stroop Reconciliation &amp; ClaimableBalance Predicates</h2>
      <div class="grid-2">
        <div class="subcard">
          <div class="subcard-head"><strong>Account Balance Reconciliation</strong></div>
          <p class="muted"><strong>Client:</strong> <span class="mono">{_esc(summary.get("client_public", ""))}</span><br/>
          Before: <span class="mono">{_esc(summary.get("client_balance_before_xlm", ""))} XLM</span> &rarr;
          After: <span class="mono">{_esc(summary.get("client_balance_after_xlm", ""))} XLM</span>
          (Fees: <span class="mono">{_esc(summary.get("client_fees_xlm", ""))} XLM</span>)</p>
          <p class="muted"><strong>Agent:</strong> <span class="mono">{_esc(summary.get("agent_public", ""))}</span><br/>
          Before: <span class="mono">{_esc(summary.get("agent_balance_before_xlm", ""))} XLM</span> &rarr;
          After: <span class="mono">{_esc(summary.get("agent_balance_after_xlm", ""))} XLM</span>
          (Fee: <span class="mono">{_esc(summary.get("agent_fees_xlm", ""))} XLM</span>)</p>
        </div>
        <div class="subcard">
          <div class="subcard-head"><strong>ClaimableBalance Predicate Policy (Timeout: {policy.timeout_seconds}s)</strong></div>
          <p class="muted"><strong>Agent Predicate:</strong> <span class="mono">{_esc(agent_xdr["xdr_type"])}</span><br/>
          XDR: <span class="mono">{_esc(agent_xdr["xdr_base64"])}</span></p>
          <p class="muted"><strong>Client Refund Predicate:</strong> <span class="mono">{_esc(client_xdr["xdr_type"])}</span> (Not Before Relative {policy.timeout_seconds}s)<br/>
          XDR: <span class="mono">{_esc(client_xdr["xdr_base64"])}</span></p>
        </div>
      </div>
    </section>

    <section class="card">
      <h2>Reconstructed Escrow Contract Lifecycles</h2>
      <div class="grid-2">
        {''.join(escrow_cards_html)}
      </div>
    </section>

    <section class="card">
      <h2>Verifiable Stellar Testnet Transaction Timeline</h2>
      <div style="overflow-x:auto;">
        <table>
          <thead>
            <tr>
              <th>Step</th>
              <th>Amount</th>
              <th>Ledger</th>
              <th>Tx Hash</th>
              <th>ClaimableBalance ID</th>
              <th>Proof Links</th>
            </tr>
          </thead>
          <tbody>
            {''.join(tx_rows_html)}
          </tbody>
        </table>
      </div>
    </section>

    <section class="card">
      <h2>Automated Offline Audit Verification</h2>
      <table>
        <thead>
          <tr>
            <th>Status</th>
            <th>Check</th>
            <th>Detail</th>
          </tr>
        </thead>
        <tbody>
          {''.join(check_rows_html)}
        </tbody>
      </table>
    </section>

    <footer>
      Generated locally by <strong>stellar-agent-escrow</strong> &middot; Stellar Hacks: Full Orbit
    </footer>
  </div>
</body>
</html>
"""

    leaked_label = contains_stellar_secret(html_doc)
    if leaked_label is not None:
        raise ValueError(f"Refusing to emit HTML report: detected {leaked_label}")
    return html_doc


def write_audit_report(
    receipts_path: str | Path,
    out_html: str | Path,
    out_json: str | Path | None = None,
    title: str = "Stellar Agent Escrow — Audit & Lifecycle Dashboard",
) -> ReceiptAuditReport:
    """Load receipts from disk, run offline verification, and write static HTML (+ optional JSON)."""
    receipts = load_receipts(receipts_path)
    report = verify_receipts_offline(receipts)
    html_text = generate_audit_html(receipts, report=report, title=title)

    html_path = Path(out_html)
    html_path.parent.mkdir(parents=True, exist_ok=True)
    html_path.write_text(html_text, encoding="utf-8")

    if out_json is not None:
        json_text = report.to_json(indent=2)
        leaked = contains_stellar_secret(json_text)
        if leaked is not None:
            raise ValueError(f"Refusing to emit JSON report: detected {leaked}")
        json_path = Path(out_json)
        json_path.parent.mkdir(parents=True, exist_ok=True)
        json_path.write_text(json_text, encoding="utf-8")

    return report
