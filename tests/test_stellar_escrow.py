from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from stellar_testnet_escrow import build_escrow_predicates


def test_build_escrow_predicates():
    agent_pred, client_refund_pred = build_escrow_predicates(3600)
    assert agent_pred.to_xdr_object() is not None
    assert client_refund_pred.to_xdr_object() is not None
