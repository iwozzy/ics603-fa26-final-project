# Note-search agent tracing

Runtime telemetry configures Logfire boundary spans but never enables Pydantic AI
instrumentation. Enable native agent-run and model-request spans when application
telemetry is enabled and an exporter is configured. They inherit the active
`movies.search_note` span. Disable native agent tracing when application telemetry
is disabled or initialization fails.
An agent-instrumentation initialization failure keeps existing boundary tracing
active when its exporter succeeded. Rely on the single standard OTLP processor
that Logfire configures from `OTEL_*`, avoiding duplicate agent/usage exports.

## Approaches

Use Logfire's supported Pydantic AI integration, configured without content,
binary content, or serialized model-request parameters. A custom wrapper would
omit native agent and token-usage semantics. Per-agent injection adds plumbing for
the application's single runtime agent without changing the requested behavior.
Evals keep their separate instrumentation configuration.

Record model identity, timings, usage, and structural failure information. Omit
notes, extracted titles, raw errors and provider bodies, preserving the existing
runtime privacy policy. Installed Pydantic AI redacts exception messages and
stack traces when content capture is disabled. Verify success, invalid output,
provider errors, disabled telemetry, missing export, and initialization failures.
