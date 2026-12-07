# Changelog

## 0.8.0 (2026-12-07)

APE v0.3 is off by default: turn it on with `max_ape_version="0.3"` once your HalvorAI API accepts it. The default needs an API that accepts APE v0.2, because an event with no instruction now goes out as `0.2`.

### Added

- `max_ape_version="0.3"` sends every event as APE v0.3, chained per client by `source.stream_id`, `seq` and `prev_hash` (the SHA-256 of the previous event as signed; an event refused as invalid takes no place), with `payment.join_key` derived from the rail when you gave none. The default, `"0.2"`, leaves every v0.3 field out.
- The Stripe adapter maps an expanded `latest_charge` to `payment.settled_at` (`processor`) and a `card:` join key.
- Validation has the v0.3 optional fields: `payment.join_key`, `payment.settled_at` with `settled_at_source`, `source.stream_id` / `seq` / `prev_hash` and `agent.payment_addresses`. They are refused in a `0.1` or `0.2` event. A `join_key` whose prefix does not suit `payment.rail` is refused (`x402:` on x402, `card:` on card and Stripe, `bank:` on bank transfers, `checkout:` on any rail).
- An event that leaves out its instruction, owner or agent now declares each one as `not_provided` in `attribution_gaps`, after any gaps you or an adapter declared. Silence no longer reads as "no gaps" (APE v0.3). Events are still sent as `0.1` or `0.2`, the lowest version that holds them, so APIs that predate v0.3 keep accepting them. An event with no instruction now goes out as `0.2`.
- After a batch fails with no spool, or an event is refused locally as invalid, the next accepted batch carries `HalvorAI-Producer-Drops: dropped=<n>, invalid=<n>`, once. The API records it, so a gap in the stream is visible. APIs that predate it ignore the header.
- Validation accepts `ape_version` `0.3`: missing attribution must be declared in `attribution_gaps`, and `agent.key_thumbprint` must be an RFC 7638 JWK thumbprint.

## 0.7.0 (2026-11-25)

Needs a HalvorAI API that accepts APE v0.2. Events that use no v0.2 field are still sent as v0.1.

### Added

- APE v0.2 support. An event is sent as `0.2` only when it uses a v0.2 field, and the signature header follows. Validation accepts v0.1 and v0.2 and refuses v0.2 fields in a `0.1` event.
- `halvor.emit_report(instruction=..., report=...)` records what the agent told its owner about an instruction (`agent.reported`). The message is hashed locally and never sent. HalvorAI compares the report with the payments made under that instruction.
- v0.2 fields pass through `emit`: `payment.payer_amount`, `payment.fees`, `payment.checkout_digest`, `payment.intermediary`, `delivery`, `attribution_gaps`, `source.perspective` and `payee.receipt_key`.
- `"normalise": True` on an instruction given as `text` adds a `ws-lower-v1` hash, so two runs of one task that differ only in a local port or spacing match.
- x402: the server side sets `source.perspective: "payee"`, and without an agent context lists what it could not see (agent, owner, instruction, mandate) in `attribution_gaps`. The client side sets `"payer"`.

### Changed

- An owner nobody named is sent as `{"id": "unattributed", "type": "unknown"}` (APE v0.2). The `labels.owner_type: "unknown"` stopgap is gone. A Stripe event with an owner id but no `halvor_owner_type` sends `type: "unknown"`.

### Fixed

- x402: the payer wallet is no longer used as `agent.id`. Without an agent context the agent is `unattributed`, and the wallet stays in `instrument.wallet`. Before, a seller-side payment looked attributed when nothing was known about the agent.
- x402: payments without a nonce no longer share the id `x402:<network>:unknown`. The id falls back to `x402:<network>:tx:<transaction hash>`, then to `x402:<network>:event:<event id>`. A `tx:` id cannot join a payer-side record that has the nonce.

## 0.6.0

### Added

- `halvorai-ingest demo` (or `python -m halvorai_ingest demo`): signs one event with a fresh local key, verifies the signature, then changes the amount and shows the same check fail. No account or API key. The instruction text is hashed and never printed.

## 0.5.0

### Added

- Stripe adapter, `halvorai_ingest.stripe`, matching the Node.js and Go SDKs. `halvor.stripe(event)` maps a verified Stripe webhook event and queues it. PaymentIntent, refund and dispute events go on the `stripe` rail. Issuing authorization and transaction events go on the `card` rail. `map_stripe_event`, `stripe_webhook_handler` and `STRIPE_HANDLED_TYPES` are also exported. The adapter does not depend on the Stripe library.
- `tag_payment_intent` and `tag_issuing_card` write `metadata.halvor_*` from `agent_context` or from keyword overrides. These keys are agent id, name and framework, owner id and type, and instruction id. The name is cut to 128 UTF-16 units and the framework to 64, so card payments show the agent's name. For the same webhook, the mapping gives the same event as `@halvorai/ingest/stripe`; the tests check this against the Node.js output for every shared fixture.

### Fixed

- Text limits are counted in UTF-16 code units, as the API and the Node.js and Go SDKs count them. Before, the SDK counted Python characters, so a name with emoji (2 units each) could pass the SDK's own check and then be rejected by the API. Validation and the Stripe and x402 mappers now use the API's count. When the mappers cut text, they no longer split an emoji in half.

## 0.4.1

### Fixed

- Card-number redaction and the card-number check skip digit runs inside hex, base64 and ids, and `x402.payment_payload` evidence is no longer redacted. Parts of x402 signatures could be replaced with `[redacted:pan]`, which then failed verification and raised a false `evidence_invalid` alert.

## 0.4.0

### Added

- `halvorai-ingest init` (also `python -m halvorai_ingest init`) and `run_init()`: generate a source key, register it with `POST /v1/sources`, write `.env.local` and send a test event, as `npx @halvorai/ingest init` does. Python users no longer need Node.js to connect to HalvorAI.

## 0.2.0 (unreleased)

### Breaking

- `emit` hands events to a background thread and returns at once. Delivery happens every `flush_interval` seconds (default 1), when a batch is full, on `flush()`, on `close()` and at interpreter exit. Call `flush(timeout=…)` before a short-lived process or serverless handler returns.
- `flush(timeout=None, *, replay_spool=True)` returns `{"drained": bool}`.
- x402 events without a network or token address raise inside the mapper and are reported as `invalid_event`, instead of being recorded with a guessed testnet, zero address, `USDC` or 6 decimals.
- A source key that is not an Ed25519 private JWK with a `kid`, or an API key that is not `hk_test_…`/`hk_live_…`, disables the client with one `config` error at construction.
- `validate_event` rejects `null` anywhere in an event, as APE v0.1 does.

### Fixed

- Retries with backoff (`retry_delays`, default 1, 2, 4, 8, 16, 32 s) on network errors, 408, 425, 429 and 5xx. 5xx and network failures no longer count as `rejected`.
- Permanent errors (400, 401, 403, 404, 405, 409, 410, 415, 422) are not retried; the batch goes to `<spool_dir>/dead/` and is reported once with `serverCode`, `details` and `requestId`.
- A batch that is too large (413) is split; a single oversized event is dropped and reported.
- x402: `payment.requested` has `payment_id` `x402:<network>:requested:<event id>`; authorization, settlement and failure share `x402:<network>:<nonce>` and never use the transaction hash; `payment.authorized` links to its challenge with `related.previous_event_id`; a failed settlement has no `tx_hash` and a `failure_reason` of at most 128 characters; the payer wallet is the instrument. Output matches the Node.js SDK for the same headers.
- x402 events keep the full agent and owner from `agent_context`.
- An event-level `instruction` replaces the context one, and only APE instruction fields are kept.
- Card numbers are redacted in `payee.website`, `payee.resource_url`, label keys and JSON evidence (the evidence hash is recomputed), and rejected there by validation.
- JCS: strings with a lone UTF-16 surrogate are written as `\udXXX`, like the Node.js SDK, instead of raising.
- `stats()` returns a copy, and counters are exact under concurrent `emit` calls.

### Added

- Disk spool (`spool_dir`, `spool_max_bytes` default 50 MB, `spool_max_age` default 7 days): undeliverable batches are kept and replayed by the next `flush` or process; the oldest files are evicted first and reported.
- `close(timeout)`, context manager support, and an `atexit` flush (`exit_hook=True`, 2 s).
- `stats()` has `dropped`, `retries`, `spooled` and `replayed`.
- x402: `HalvorX402Transport` and `AsyncHalvorX402Transport` (see every request, including `stream()`), `wrap_httpx_async`, and every HTTP method on the wrappers.
- Tests run the ape-schema conformance cases (40 events, JCS vectors).

### Changed

- `emit` validates every event against APE v0.1 before signing; an invalid event is dropped, counted in `stats().dropped_invalid` and reported through `on_error` with `invalid_event`.
- The default endpoint follows the key: `hk_test_` keys (and `environment="test"` with no key) go to the sandbox, `hk_live_` keys to production.
- `endpoint` is a base URL, as in the Node.js SDK; a full `/v1/events` URL still works. `HALVOR_ENDPOINT` sets it from the environment.
- `HalvorClient()` reads `HALVOR_API_KEY` and `HALVOR_SOURCE_KEY` from the environment.
- Delivery counts each event by the status the API returned: `accepted`, `duplicates` and `rejected`.
- `transport` accepts an `httpx` transport, for tests.
- The SDK version in `source.sdk` comes from the installed package metadata.

## 0.1.0 (developer preview)

- `HalvorClient`: batched, signed (EdDSA) event delivery; `emit` never raises.
- `agent_context`: attributes payments to an agent, owner and instruction; instruction text is hashed locally.
- Offline mode: pass `sink` to receive signed envelopes without an account; `generate_source_key` makes a signing key.
- `sign_event` / `verify_event`: detached JWS over the JCS form, byte-identical to the Node.js SDK.
- x402: `wrap_httpx` observes payment requirements, payloads and settlement responses.
- Events follow [APE v0.1](https://schema.halvorai.com).
