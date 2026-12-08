# Evaluation output modes

Allow movie title extraction experiments to compare prompted and tool output while
returning the same validated `list[str]`. The conversation approved a separate
`Variant.output_mode` field, passed to the agent factory and recorded in metadata.

## Approaches

Changing the factory globally prevents comparisons within an experiment. Putting
output mode in `model_settings` mixes agent output configuration with provider
request settings. Use the discussed separate field instead.

## Behavior

- Accept `output_mode: Literal["prompted", "tool"]`, defaulting to `"prompted"`.
- Preserve existing positional `Variant` arguments and existing factory callers.
- Reject invalid modes at variant construction and in direct factory calls.
- Construct `PromptedOutput(list[str])` or `ToolOutput(list[str])` explicitly.
- Record the selected mode in evaluation report metadata.
- Preserve model settings, zero retries, cost accounting, datasets, and scoring.
- Document paired variants; keep the existing experiment's request count intact.
- Tool mode requires tool calling on the selected model and gateway. Do not fall
  back automatically to prompted output.

Verification uses HTTP mock transport to exercise actual generated requests,
validated outputs, error handling, and report metadata without live model calls.
