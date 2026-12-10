# Admission startup timeout

Approved in conversation on December 10, 2026.

Usage admission currently uses its five-second write timeout to initialize
persisted counters, aborting application startup when a cold database takes
longer. Give initialization its own positive `startup_timeout` constructor
argument, finite and defaulting to 30 seconds. Preserve the five-second flush timeout,
existing retry behavior, cleanup, and requirement that counters load before
searches are accepted. Add no environment settings or dependencies.

## Approaches

Use a separate startup deadline, as approved. Raising `flush_timeout` would
also lengthen background write attempts; changing only Cloud Run's probe
deadline cannot affect this application timeout. Retries and background
initialization are outside this small change.

Record initialization elapsed time on success and timeout using monotonic
time. Log only timing and the configured deadline, without exception details
or database connection information. Configure the `lumiere` logger at INFO
with one stderr handler in the runtime factory so successful initialization
is visible under Uvicorn's default logging, without enabling dependency logs.
Document the constructor default and
verify slow initialization, readiness before and after loading, persisted
quota enforcement, timeout cleanup, cancellation, and invalid bounds.
