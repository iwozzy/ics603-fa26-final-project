# Persistence operation tracing

The requested fix covers both movie and people persistence: one background batch
gets one operation span, including retries, with its database queries as children.
The final `event_kind` is `succeeded`, `failed`, or `cancelled`; `attempt` records
the final attempt and `duration_ms` measures the entire operation, including retry
delays. Capacity attributes are snapshots at operation start.

## Approaches

Keeping lifecycle notifications as separate spans cannot provide the requested
hierarchy. A span per attempt separates retries from their batch. Use one span per
batch, as proposed in the conversation and authorized by “Let's fix both”.
Queue notifications (`accepted`, `dropped`) and retries become sanitized logs.
Started and terminal notifications remain available to application reporters but
the telemetry reporter omits them because the operation span carries that state.

Inject a framework-free observation context into the shared writer, implemented
with `safe_span` in observability and wired for both writers in bootstrap. Open
and close the context in the background task, never across task boundaries.
Telemetry outages must not prevent persistence or expose exception content.
Keep queue, retry, transaction, shutdown, and request behavior unchanged.

Verify actual exported parent IDs, retry grouping, cancellation, failure,
concurrency, disabled telemetry, and exporter outages with local tests.
