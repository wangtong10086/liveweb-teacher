# liveweb-teacher

`liveweb-teacher` is an independent project for generating programmatic LiveWeb teacher trajectories.

V1 focuses on:
- canonical shortest viable plans for single-template tasks
- lightweight composition for multi-template tasks
- strict-eval-compatible validation through a read-only bridge to `liveweb-arena`
- export formats for trajectories, SFT cold-start data, and correction datasets

The project keeps its core planning and trajectory types decoupled from `liveweb-arena`. Arena-specific logic lives in:
- `teacher.bridge`
- `teacher.runtime`

See [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) for the detailed architecture.
See [docs/STATUS.md](docs/STATUS.md) for the current implementation and evaluation status.
