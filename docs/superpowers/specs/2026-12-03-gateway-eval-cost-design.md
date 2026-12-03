# Gateway evaluation costs

Use the LiteLLM gateway's `x-litellm-response-cost` header as the authoritative
USD cost for the existing nonstreaming extraction evaluations. The user approved
the response-hook/model-adapter approach and specified zero when the header is
absent because some free models omit it.

## Approaches

Set `ModelResponse.usage.cost` before returning the model response (chosen).
Pydantic AI then emits `operation.cost` and records usage using that value.
Writing a span attribute directly risks the instrumentation overwriting it;
maintaining model prices would not reflect the gateway's actual charges.

## Behavior and scope

- Capture only the cost header through the eval client's HTTP response hook.
- Isolate and reset captured headers per request using a ContextVar, including
  concurrent requests, exceptions, and cancellation.
- Parse present headers as finite, nonnegative Decimal USD values, including zero
  and scientific notation. Raise ValueError for invalid values, without echoing
  the header. Reject values that overflow or underflow telemetry floats and
  underscore-containing strings. Missing headers mean Decimal zero. Never use
  catalog estimates.
- Carry successful run usage through a case attribute and apply it in the native
  CaseLifecycle context hook. This version drops zero when extracting metrics
  from spans, and sampling can also omit nonzero metrics; reports must use the
  known usage cost independently of trace sampling, without double counting.
- Keep the existing model settings, output parsing, scoring and retry policy.
- Cover paid, free, missing, invalid and concurrent responses with offline HTTP
  fixtures; verify emitted spans and the runner's report/console behavior.
- No new dependencies, live calls, application instrumentation changes, or
  credential access. Streaming is outside the current eval runner's scope.

The builder decides names and file layout. Existing failures caused by the old
dataset name and old experiment declarations are outside this change.
Native Evals task-failure rows have no metrics field. Charged completions that
fail output validation retain their cost on the model span, but their charges
are excluded from native case metrics. General injected SDK clients must install
the header hook; the production runner always uses the configured client factory.
