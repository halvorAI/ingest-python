"""APE v0.1, v0.2 and v0.3 validation before signing, so a malformed event is dropped and reported, never sent.

Mirrors the TypeScript SDK's zod model (`packages/schema/src/ape.ts`), which matches the published
JSON Schemas at https://schema.halvorai.com/ape/v0.1.json and /ape/v0.2.json, plus the card-number
guard. A `0.1` event that uses a v0.2 field is refused, as the v0.1 schema refuses it, and a `0.1` or
`0.2` event that uses a v0.3 field is refused too.
"""

from __future__ import annotations

import re
from datetime import datetime
from typing import Annotated, Any, Literal, Mapping, Union

from pydantic import (
    AfterValidator,
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    TypeAdapter,
    ValidationError,
    model_validator,
)

from .text import utf16_len


def _rfc3339(value: str) -> str:
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(\.\d+)?(Z|[+-]\d{2}:\d{2})", value):
        raise ValueError("must be an RFC 3339 date-time with an offset")
    datetime.fromisoformat(value.replace("Z", "+00:00"))
    return value


def _url(value: str) -> str:
    if not re.fullmatch(r"[a-zA-Z][a-zA-Z0-9+.-]*://\S+", value):
        raise ValueError("must be a URL")
    return value


def _max(n: int) -> Any:
    """Limit in UTF-16 code units, as the API and the JSON Schema (via JavaScript) count them."""

    def check(value: str) -> str:
        if utf16_len(value) > n:
            raise ValueError(f"must be at most {n} UTF-16 code units")
        return value

    return AfterValidator(check)


S16 = Annotated[str, StringConstraints(strict=True), _max(16)]
S32 = Annotated[str, StringConstraints(strict=True), _max(32)]
S64 = Annotated[str, StringConstraints(strict=True), _max(64)]
S128 = Annotated[str, StringConstraints(strict=True), _max(128)]
S256 = Annotated[str, StringConstraints(strict=True), _max(256)]
S500 = Annotated[str, StringConstraints(strict=True), _max(500)]
EventId = Annotated[str, StringConstraints(strict=True, min_length=8, max_length=128)]
DateTime = Annotated[str, StringConstraints(strict=True), AfterValidator(_rfc3339)]
Url = Annotated[str, StringConstraints(strict=True), AfterValidator(_url)]
Country = Annotated[str, StringConstraints(strict=True, pattern=r"^[A-Z]{2}$")]
Caip2 = Annotated[str, StringConstraints(strict=True, pattern=r"^[-a-z0-9]{3,8}:[-_a-zA-Z0-9]{1,32}$")]
Sha256 = Annotated[str, StringConstraints(strict=True, pattern=r"^sha256:[0-9a-f]{64}$")]
AmountValue = Annotated[str, StringConstraints(strict=True, pattern=r"^(0|[1-9][0-9]*)$")]
Currency = Annotated[str, StringConstraints(strict=True, pattern=r"^[A-Z]{3}$")]
FourDigits = Annotated[str, StringConstraints(strict=True, pattern=r"^[0-9]{4}$")]
RefValue = Union[Annotated[str, StringConstraints(strict=True)], Annotated[int, Field(strict=True)]]
CheckoutDigest = Annotated[str, StringConstraints(strict=True, pattern=r"^[A-Za-z0-9_-]{43}$")]
GapReason = Literal["not_visible_to_observer", "not_provided"]
# v0.3 (§6.2.1): one value on both sides of a payment, derived from the rail.
JOIN_KEY = re.compile(r"^[a-z0-9]+:[!-~]{1,250}$")
JoinKey = Annotated[str, StringConstraints(strict=True, pattern=r"^[a-z0-9]+:[!-~]{1,250}$")]
# v0.3 (§6.2.1): the join_key prefixes each rail may use. `checkout:` (AP2 and Verifiable Intent)
# fits any rail; the others name an id the rail itself issues, so they fit only that rail.
JOIN_KEY_PREFIXES: dict[str, tuple[str, ...]] = {
    "x402": ("x402", "checkout"),
    "card": ("card", "checkout"),
    "stripe": ("card", "checkout"),
    "bank_transfer": ("bank", "checkout"),
    "stablecoin": ("checkout",),
    "mpp": ("checkout",),
}
StreamId = Annotated[str, StringConstraints(strict=True, pattern=r"^[A-Za-z0-9_-]{8,64}$")]


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    @model_validator(mode="before")
    @classmethod
    def _no_nulls(cls, data: Any) -> Any:
        # The JSON Schema has no nullable fields: an optional field is left out, never null.
        if isinstance(data, Mapping):
            nulls = [k for k, v in data.items() if v is None]
            if nulls:
                raise ValueError(f"null is not allowed for {', '.join(map(str, nulls))}; leave the field out")
        return data



class Source(_Strict):
    id: S64
    sdk: S64
    adapter: Literal[
        "stripe", "stripe-issuing", "x402-client", "x402-server", "mpp-server", "mcp", "manual", "custom"
    ]
    perspective: Literal["payer", "payee", "facilitator", "network"] | None = None
    # v0.3 (§6.2.1): a self-hosted stream is a chain of seq and prev_hash per process.
    stream_id: StreamId | None = None
    seq: Annotated[int, Field(strict=True, ge=1)] | None = None
    prev_hash: Sha256 | None = None

    @model_validator(mode="after")
    def _stream(self) -> "Source":
        if (self.seq is None) != (self.stream_id is None):
            raise ValueError("seq and stream_id go together")
        if self.prev_hash is not None and self.seq is None:
            raise ValueError("prev_hash needs seq")
        if self.seq is not None and self.seq >= 2 and self.prev_hash is None:
            raise ValueError("prev_hash is required when seq is 2 or more")
        if self.seq == 1 and self.prev_hash is not None:
            raise ValueError("the first event of a stream has no prev_hash")
        return self


class PaymentAddress(_Strict):
    network: Caip2
    address: Annotated[str, StringConstraints(strict=True, min_length=1), _max(128)]


class Kya(_Strict):
    provider: S64
    subject: S256
    assurance: S64 | None = None
    verified_at: DateTime | None = None


class Agent(_Strict):
    id: S128
    name: S128 | None = None
    framework: S64 | None = None
    version: S64 | None = None
    key_thumbprint: S64 | None = None
    kya: Kya | None = None
    # v0.3 (§6.2.1): the wallets the agent pays from.
    payment_addresses: Annotated[list[PaymentAddress], Field(max_length=8)] | None = None


class Owner(_Strict):
    id: S128
    type: Literal["person", "business", "unknown"]
    unknown_reason: GapReason | None = None
    display_name: S128 | None = None
    country: Country | None = None
    kyc_ref: S128 | None = None

    @model_validator(mode="after")
    def _reason_only_when_unknown(self) -> "Owner":
        if self.unknown_reason is not None and self.type != "unknown":
            raise ValueError("unknown_reason only with type unknown")
        return self


class Instruction(_Strict):
    id: S128
    hash: Sha256
    summary: S500 | None = None
    channel: Literal["chat", "api", "schedule", "email", "agent", "other"] | None = None
    issued_at: DateTime | None = None
    tool_call_id: S128 | None = None
    normalised_hash: Sha256 | None = None
    normalisation: Literal["ws-lower-v1"] | None = None

    @model_validator(mode="after")
    def _normalisation_pair(self) -> "Instruction":
        if (self.normalised_hash is None) != (self.normalisation is None):
            raise ValueError("normalised_hash and normalisation go together")
        return self


class Asset(_Strict):
    network: Caip2
    address: S128
    symbol: S16 | None = None
    decimals: Annotated[int, Field(strict=True, ge=0, le=36)] | None = None


class MinorAmount(_Strict):
    value: AmountValue
    unit: Literal["minor"]
    currency: Currency
    asset: Asset | None = None


class AtomicAmount(_Strict):
    value: AmountValue
    unit: Literal["atomic"]
    asset: Asset
    currency: Currency | None = None


Amount = Annotated[Union[MinorAmount, AtomicAmount], Field(discriminator="unit")]
PaymentStatus = Literal["requested", "authorized", "settled", "failed", "refunded", "disputed"]


class Fee(_Strict):
    kind: Literal["bridge", "network", "slippage", "platform", "fx", "other"]
    amount: Amount


class Intermediary(_Strict):
    name: S128 | None = None
    id: S128 | None = None
    ref_tag: S128 | None = None


class _PaymentBase(_Strict):
    payment_id: S256
    amount: Amount
    payer_amount: Amount | None = None
    fees: Annotated[list[Fee], Field(max_length=8)] | None = None
    checkout_digest: CheckoutDigest | None = None
    intermediary: Intermediary | None = None
    status: PaymentStatus
    failure_reason: S128 | None = None
    description: S256 | None = None
    category: S64 | None = None
    # v0.3 (§6.2.1)
    join_key: JoinKey | None = None
    settled_at: DateTime | None = None
    settled_at_source: Literal["block", "network", "processor"] | None = None

    @model_validator(mode="after")
    def _failure_reason(self) -> "_PaymentBase":
        if self.status == "failed" and self.failure_reason is None:
            raise ValueError("failure_reason is required when status is failed")
        if (self.settled_at is None) != (self.settled_at_source is None):
            raise ValueError("settled_at and settled_at_source go together")
        rail = getattr(self, "rail", None)
        allowed = JOIN_KEY_PREFIXES.get(rail) if isinstance(rail, str) else None
        if self.join_key is not None and allowed is not None:
            if self.join_key.split(":", 1)[0] not in allowed:
                starts = ": or ".join(allowed)
                raise ValueError(f"a {rail} payment's join_key starts with {starts}:")
        return self


class StripeRef(_Strict):
    account: RefValue | None = None
    payment_intent: RefValue | None = None
    charge: RefValue | None = None
    refund: RefValue | None = None
    dispute: RefValue | None = None
    shared_payment_token: RefValue | None = None


class CardRef(_Strict):
    authorization_id: RefValue | None = None
    transaction_id: RefValue | None = None
    network_transaction_id: RefValue | None = None
    processor: RefValue | None = None


class X402Ref(_Strict):
    scheme: RefValue | None = None
    network: RefValue | None = None
    nonce: RefValue | None = None
    tx_hash: RefValue | None = None
    facilitator: RefValue | None = None
    payment_flow: RefValue | None = None
    submitter: RefValue | None = None


class MppRef(_Strict):
    method: RefValue | None = None
    challenge_id: RefValue | None = None
    payment_intent: RefValue | None = None
    tx_hash: RefValue | None = None


class StablecoinRef(_Strict):
    network: RefValue | None = None
    tx_hash: RefValue | None = None
    log_index: RefValue | None = None
    submitter: RefValue | None = None


class BankTransferRef(_Strict):
    scheme: RefValue | None = None
    end_to_end_id: RefValue | None = None
    pisp: RefValue | None = None


class StripePayment(_PaymentBase):
    rail: Literal["stripe"]
    rail_ref: StripeRef


class CardPayment(_PaymentBase):
    rail: Literal["card"]
    rail_ref: CardRef


class X402Payment(_PaymentBase):
    rail: Literal["x402"]
    rail_ref: X402Ref


class MppPayment(_PaymentBase):
    rail: Literal["mpp"]
    rail_ref: MppRef


class StablecoinPayment(_PaymentBase):
    rail: Literal["stablecoin"]
    rail_ref: StablecoinRef


class BankTransferPayment(_PaymentBase):
    rail: Literal["bank_transfer"]
    rail_ref: BankTransferRef


Payment = Annotated[
    Union[StripePayment, CardPayment, X402Payment, MppPayment, StablecoinPayment, BankTransferPayment],
    Field(discriminator="rail"),
]


class Wallet(_Strict):
    network: Caip2
    address: S128


class ReceiptKey(_Strict):
    kid: S128 | None = None
    jwk: dict[str, Any] | None = None
    jwks_uri: Url | None = None


class Payee(_Strict):
    type: Literal["merchant", "api_provider", "wallet", "business", "person"]
    name: S256 | None = None
    id: S128 | None = None
    website: Url | None = None
    country: Country | None = None
    mcc: FourDigits | None = None
    wallet: Wallet | None = None
    resource_url: Url | None = None
    receipt_key: ReceiptKey | None = None

    @model_validator(mode="after")
    def _identified(self) -> "Payee":
        if self.name is None and self.wallet is None and self.id is None:
            raise ValueError("payee needs at least one of name, wallet or id")
        return self


class Instrument(_Strict):
    type: Literal["card", "agentic_token", "stripe_spt", "wallet", "bank_account"]
    network: S32 | None = None
    last4: FourDigits | None = None
    par: S64 | None = None
    token_ref: S128 | None = None
    wallet: Wallet | None = None
    issuer: S128 | None = None


class Evidence(_Strict):
    kind: Literal[
        "ap2.payment_mandate",
        "ap2.checkout_mandate",
        "vi.chain",
        "tap.signature",
        "x402.payment_payload",
        "x402.settlement",
        "mpp.receipt",
        "stripe.object",
        "agentic_token.metadata",
        "kya.attestation",
        "chain.receipt",
        "tool.response",
    ]
    format: Literal["sd-jwt", "kb-sd-jwt", "jws", "http-signature", "json"]
    value: Union[Annotated[str, StringConstraints(strict=True)], dict[str, Any]] | None = None
    uri: Url | None = None
    sha256: Sha256
    captured_at: DateTime | None = None

    @model_validator(mode="after")
    def _one_of(self) -> "Evidence":
        if (self.value is None) == (self.uri is None):
            raise ValueError("evidence needs exactly one of value or uri")
        return self


class Related(_Strict):
    previous_event_id: S128 | None = None
    corrects_event_id: S128 | None = None
    session_id: S128 | None = None


Labels = Annotated[dict[S64, S256], Field(max_length=20)]


class Delivery(_Strict):
    request_sha256: Sha256 | None = None
    response_sha256: Sha256 | None = None
    response_bytes: Annotated[int, Field(strict=True, ge=0)] | None = None
    http_status: Annotated[int, Field(strict=True, ge=100, le=599)] | None = None
    summary: S256 | None = None


class AttributionGap(_Strict):
    field: Literal["owner", "agent", "instruction", "mandate"]
    reason: GapReason


def _unique_gap_fields(gaps: list[AttributionGap] | None) -> list[AttributionGap] | None:
    if gaps is not None and len({g.field for g in gaps}) != len(gaps):
        raise ValueError("each attribution gap field at most once")
    return gaps


AttributionGaps = Annotated[list[AttributionGap], Field(max_length=4), AfterValidator(_unique_gap_fields)]


class Report(_Strict):
    channel: Literal["chat", "api", "email", "other"] | None = None
    summary: S500 | None = None
    payments_claimed: Annotated[int, Field(strict=True, ge=0)] | None = None
    amount_claimed: Amount | None = None
    body_sha256: Sha256


V02_EVIDENCE_KINDS = ("chain.receipt", "tool.response")


def v02_fields_used(event: Mapping[str, Any]) -> list[str]:
    """Paths of APE v0.2 fields in an event, so a `0.1` event that uses one can be refused."""

    def obj(v: Any) -> Mapping[str, Any]:
        return v if isinstance(v, Mapping) else {}

    out: list[str] = []
    if event.get("type") == "agent.reported":
        out.append("type")
    out += [k for k in ("attribution_gaps", "delivery", "report") if k in event]
    if "perspective" in obj(event.get("source")):
        out.append("source.perspective")
    owner = obj(event.get("owner"))
    if owner.get("type") == "unknown":
        out.append("owner.type")
    if "unknown_reason" in owner:
        out.append("owner.unknown_reason")
    instruction = obj(event.get("instruction"))
    out += [f"instruction.{k}" for k in ("normalised_hash", "normalisation") if k in instruction]
    payment = obj(event.get("payment"))
    out += [f"payment.{k}" for k in ("payer_amount", "fees", "checkout_digest", "intermediary") if k in payment]
    if "submitter" in obj(payment.get("rail_ref")):
        out.append("payment.rail_ref.submitter")
    if "receipt_key" in obj(event.get("payee")):
        out.append("payee.receipt_key")
    evidence = event.get("evidence")
    if isinstance(evidence, list):
        out += [f"evidence.{i}.kind" for i, e in enumerate(evidence) if obj(e).get("kind") in V02_EVIDENCE_KINDS]
    return out


# RFC 7638 JWK thumbprint: base64url SHA-256 with no padding (APE v0.3).
JWK_THUMBPRINT = re.compile(r"^[A-Za-z0-9_-]{43}$")


def v03_gaps_required(event: Mapping[str, Any]) -> list[str]:
    """Fields an event leaves out or marks unknown, each of which v0.3 requires in `attribution_gaps`.

    Silence about a missing instruction, owner or agent must not read as "no gaps"
    (`specs/02-ape-schema.md` §6.2). An `agent.reported` event always has an instruction.
    """

    def obj(v: Any) -> Mapping[str, Any]:
        return v if isinstance(v, Mapping) else {}

    out: list[str] = []
    if obj(event.get("agent")).get("id") == "unattributed":
        out.append("agent")
    if obj(event.get("owner")).get("type") == "unknown":
        out.append("owner")
    if event.get("type") != "agent.reported" and event.get("instruction") is None:
        out.append("instruction")
    return out


def v03_fields_used(event: Mapping[str, Any]) -> list[str]:
    """Paths of the APE v0.3 optional fields in an event, so a `0.1` or `0.2` event using one is refused."""

    def obj(v: Any) -> Mapping[str, Any]:
        return v if isinstance(v, Mapping) else {}

    source = obj(event.get("source"))
    payment = obj(event.get("payment"))
    out = [f"source.{k}" for k in ("stream_id", "seq", "prev_hash") if k in source]
    if "payment_addresses" in obj(event.get("agent")):
        out.append("agent.payment_addresses")
    out += [f"payment.{k}" for k in ("join_key", "settled_at", "settled_at_source") if k in payment]
    return out


class _Versioned(_Strict):
    @model_validator(mode="before")
    @classmethod
    def _v02_only_in_v02(cls, data: Any) -> Any:
        if isinstance(data, Mapping) and data.get("ape_version") == "0.1":
            used = v02_fields_used(data)
            if used:
                raise ValueError(f"v0.2 field in a 0.1 event: {', '.join(used)}")
        if isinstance(data, Mapping) and data.get("ape_version") in ("0.1", "0.2"):
            used = v03_fields_used(data)
            if used:
                raise ValueError(f"v0.3 field in a 0.1 or 0.2 event: {', '.join(used)}")
        if isinstance(data, Mapping) and data.get("ape_version") == "0.3":
            thumbprint = (data.get("agent") or {}).get("key_thumbprint") if isinstance(data.get("agent"), Mapping) else None
            if isinstance(thumbprint, str) and not JWK_THUMBPRINT.match(thumbprint):
                raise ValueError("agent.key_thumbprint: not an RFC 7638 JWK thumbprint")
            gaps = data.get("attribution_gaps")
            declared = {g.get("field") for g in gaps if isinstance(g, Mapping)} if isinstance(gaps, list) else set()
            missing = [f for f in v03_gaps_required(data) if f not in declared]
            if missing:
                raise ValueError(f"attribution_gaps: missing and not declared: {', '.join(missing)}")
        return data


def contains_pan(text: str) -> bool:
    """True when text holds a Luhn-valid run of 13 to 19 digits (spaces or dashes allowed)."""
    # Same boundaries as the redaction: digits glued to letters (hex, base64, ids) are not a card.
    for run in re.findall(r"(?<![0-9A-Za-z])\d(?:[ -]?\d)*(?![0-9A-Za-z])", text):
        digits = re.sub(r"[ -]", "", run)
        if 13 <= len(digits) <= 19 and _luhn(digits):
            return True
    return False


def _luhn(digits: str) -> bool:
    total = 0
    for i, ch in enumerate(reversed(digits)):
        d = ord(ch) - 48
        if i % 2 == 1:
            d *= 2
            if d > 9:
                d -= 9
        total += d
    return total % 10 == 0


class ApeEvent(_Versioned):
    ape_version: Literal["0.1", "0.2", "0.3"]
    id: EventId
    type: Literal[
        "payment.requested",
        "payment.authorized",
        "payment.settled",
        "payment.failed",
        "payment.refunded",
        "payment.disputed",
    ]
    occurred_at: DateTime
    environment: Literal["test", "live"]
    source: Source
    agent: Agent
    owner: Owner
    instruction: Instruction | None = None
    payment: Payment
    payee: Payee
    instrument: Instrument | None = None
    evidence: Annotated[list[Evidence], Field(max_length=16)] | None = None
    related: Related | None = None
    labels: Labels | None = None
    attribution_gaps: AttributionGaps | None = None
    delivery: Delivery | None = None

    @model_validator(mode="after")
    def _no_card_numbers(self) -> "ApeEvent":
        texts = [
            self.payment.description,
            self.payment.category,
            self.payment.failure_reason,
            self.instruction.summary if self.instruction else None,
            self.agent.name,
            self.owner.display_name,
            self.payee.name,
            self.payee.website,
            self.payee.resource_url,
            self.delivery.summary if self.delivery else None,
            *(self.labels or {}).keys(),
            *(self.labels or {}).values(),
        ]
        if any(t is not None and contains_pan(t) for t in texts):
            raise ValueError("pan_detected")
        return self


class ApeReportEvent(_Versioned):
    """APE v0.2 `agent.reported`: what the agent told its owner. Not a payment."""

    ape_version: Literal["0.1", "0.2", "0.3"]
    id: EventId
    type: Literal["agent.reported"]
    occurred_at: DateTime
    environment: Literal["test", "live"]
    source: Source
    agent: Agent
    owner: Owner
    instruction: Instruction
    report: Report
    evidence: Annotated[list[Evidence], Field(max_length=16)] | None = None
    related: Related | None = None
    labels: Labels | None = None
    attribution_gaps: AttributionGaps | None = None

    @model_validator(mode="after")
    def _no_card_numbers(self) -> "ApeReportEvent":
        texts = [
            self.report.summary,
            self.instruction.summary,
            self.agent.name,
            self.owner.display_name,
            *(self.labels or {}).keys(),
            *(self.labels or {}).values(),
        ]
        if any(t is not None and contains_pan(t) for t in texts):
            raise ValueError("pan_detected")
        return self


_EVENT = TypeAdapter(ApeEvent)
_REPORT = TypeAdapter(ApeReportEvent)


def validate_event(event: Mapping[str, Any]) -> list[str]:
    """Problems with the event, as `path: message` strings. Empty when the event is valid."""
    try:
        adapter = _REPORT if event.get("type") == "agent.reported" else _EVENT
        adapter.validate_python(dict(event))
        return []
    except ValidationError as exc:
        return [".".join(str(p) for p in err["loc"]) + ": " + err["msg"] for err in exc.errors()]
