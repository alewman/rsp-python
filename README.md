# rsp-python

> **Lineage:** **rsp-python** → rsp-rust → rsp-rust-fast (none built yet) ·
> fixes start in rsp-python and flow down by merges ·
> [family charter](https://github.com/alewman/emulator-lineage/blob/main/docs/charter.md)

A readable, pure-Python core for the Nintendo 64's **RSP** (Reality Signal Processor), to be
built: a cut-down 32-bit MIPS scalar unit and an 8-lane 16-bit vector unit running
microcode from 4 KB of IMEM over 4 KB of DMEM. Proposed by the N64 Phase 0 under the CPU rule;
its board is [n64-python](../n64-python).

**Status (2026-11-25): Phase 0 documents only** (no code, no fetch scripts: the pins are in
n64-python's `scripts/pinned_repos.json`). Local git only, no remote.

Read [docs/start-here.md](docs/start-here.md), [docs/validation.md](docs/validation.md),
[docs/handoff-brief.md](docs/handoff-brief.md).

Licence: MIT (LICENSE).
