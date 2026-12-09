# Phase 9 simulation evidence

On 8 December 2026 the project owner accepted simulation for the manual comparison and adapter measurements. The [Phase 9 plan](../../development_phase.md) retains the software integrity, accuracy, latency and model-benefit criteria. The blinded clerk study and observed distributor setup measurements are deferred field work.

## Clerk comparison

Each of the 24 benchmark threads has two events. Across three counterbalanced rotations each thread appears once under each method. The [144-row matrix](simulated-observations.csv) contains 48 scripted checklist responses, 48 fixed-router observations and 48 hosted observations. The [scripted responses](manual-simulated.jsonl) use only the visible evidence prefix. They leave cases open for reconciliation and carry no manual accuracy grade. Script timing measures automated prompt handling.

The software rows come from first attempts in the [000fcc1 archive](../evidence-000fcc1/README.md). The archive supplies the decisions, sources, timings and costs for that revision. The simulation reuses those observations without provider calls. See the [current paired evaluation](../evidence-06003c0/README.md) for measurements on the corrected application.

## Adapter measurements

All 17 registered adapters received a row with a missing source ID header, a row with an empty required source ID, and a corrected export. Five repetitions yielded 170 expected rejections and 85 acceptances. Each row was taken from a development export or generated from the registered contract. The [trial log](adapter-validation.csv) identifies the source and validation outcome.

Across adapters, median corrected-export serialization and validation time ranged from 0.027 to 0.071 ms. The sum across the three validation steps ranged from 0.085 to 0.164 ms at the per-adapter median. The [timing summary](adapter-timing-summary.csv) covers in-process work. Distributor mapping effort, actual field gaps, clerk intervention rates and human time savings await field observation.

## Reproduction

From the repository root with project Python dependencies installed, run:

```sh
python -B phase0/verify.py
python -m phase9.simulate .demo/phase9-simulation-replay
```

Use a new output directory for each run. The runner validates fixture digests, writes the observation matrix and adapter trial files, and records its UTC start time and input hashes in `run.json`. Compare event identity, decisions, sources and validation outcomes with these archived files. Local execution timings vary by run.
