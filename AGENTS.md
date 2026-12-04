# Halo CE decompilation — agent notes

Matching decompilation of Halo: Combat Evolved build 2342 (`orig/2342/cachebeta.exe`),
compiled with the VC7 compiler from the August 2001 Xbox SDK (XDK 3823.1).
"Matching" means our C compiles to byte-identical objects. This is a fork of
punpckhdq/halo, worked on from Linux. opencode reads this file automatically;
`CLAUDE.md` is a symlink to it for Claude Code.

## Where things stand (December 2026)

- **Halo's own code** ("halobetacache") is 99.3% matched. Six functions are left,
  all between 99.8% and 99.99%, and earlier attempts failed on each:
  `_rasterizer_frame_statistics_draw`, `_action_charge_perform`, `_bitmap_copy`,
  `_player_profile_3wide_list_update`, `_bitmap_2d_alpha_bleed`,
  `_decals_delete_permanent_from_cluster`. Hard; read their logs first.
- **Halo's data** reports about 67%, but almost all of the gap is
  `source/linker_common`, a pseudo-unit for the linker's pool of uninitialized
  globals that scores 0% by design
  (`docs/linker_common_comparison_base_20260922.md`). Ignore it.
- **SDK libraries** hold about 97% of the code still to match. Start with libcmt
  (Microsoft's C runtime): small functions with known behaviour, and over 100
  matched files to copy from. About half of its missing units hit the
  `__finally` trap below; skip those. Then xapilib, dsound, xnet, d3d8 (62% of
  its code matches, no file finished) and d3dx8. binkxbox (RAD's Bink) is the
  largest and has no XDK library to check against.
- Upstream merges function work: every `libs/` file so far came that way.
- A finished example: `git show libcmt-atof:libs/libcmt/atof.c`.

## Build (run everything from the repo root)

```bash
python3 configure.py   # writes build.ninja and objdiff.json
ninja                  # compile, split the exe, print the progress report
```

- Outputs: `build/2342/base/<unit>.obj` (ours), `build/2342/split/<unit>.obj`
  (original, cut from the exe), `build/2342/report.json` (per-function match %).
- Rebuild one object: `ninja build/2342/base/source/ai/action_charge.obj`.
- `CL.Exe` and `ml.exe` are Windows programs; ninja runs them through
  `build/tools/wibo`. Don't run them directly.
- Python tools need the venv (capstone, unicorn, pytest): use `.venv/bin/python`.
  Recreate it with
  `uv venv .venv && uv pip install --python .venv/bin/python -r tools/requirements.txt`.
- Compiler flags come from each project's `options.cflags` in `config/config.json`
  (libcmt `/O1 /Gy`, d3d8 and binkxbox `/O2 /Gy`). xapilib, dsound, xnet, d3dx8
  and xkbd have none set yet; the first unit in each has to settle them.

One-time machine setup (already done here): `xbox/{bin,include,lib}` comes from the
August 2001 XDK installer (`XDKSetupEng.exe`, an LZX cabinet; copy `XDK/xbox`, keep
its capitalisation); `ml.exe` (32-bit MASM from VS Build Tools) is on `PATH` as
`~/.local/bin/ml.exe`, which `configure.py` finds automatically.

## Finding work

```bash
# game functions below 100% (swap halobetacache for d3d8, libcmt, binkxbox, ...)
jq -r '.units[] | select(.metadata.progress_categories[0]=="halobetacache") | .name as $u | (.functions // [])[] | select(.fuzzy_match_percent < 100) | "\(.fuzzy_match_percent)%\t\(.size)\t\($u)\t\(.name)"' build/2342/report.json | sort -t$'\t' -k2,2 -rn
# strict (byte-exact) scoreboard, and one unit's non-exact functions
.venv/bin/python tools/campaign/board.py
.venv/bin/python tools/campaign/board.py source/ai/actor_perception
# units with no source yet
jq -r '.projects[].objects[] | select(.status=="MISSING") | .name' config/config.json
# MISSING units that can't reach Matching yet (see "Known trap" below)
.venv/bin/python tools/campaign/seh_finally_scan.py
```

Before starting on a function, read earlier attempts:
`grep -l <function> docs/object_matching_logs/*`, and check `config/parked.json`.

## Matching loop for one function

1. Snapshot strict verdicts first:
   `.venv/bin/python -m tools.campaign.stable_verdicts snapshot scratch/before.json`
2. Compare without touching the tree (compiles the unit with its real flags):
   `.venv/bin/python tools/campaign/gate.py <unit> --fn <symbol> --disas <symbol>`
   (`--edits e.json` applies find/replace edits in memory; see `tools/campaign/README.md`).
3. Instruction-aligned diff: `.venv/bin/python tools/campaign/alndiff.py <unit> <symbol>`
   (needs our object built first). Interactive diff:
   `build/tools/objdiff-cli diff -p . -u <unit> <symbol>`.
4. Edit the real source, `ninja`, then check for regressions:
   `.venv/bin/python -m tools.campaign.stable_verdicts snapshot scratch/after.json`
   `.venv/bin/python -m tools.campaign.stable_verdicts diff scratch/before.json scratch/after.json`
   Any regression must be fixed before you finish.

`<unit>` is the path without extension, e.g. `source/ai/action_charge`; symbols are
decorated, e.g. `_action_charge_perform`.

## Writing a new unit (status MISSING)

1. Read the target before writing anything. List its functions and sizes with
   `.venv/bin/python tools/campaign/tinfo.py <unit>`, then disassemble it with
   relocations shown as symbol names: `objdump -dr build/2342/split/<unit>.obj`
   (binutils reads these COFF objects), or for one function
   `build/tools/objdiff-cli diff -p . -u <unit> <symbol> -o - --format json | jq -r '.left.symbols[] | select(.name=="<symbol>") | .instructions[].instruction.formatted'`.
   Then run `.venv/bin/python tools/campaign/seh_finally_scan.py <unit>`. If it
   reports a call, the unit can't be marked Matching yet (see "Known trap" below):
   pick another unit unless you were told to do this one anyway.
2. Pull Microsoft's original object as a second reference (see "XDK objects").
3. If it is hand-written assembly rather than compiler output (several CRT string
   and 64-bit math routines are), don't force it into C. Write `<unit>.asm` in the
   style of `libs/libcmt/strncmp.asm` and rename the unit's entry in
   `config/config.json` from `.c` to `.asm`.
4. Create the source file, change the unit's status from `MISSING` to
   `NonMatching`, and rerun `python3 configure.py`. MISSING units get no compile
   rule, so `gate.py` and `ninja` can't build the file until you do.
5. Reuse before you write: grep the library's matched units for the externs,
   structs and loops the function uses (in libcmt, `strtol.c`, `cfin.c`,
   `_sftbuf.c`, `_file.c` and `sprintf.c` declare much of the CRT's internals) and
   copy their declarations and file layout, including the `symbols in this file:`
   header comment.
6. Before setting the status to `Matching`, check the whole object, not just its
   functions:
   - base and split objects have the same `.text` and the same external symbols
     (base may also carry `.drectve`, `.debug$S` and a `__fltused` reference);
   - the full `ninja` passes and `stable_verdicts diff` shows no regressions;
   - the admission audit doesn't mention the unit. Its defaults are the old
     unversioned paths, so pass them:
     `.venv/bin/python tools/audit_object_admission.py --report build/2342/report.json --semantic-report build/2342/semantic_report.json --symbols config/2342/symbols.json --output scratch/admission.json`
     then `grep -c '<unit>' scratch/admission.json` must print 0.

Touch only the unit's source file and its line in `config/config.json`; see
"Branches and pushing" below.

### XDK objects

The SDK units were linked from the archives in `xbox/lib` (`libcmt.lib`,
`xapilib.lib`, `dsound.lib`, `xnet.lib`, `d3d8.lib`, `d3dx8.lib`, `xkbd.lib`), so
each archive holds Microsoft's own copy of the object you are rebuilding, with
its real symbol names (including static functions) and relocations.

```bash
.venv/bin/python tools/campaign/xdk_object.py libcmt --list fprint   # find members
.venv/bin/python tools/campaign/xdk_object.py libcmt fprintf         # -> scratch/xdk/libcmt/fprintf.obj
objdump -dr scratch/xdk/libcmt/fprintf.obj
.venv/bin/python tools/campaign/tinfo.py --object scratch/xdk/libcmt/fprintf.obj
```

The XDK here is a slightly different version from the one Halo linked: in
libcmt, 458 functions have the same bytes as the split target and 59 differ
(xapilib 552 and 14). Compare with the split target before trusting it. Use it
as evidence only: never copy its bytes, link it, or treat it as the target.

### Known trap: calls into a `__finally` block

Units whose functions use `__try`/`__finally` can't be marked Matching yet. That
is most CRT stdio code: `_lock_file`, a `__try` body, then `_unlock_file` in the
`__finally`. The split target has one extra relocation, on the call from the
`__try` body into the function's own `__finally` block. It comes from
`config/2342/relocs.json`, which csplit copies into the split objects. The
compiler never emits a relocation for a call inside the same function, and
Microsoft's own objects agree: `fprintf.obj` and `stream.obj` from
`xbox/lib/libcmt.lib` are identical to our build, code and relocations.

- Symptom: every instruction matches, but `gate.py` reports
  `residual ... [relocs N!=N+1, sha]`. In
  `.venv/bin/python tools/campaign/tinfo.py <unit> --fn <symbol>` the extra target
  relocation shows as `type=0x0014 target=internal:<non-zero offset>`.
  (`internal:0` is a recursive call, which is real and matches.)
- Affected: 53 units (51 libcmt, 2 xapilib), including `printf`, `fopen`,
  `fclose`, `fread`, `fwrite`, `free`, `open` and `read`.
  `tools/campaign/seh_finally_scan.py` lists the MISSING ones; `--all` adds units
  that already have source (`fprintf`, `stream`).
- What to do: when this relocation is the only difference left, stop. Keep the C,
  leave the status `NonMatching`, write a log in `docs/object_matching_logs/` and
  add an entry to `config/parked.json` (copy the `stream` entry's shape). Don't
  edit `relocs.json`, csplit or the comparator, and don't contort the C. Fixing
  `relocs.json` is a question for upstream.

## VC7 habits seen so far

- Field offsets come from the disassembly: in `atof` the result's `double` must
  sit at offset `0x10`, which fixed the struct layout.
- `#pragma intrinsic(strlen)` (and friends) turns the call into the inline byte
  loop the CRT uses; matched files show which intrinsics each unit enables.
- CRT character tests are the `__mb_cur_max > 1 ? _isctype(c, mask) :
  _pctype[c] & mask` ternary (see `strtol.c`).
- When only stack offsets differ, reorder local declarations: in `fprintf`,
  declaring the stream copy first moved it to the slot the target uses.
- `docs/matching_methodology.md` records the recurring compiler patterns and what
  moved them.

## Working efficiently

Every tool result stays in the conversation and is re-read on every step, so
large outputs slow down everything after them.

- Keep outputs small: pipe through `head`, `grep -n` or `jq`, and read files with
  an offset and limit. Never dump `build.ninja`, `config/config.json`,
  `build/2342/report.json`, `config/2342/*.json` or the large tools whole.
- `docs/object_matching_logs/` has over 2,000 files: grep by name and read only
  the hits.
- Don't investigate the toolchain (csplit, `relocs.json`, the comparator, objdiff,
  wibo). If the instructions already match and only relocations or symbol names
  differ, check the known trap above and park.
- Time-box: if five edit-and-compile cycles bring no improvement, write up what
  you tried and park the unit.
- Try ideas with `gate.py --edits` before touching the real source.

## Worktrees and parallel agents

Give each agent one unit and its own worktree, branched from `linux-setup`: the
Linux tool fixes live there, not on `main`. `xbox/`, the original exe and `.venv`
are gitignored, so link them in from the main checkout. The first build in a
worktree fetches wibo and objdiff-cli and builds csplit; it takes seconds.

```bash
MAIN=~/Github/halo-ce-decompilation
git -C $MAIN worktree add ~/Github/halo-wt-<name> -b <branch> linux-setup
cd ~/Github/halo-wt-<name>
ln -s $MAIN/xbox xbox
ln -s $MAIN/orig/2342/cachebeta.exe orig/2342/cachebeta.exe
ln -s $MAIN/.venv .venv
python3 configure.py && ninja
```

Start each agent in its worktree folder, not the main checkout: the main checkout
has `linux-setup` checked out, so work done there lands uncommitted on that
branch. `git status` in a fresh worktree should show nothing; the three links are
gitignored. Never let two agents edit the same source or header file.

## Branches and pushing

- `main` mirrors upstream (punpckhdq/halo). Never commit to it.
- `linux-setup` holds the Linux tool fixes and this file. Work from it, or from a
  branch or worktree cut from it.
- A branch pushed to the fork carries only function work on top of `main`, never
  the `linux-setup` commits (tooling, this file). Upstream takes function work
  only. Commit just the unit's source file and its `config/config.json` line,
  then, as the very last step:
  ```bash
  git rebase --onto main linux-setup <branch>
  git diff --stat main <branch>   # must list only the unit's files
  ```
  After the rebase the branch has no AGENTS.md and no Linux tool fixes, so do any
  further work back on `linux-setup`.
- Commit or push only when the user asks. Re-pushing a rebased branch needs
  `git push --force-with-lease origin <branch>`.

## Rules

Read `docs/campaign_house_rules.md` and `docs/matching_methodology.md` before editing
source. In short:
- Write C the original programmers could plausibly have written, in project style
  (each parameter on its own line, explicit `return;`, project types like `real`,
  typed tag/object macros, `cseries.h` helpers).
- No fake matching: no inline asm or contortions that only force bytes, no
  nonsensical logic, no `code_<address>`/`bss_<address>` names.
- If exactness won't come, keep credible fuzzy code, document it, and park it.
- Only set a unit's status in `config/config.json` to Matching when the whole unit is
  exact and the full build passes.
- Don't commit or push unless asked. Finish with a summary: what you changed, the
  match % before and after, and the dead ends you tried. Write notable findings
  to `docs/object_matching_logs/`.

## Tools on Linux

- `tools/build_env.py` is the host-neutral helper: object paths from `objdiff.json`,
  compiler argv including the wibo wrapper, and `path_arg()` for absolute paths
  (the compiler reads `/tmp/x.c` as an option; it needs `Z:/tmp/x.c`). Use it in
  any new tool instead of hard-coding `build/split`, `build\base` or `CL.Exe`.
- `tools/c2dbg32/`, `tools/c2_live_debug.py`, `tools/c2_eip_sampler.py` and
  `tools/triage_residuals.py` are Windows-only research tools; ignore them.
- Tests: `.venv/bin/python -m pytest tools -q`. These fail on any platform because
  the tests are stale against current source or build output; don't chase them
  unless that is the task: `test_cseries_assertions.py`,
  `test_network_join_token_runtime.py`, `test_rasterizer_frame_statistics_owner.py`,
  `test_rasterizer_shared_state.py`, `test_network_server_dispose_payloads.py`,
  `test_stable_verdicts.py`, `test_data_category_reassignments.py`, and
  `test_masm_build_rule.py::test_masm_rule_and_configure_replay_quote_spaces`.
  Two `test_semantic_progress.py` tests skip because the scorer is pinned to the
  Windows `objdiff-cli.exe` hash.
