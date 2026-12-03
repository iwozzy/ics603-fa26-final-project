# Pydantic AI evaluation runner: architecture overview guide

## Overview

A shared Python runner compares agent variants (model, instructions, settings) against the same YAML datasets. Experiment files only declare what to compare, so evaluation code isn't repeated.



## Architecture

![evaluation runner architecture](assets/evaluation-runner-fig-1.png)

Cases and scoring stay fixed in the datasets, so differences between reports come from the variant, allowing for model randomness.

## File structure

```
evals/
  agent.yaml          # default model and instructions
  harness.py          # shared: Variant, grid, load_dataset, run
  evaluators.py       # custom evaluators
  datasets/
    support.yaml      # cases and how to score them
  experiments/
    instructions.py   # compare instructions
    model_matrix.py   # every model with every instruction
```

## How a run works

1. An experiment file declares variants and dataset names, then calls `run`.
2. The harness loads the default agent from `agent.yaml`.
3. For each dataset, it loads the cases and evaluators.
4. For each variant, it overrides the model and instructions, and passes any model settings to the run.
5. It evaluates every case, repeated as configured, and scores the outputs.
6. It prints each report, compared with the first variant on that dataset.

## Example experiment file

```python
import asyncio

from evals.harness import Variant, run

VARIANTS = [
    Variant("baseline"),  # agent.yaml as it is
    Variant("concise", instructions="Answer support questions in at most two sentences."),
    Variant("other-model", model="openai-chat:your-other-model-name"),
    Variant("deterministic", model_settings={"temperature": 0}),
]

if __name__ == "__main__":
    asyncio.run(run(VARIANTS, datasets=["support"], repeat=3))
```

## Extending the runner

| To change | Edit |
| --- | --- |
| Models, instructions or settings to compare | A `Variant` in `evals/experiments/*.py` |
| Every model with every instruction | `grid(models=..., instructions=...)` |
| Test cases and scoring | `evals/datasets/<name>.yaml`, then list the name in `datasets=[...]` |
| Custom scoring logic | `evals/evaluators.py`, including `CUSTOM_EVALUATORS` |
| Non-text inputs or outputs, or agent dependencies | `evals/harness.py` |

Rules to keep:

- A variant that leaves model or instructions unset uses the values in `agent.yaml`.
- The first variant is the baseline for each dataset.
- Judge models are set in the dataset files, so they don't change with the variant.

## Limitations and next steps

- The runner handles text inputs and outputs only, with no agent dependencies.
- Reports are printed; the harness doesn't save them to files.
- Runs grow as variants × datasets × cases × repeats, plus judge calls.

* [ ] Run one variant with `repeat=1` to confirm the code and gateway work.
