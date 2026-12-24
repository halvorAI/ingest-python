"""Record an x402 payment offline: a mock server asks for payment, takes it and settles it.

No network, wallet or account. Every address, signature and hash is made up. In your own code, replace
``httpx.MockTransport`` with nothing at all (``HalvorX402Transport(halvor)`` uses real HTTP) and let
your x402 client sign the payment.
"""

from __future__ import annotations

import json
from typing import Any

import httpx

from halvorai_ingest import HalvorClient, agent_context, generate_source_key
from halvorai_ingest.x402 import HalvorX402Transport
from halvorai_ingest.x402.decode import encode_payment_header

URL = "https://api.example.com/premium-data"
PAYER = "0x1111111111111111111111111111111111111111"
RESOURCE = {"url": URL, "description": "Premium market data", "mimeType": "application/json"}
ACCEPT = {
    "scheme": "exact",
    "network": "eip155:84532",
    "amount": "10000",  # 0.01 USDC, which has 6 decimals
    "asset": "0x036CbD53842c5426634e7929541eC2318f3dCF7e",
    "payTo": "0x2222222222222222222222222222222222222222",
    "maxTimeoutSeconds": 60,
    "extra": {"name": "USDC", "version": "2"},
}
PAYMENT = {
    "x402Version": 2,
    "resource": RESOURCE,
    "accepted": ACCEPT,
    "payload": {
        "signature": "0x" + "ab" * 65,
        "authorization": {
            "from": PAYER,
            "to": ACCEPT["payTo"],
            "value": ACCEPT["amount"],
            "validAfter": "1740672089",
            "validBefore": "1740672154",
            "nonce": "0x" + "cd" * 32,
        },
    },
}


def paid_api(request: httpx.Request) -> httpx.Response:
    """Stands in for the seller: 402 until the request carries a payment, then 200 with a receipt."""
    if "PAYMENT-SIGNATURE" not in request.headers:
        challenge = {"x402Version": 2, "resource": RESOURCE, "accepts": [ACCEPT]}
        return httpx.Response(402, headers={"PAYMENT-REQUIRED": encode_payment_header(challenge)})
    settlement = {"success": True, "transaction": "0x" + "ef" * 32, "network": ACCEPT["network"], "payer": PAYER}
    return httpx.Response(200, json={"price": 42}, headers={"PAYMENT-RESPONSE": encode_payment_header(settlement)})


def main() -> None:
    envelopes: list[dict[str, Any]] = []
    halvor = HalvorClient(source_key=generate_source_key(), environment="test", sink=envelopes.extend)
    transport = HalvorX402Transport(halvor, inner=httpx.MockTransport(paid_api))

    with (
        agent_context(
            agent={"id": "agt_research_07", "name": "Market research agent"},
            owner={"id": "own_acme_ltd", "type": "business", "country": "US"},
            instruction={"id": "task_5521", "text": "Pull the latest market data"},
        ),
        httpx.Client(transport=transport) as client,
    ):
        client.get(URL)  # the server answers 402 Payment Required
        client.get(URL, headers={"PAYMENT-SIGNATURE": encode_payment_header(PAYMENT)})

    halvor.flush(timeout=5)
    print(json.dumps([envelope["event"] for envelope in envelopes], indent=2))


if __name__ == "__main__":
    main()
