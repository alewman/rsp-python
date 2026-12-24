<!-- SPDX-License-Identifier: MIT -->
# rsp-python

> **Lineage:** **rsp-python** → rsp-rust → rsp-rust-fast ·
> fixes start in rsp-python and flow down by merges ·
> [family charter](https://github.com/alewman/emulator-lineage/blob/main/docs/charter.md)

The RSP (Reality Signal Processor) is the programmable half of the Nintendo 64's graphics
and sound chip: a cut-down 32-bit MIPS processor joined to a vector unit that works on eight
16-bit numbers at once, running small programs ("microcode") that each game uploads to
transform its 3D geometry and mix its audio. This repository is that processor written in
plain Python as a reference. Each instruction is one function that works lane by lane and
states its rule and where the rule came from. It is the specification the family's N64 work
is built from, so it is written to be read and checked, not to be fast.

**Choose this repository** to learn what each RSP instruction does, including the ones the
manuals left out, or to step a piece of microcode in Python. To run N64 software you need
the whole console, [n64-python](https://github.com/alewman/n64-python), which owns the RSP's
memory, its registers and its DMA. The Rust versions (rsp-rust, rsp-rust-fast) are not
public yet.

## What works, and what does not

**Works.** All 140 instruction forms: the scalar unit, the moves between the two units,
every vector load and store, the multiplies with their 48-bit accumulator, the adds,
compares, clips and logic with their flag rules, the reciprocal and square-root unit with
its tables, and the undocumented forms. An assembler and a disassembler come with it. The
core also counts the cycle each instruction issues at (latencies, the bubble after a taken
branch, the stall of a store after a load, two instructions issuing together).

**Not here.** The rest of the timing: the "pairing bug" and conflicts between the two units'
memory ports, and what a DMA does to the pipeline. The RSP's memory, its status and DMA
registers and the link to the RDP belong to the board. Replacing microcode with native code
("HLE") is never done here: this core runs the microcode the program uploads. Version
0.1.0.dev0, not on PyPI, no continuous integration yet, and the API may change.

**Not known.** Nobody in this project has timed or measured a console. The results of
instructions rest on a test program whose author runs it on consoles (nemu64-test), restated
here as unit tests at that program's data; at other data the vector rules are corroborated
only by another model (rsp-ruination), which is agreement between two programs. The timing
rules follow a community document where it speaks and are marked HYPOTHESIS where it does
not; two of them agree with another emulator's source, which is its model and not a
measurement. Seven of krom's 55 test programs do not show their expected screens: in six
the two test suites disagree and the core follows nemu64-test; one screen is laid out apart.

## A short example

Python 3.11 or newer (CPython or PyPy), no dependencies.

```console
git clone https://github.com/alewman/rsp-python
cd rsp-python
python3 -m venv .venv && .venv/bin/pip install -e '.[dev]'
```

```python
from rsp_python import RSP, assemble

dmem, imem = bytearray(0x1000), bytearray(0x1000)  # the RSP's two 4 KiB memories
halted = []
rsp = RSP(dmem, imem, lambda n: 0, lambda n, value: None, lambda: halted.append(True))

program = [
    "lqv $v01, 0x0($zero)",  # load eight 16-bit lanes from data memory
    "lqv $v02, 0x10($zero)",
    "vadd $v03, $v01, $v02",  # add lane by lane, clamping to the signed 16-bit range
    "sqv $v03, 0x20($zero)",
    "break",
]
for i, line in enumerate(program):
    imem[4 * i : 4 * i + 4] = assemble(line).to_bytes(4, "big")
for lane in range(8):
    dmem[2 * lane : 2 * lane + 2] = (1000 * lane).to_bytes(2, "big")
    dmem[0x10 + 2 * lane : 0x12 + 2 * lane] = (30000).to_bytes(2, "big")

while not halted:
    rsp.step()  # one instruction
result = [int.from_bytes(dmem[0x20 + 2 * lane : 0x22 + 2 * lane], "big") for lane in range(8)]
assert result == [30000, 31000, 32000, 32767, 32767, 32767, 32767, 32767]
print(rsp.instructions, "instructions,", rsp.cycle, "cycles")  # 5 instructions, 11 cycles
```

The host owns the two memories and passes them in, with two functions for the registers the
RSP shares with the rest of the chip and one called when the program executes BREAK.

## How it is tested, and what each test proves

The work was done in numbered stages ("rungs" 0 to 6). Each row names where its expected
answers came from; a row "through the board" ran in n64-python, the whole console.

| Test | Its answers came from | Passing shows | It cannot show |
| --- | --- | --- | --- |
| 677 unit tests, most of them nemu64-test's RSP programs and expected values restated | a test program its author runs on consoles; the n64brew wiki for encodings and timing examples | every instruction form gives the expected registers, flags and accumulator at the test's data; the decode table matches the wiki and two assemblers | behaviour at other data; timing beyond the wiki's examples |
| krom's 55 RSP test programs through the board | the author's expected screens | 48 show the expected verdicts; 7 are classified | whether the screens are console captures |
| rsp-ruination's vector model, run as a closed program | another model (its own author's; no licence, so never read) | 1,310,720 of 1,310,720 stream records equal; of 81,920 random-state records 6,143 differ, all in classes with a written cause | that either matches the chip |
| nemu64-test through the board | its author's console runs | the RSP groups pass in a real boot, with its 4 RSP timing tests | cycle counts of microcode |
| One game's boot check through the board | the game itself; ares for comparison | the boot code's RSP loop takes 7 cycles a pass, which Ocarina of Time's check needs; one instruction a cycle failed it | that 7 is right for the reason modelled |
| 53 faults put in on purpose | - | all 53 are caught, so the checks can fail | - |

The unit tests were rerun for this page (2026-12-23, `b169d2c`): 677 passed on CPython 3.14
with the references fetched (668 passed and 9 skipped without them). On PyPy 7.3.23, 677
passed the same day at `f157d60`, after which only documents changed. The faults were run
that day too; the other counts were recorded between 2026-12-07 and 2026-12-23.
[docs/status.md](docs/status.md) has every row.

```console
python3 -I scripts/fetch_references.py     # wiki pages, nemu64-test, krom, libdragon: reference/
.venv/bin/python -m pytest                 # about a minute
python3 scripts/gen_decode.py --check      # the decode table matches its transcription
python3 scripts/gen_reciprocal.py --check  # the reciprocal tables match their definitions
python3 scripts/seeded_faults.py           # the 53 faults: about an hour
```

## Where it sits in the family

This is one of a family of emulators that keeps three versions of each part. The Python one
(this) is the specification, where hardware behaviour is defined and corrected; the Rust one
(rsp-rust) transcribes it line by line and must match it at every instruction and the cycle
it issues at; the fast one (rsp-rust-fast) makes that faster without changing a cycle. A bug
found in a Rust version, or in the console built on this core, is reported here, fixed here,
and carried down by merges. On 2026-12-23 n64-python depends on this core at commit
`f157d60`; both Rust versions follow `3feb211` and have the change of `f157d60` (when an
instruction rewritten in memory is timed as itself) still to take.

## More to read

- [docs/start-here.md](docs/start-here.md): the RSP in brief, both units and the pipeline.
- [docs/status.md](docs/status.md), [docs/validation.md](docs/validation.md),
  [docs/decisions.md](docs/decisions.md): the counts, what each check can decide, and each
  choice with its evidence tag.
- [docs/handler-subset.md](docs/handler-subset.md): the restricted form every instruction
  function keeps to, checked on the syntax tree.
- [docs/provenance.md](docs/provenance.md): where each piece came from, and ares's notice.
- [docs/handoff-brief.md](docs/handoff-brief.md): the brief this was built from (history).

## Licence and credits

MIT; see [LICENSE](LICENSE). Every source file carries an SPDX header. Nothing fetched is
committed (`reference/` is ignored). krom's RSPTest ROMs carry Nintendo's 6102 IPL3 in their
headers: run only, never committed, copied or read.

The behaviour comes from the n64brew wiki (CC BY-SA 4.0, facts only, pinned revisions) and
from the expected values of nemu64-test (MIT, Copyright (c) 2021 lemmy-64), restated as
rules and tests, nothing copied. The reciprocal tables are generated from their mathematical
definitions as nemu64-test states them, which it credits to ares (ISC; its notice is kept in
[docs/provenance.md](docs/provenance.md)); two timing facts were checked against ares's
source, read for facts under that licence. The assembler's syntax follows libdragon's
`rsp.inc` (Unlicense). The other checks are krom's N64 tests (Unlicense, Peter Lemon) and
Dillon's rsp-ruination (no licence stated: a closed box, run only from a separate GPL tools
repository, its source never read and nothing of it kept here). The handler lint follows
sh2-python's (same family, MIT). [docs/provenance.md](docs/provenance.md) has the full record.
