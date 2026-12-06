"""APE v0.3 optional fields (halvorai-app P9.57, P9.59): validation and emission match the TypeScript SDK."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any, Callable

import pytest

from halvorai_ingest import HalvorClient, agent_context, verify_event
from halvorai_ingest.canonical import canonicalize
from halvorai_ingest.client import derive_join_key
from halvorai_ingest.stripe.map import map_stripe_event
from halvorai_ingest.validate import v03_fields_used, validate_event

V03 = Path(__file__).parent / "fixtures" / "ape-v0.3"
VECTOR = Path(__file__).parent / "fixtures" / "sign-vector.json"
STRIPE = Path(__file__).parent / "fixtures" / "stripe"


def load(name: str) -> dict[str, Any]:
    data: dict[str, Any] = json.loads((V03 / name).read_text(encoding="utf-8"))
    return data


@pytest.mark.parametrize("name", sorted(p.name for p in V03.glob("*.json")))
def test_the_published_v03_examples_are_valid(name: str) -> None:
    assert validate_event(load(name)) == []


def test_a_02_event_cannot_use_a_v03_field() -> None:
    event = load("stablecoin-settled-payer-side.v0.3.json")
    event["ape_version"] = "0.2"
    assert v03_fields_used(event)
    assert validate_event(event)


@pytest.mark.parametrize(
    "mutate",
    [
        lambda e: e["source"].pop("seq"),  # stream_id without seq
        lambda e: e["source"].pop("prev_hash"),  # seq 2 or more needs prev_hash
        lambda e: e["source"].update(seq=1),  # seq 1 has no prev_hash
        lambda e: e["source"].update(seq=0),  # seq starts at 1
        lambda e: e["payment"].pop("settled_at_source"),
        lambda e: e["payment"].update(join_key="X402:not-lowercase-prefix"),
        lambda e: e["payment"].update(join_key="x402:has space"),
        lambda e: e["payment"].update(join_key="x402:eip155:8453:0xab"),  # stablecoin takes checkout: only
        lambda e: e["payment"].update(join_key="bank:E2E-1"),
        lambda e: e["agent"].update(payment_addresses=[{"network": "eip155:8453", "address": ""}]),
    ],
)
def test_the_v03_field_rules(mutate: Callable[[dict[str, Any]], Any]) -> None:
    event = load("stablecoin-settled-payer-side.v0.3.json")
    assert event["source"].get("seq", 0) >= 2
    mutate(event)
    assert validate_event(event)


def test_an_x402_payment_refuses_a_card_join_key() -> None:
    event = load("x402-settled-payee-observed.v0.3.json")
    assert validate_event(event) == []
    event["payment"]["join_key"] = "card:583012"
    assert validate_event(event)


def _client(**kwargs: Any) -> tuple[HalvorClient, list[dict[str, Any]], list[dict[str, Any]]]:
    data = json.loads(VECTOR.read_text(encoding="utf-8"))
    envelopes: list[dict[str, Any]] = []
    errors: list[dict[str, Any]] = []
    client = HalvorClient(
        source_key=data["private_jwk"],
        environment="test",
        sink=lambda batch: envelopes.extend(batch),
        on_error=errors.append,
        exit_hook=False,
        **kwargs,
    )
    return client, envelopes, errors


PAYMENT = {
    "payment_id": "pi_1",
    "rail": "stripe",
    "amount": {"value": "41200", "unit": "minor", "currency": "USD"},
    "status": "settled",
    "rail_ref": {"payment_intent": "pi_1"},
}
BASE = {"type": "payment.settled", "payment": PAYMENT, "payee": {"type": "merchant", "name": "Shop"}}


def _sha(event: dict[str, Any]) -> str:
    return "sha256:" + hashlib.sha256(canonicalize(event).encode("utf-8")).hexdigest()


def test_by_default_no_v03_field_is_sent_and_the_context_agent_is_untouched() -> None:
    client, envelopes, errors = _client()
    agent = {"id": "agt_1", "payment_addresses": [{"network": "eip155:8453", "address": "0x1"}]}
    with agent_context(agent=agent):
        client.emit(
            {
                **BASE,
                "payment": {**PAYMENT, "join_key": "card:1", "settled_at": "2026-12-04T10:00:00.000Z",
                            "settled_at_source": "processor"},
                "source": {"stream_id": "proc_12345678", "seq": 1},
            }
        )
    client.flush()
    assert errors == []
    event = envelopes[0]["event"]
    assert event["ape_version"] == "0.2"
    assert event["agent"] == {"id": "agt_1"}
    assert "join_key" not in event["payment"] and "settled_at" not in event["payment"]
    assert "seq" not in event["source"]
    assert len(agent["payment_addresses"]) == 1


def test_at_03_the_events_of_a_client_are_chained() -> None:
    data = json.loads(VECTOR.read_text(encoding="utf-8"))
    client, envelopes, errors = _client(max_ape_version="0.3")
    client.emit(BASE)
    client.emit({**BASE, "source": {"stream_id": "caller_stream", "seq": 9}})
    client.emit(BASE)
    client.flush()
    assert errors == []
    events = [e["event"] for e in envelopes]
    assert [e["ape_version"] for e in events] == ["0.3", "0.3", "0.3"]
    assert [e["source"]["seq"] for e in events] == [1, 2, 3]
    stream_id = events[0]["source"]["stream_id"]
    assert 8 <= len(stream_id) <= 64
    assert all(e["source"]["stream_id"] == stream_id for e in events)
    assert "prev_hash" not in events[0]["source"]
    assert events[1]["source"]["prev_hash"] == _sha(events[0])
    assert events[2]["source"]["prev_hash"] == _sha(events[1])
    for env in envelopes:
        assert verify_event(env["event"], env["sig"], data["public_jwk"])


def test_at_03_a_refused_event_leaves_no_hole() -> None:
    client, envelopes, errors = _client(max_ape_version="0.3")
    client.emit(BASE)
    client.emit({**BASE, "payment": {**PAYMENT, "amount": {"value": "not a number"}}})
    client.emit(BASE)
    client.flush()
    assert [e["code"] for e in errors] == ["invalid_event"]
    assert [e["event"]["source"]["seq"] for e in envelopes] == [1, 2]


def test_at_03_the_join_key_comes_from_the_rail_unless_given() -> None:
    client, envelopes, errors = _client(max_ape_version="0.3")
    digest = "Xk3h2m8QpL0vN7rT4yW1zA6bC9dE5fG2hJ8kM3nP0qR"
    client.emit({**BASE, "payment": {**PAYMENT, "checkout_digest": digest}})
    client.emit({**BASE, "payment": {**PAYMENT, "join_key": "card:MCC123"}})
    client.emit(BASE)
    client.flush()
    assert errors == []
    assert [e["event"]["payment"].get("join_key") for e in envelopes] == [
        f"checkout:{digest}",
        "card:MCC123",
        None,
    ]


def test_join_key_derivation() -> None:
    assert derive_join_key({"rail": "x402", "rail_ref": {"network": "eip155:8453", "nonce": "0xAB"}}) == (
        "x402:eip155:8453:0xab"
    )
    assert derive_join_key({"rail": "card", "rail_ref": {"network_transaction_id": "583012"}}) == "card:583012"
    assert derive_join_key({"rail": "bank_transfer", "rail_ref": {"end_to_end_id": "E2E-1"}}) == "bank:E2E-1"
    assert derive_join_key({"rail": "stripe", "rail_ref": {}}) is None


def test_stripe_takes_settled_at_and_the_card_join_key_from_an_expanded_latest_charge() -> None:
    event = json.loads((STRIPE / "payment_intent.succeeded.json").read_text(encoding="utf-8"))
    event["data"]["object"]["latest_charge"] = {
        "id": "ch_1",
        "created": 1764842400,
        "payment_method_details": {"card": {"network_transaction_id": "583012345678901"}},
    }
    mapped = map_stripe_event(event)
    assert mapped is not None
    assert mapped["payment"]["settled_at"] == "2025-12-04T10:00:00.000Z"
    assert mapped["payment"]["settled_at_source"] == "processor"
    assert mapped["payment"]["join_key"] == "card:583012345678901"

    plain = map_stripe_event(json.loads((STRIPE / "payment_intent.succeeded.json").read_text(encoding="utf-8")))
    assert plain is not None and "settled_at" not in plain["payment"]
