# `liveweb-teacher` Architecture

`liveweb-teacher` generates programmatic teacher trajectories for LiveWeb tasks.

Design goals:
- low coupling
- stable canonical plans
- strict-eval-oriented validation
- portability to future environments via `EnvironmentAdapter`

Layering:
- `teacher.core`: models, protocols, config, exceptions
- `teacher.bridge`: read-only access to `liveweb-arena` task and validation metadata
- `teacher.solvers`: template-level canonical solvers
- `teacher.planner`: multi-subtask plan composition
- `teacher.runtime`: environment adapters
- `teacher.exporter` / `teacher.validator` / `teacher.telemetry`: outputs and checks

V1 intentionally prefers deterministic, short, maintainable teacher plans over global optimal search.
