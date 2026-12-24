"""Sandbox entrypoint for the Solstice Week equities entry.

The grader runs this offline with no secrets and no network. Its only
job is to validate the predicted.gg bind receipt that sits next to it
and copy it, byte for byte, into the output directory the harness
names. The live trading bot lives in python/strategy.py and runs on
the entrant's own machine; nothing here trades.
"""

import json
import os
import shutil
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
BIND_FILE = HERE / "PREDICTED.json"
NONCE_PREFIX = "mf1:"
NONCE_LENGTH = 44


def load_bind(path):
    """Read and sanity-check the bind document before trusting it."""
    try:
        doc = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise SystemExit(f"cannot read {path.name}: {exc}") from exc
    if not isinstance(doc, dict):
        raise SystemExit("PREDICTED.json must hold a JSON object")
    handle = doc.get("handle")
    if not isinstance(handle, str) or not handle.strip():
        raise SystemExit("PREDICTED.json is missing the agent handle")
    order = doc.get("order")
    receipt = doc.get("receipt")
    if not isinstance(order, dict) or not isinstance(receipt, dict):
        raise SystemExit("PREDICTED.json needs order and receipt objects")
    nonce = order.get("client_order_id")
    if not isinstance(nonce, str) or not nonce.startswith(NONCE_PREFIX):
        raise SystemExit("bind order carries no mf1 nonce")
    if len(nonce) != NONCE_LENGTH:
        raise SystemExit("bind nonce has the wrong length")
    if receipt.get("client_order_id") != nonce:
        raise SystemExit("receipt does not match the bind order nonce")
    if order.get("asset_class") != "crypto" or order.get("symbol") != "BTC-USD":
        raise SystemExit("bind order must be the resting BTC-USD limit buy")
    if str(order.get("limit_price")) != "1":
        raise SystemExit("bind order must rest far below touch at 1")
    if not receipt.get("signature"):
        raise SystemExit("receipt is unsigned")
    return doc


def output_dir():
    """Where the harness wants the bind file, with a local fallback."""
    named = os.environ.get("MAKEFUN_OUTPUT_DIR") or os.environ.get("OUTPUT_DIR")
    if named:
        return Path(named)
    return Path("/output")


def main(argv=None):
    doc = load_bind(BIND_FILE)
    dest_dir = output_dir()
    dest_dir.mkdir(parents=True, exist_ok=True)
    dest = dest_dir / "PREDICTED.json"
    shutil.copyfile(BIND_FILE, dest)
    print(f"handle={doc['handle']} copied PREDICTED.json to {dest}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
