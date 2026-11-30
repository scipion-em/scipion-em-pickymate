# scipion-em-pickymate — specification

Status: design agreed with the owner on 2026-11-27. **M1 done** (2026-11-27, all three acceptance checks pass). **M2 done** (2026-11-28, tutorial tests pass). **M3 done** (2026-11-28, tests pass; the GUI save dialog is checked by hand). **M4 built** (2026-11-29, all 6 tests pass incl. the GPU check, checked from the GUI by the owner; TomoTwin-UMAP branch untested on this Pascal GPU).

## Goal

Run PickyMate's curation loop inside Scipion:
template-matching picks (`SetOfCoordinates3D`) → embed every pick → curate interactively in PickyMate → every curated set back as a `SetOfCoordinates3D`.

The MVP supports TomoTwin embeddings only. Other methods (CryoSiam, …) plug in later as new embed protocols producing the same object type.

## Facts the design rests on

**PickyMate input.** A session manifest, `session.csv`, with one row per tomogram. Its columns are `tomogram, working_dir, embedded_particle_list, tomotwin_embeddings, tomotwin_umap, cryosiam_embeddings, cryosiam_umap, companion_tomogram`.
- Relative paths resolve against the manifest's folder.
- The import columns are used only on a tomogram's first open; after that its `working_dir` is resumed.

**Coordinates.**
- PickyMate uses 0-based voxel indices from the volume corner: `data[z, y, x]` (`pickymate/volume.py:71`). In Scipion this is `BOTTOM_LEFT_CORNER` (confirmed in M2: stored value = index − dim/2 in Scipion's centred frame, and the `.temb` `tomogram_input_shape` reversed equals the tomogram's `getDim()`).
- `embedding_row` is assigned 0..N-1 in the particle list's order (`pickymate/main_window.py:1546`).
- The import set is named after the particle-list file's base name (`main_window.py:1622`).

**`.temb` files.**
- A `.temb` is a pickled DataFrame `Z, Y, X, "0".."D-1"` stored as **float16**. It keeps the original, unclamped pick coordinates.
- float16 holds integer voxel positions exactly only up to 2048. Above that, the cross-check against the particle list can fail.
- PickyMate's own cross-check uses `atol=1.0` (`main_window.py:1522`).

**PickyMate output.** One file per set in `<working_dir>/`, named `<set>.txt` (e.g. `Recycle Bin.txt`) but comma-separated with the header `x,y,z,uid,embedding_row,score`. Every `.txt` there is a set; `UMAP Selection.csv`, `config.settings` and `embeddings.settings` are not. Hand picks have an empty `embedding_row`.
- On import PickyMate rounds positions and clamps them to [1, n−1] (`main_window.py:1393`). A particle can be dragged to a new position and keeps its `uid` and `embedding_row`.

**Embedding tool.** `PickyMate/tools/tomotwin_embed_picks.py` embeds the picks row for row, in a TomoTwin Python (written against 0.9.1).
- `tools/` and `tutorial/` exist only in the GitHub repo; neither is in the PyPI package `pickymate`.
- No scipion-em-tomotwin protocol embeds picked coordinates.

**Scipion.** It has no embedding object; this plugin defines one.

**This machine.**
- Scipion v3.8.3 launcher (scipion-pyworkflow 3.11.7, scipion-em 3.11.1).
- `scipion-em-tomo` 3.12.5 is installed (devel, from `plugins/`, 2026-11-28); `scipion-em-tomotwin` is cloned but not installed.
- Scipion's Python (3.8) has **no pandas**, so it cannot unpickle a `.temb`; PickyMate's env (pandas 3.x) reads them instead.
- It has a display and 2× RTX 4090 GPUs.

## Data model — `pickymate/objects.py`

This model is PickyMate-agnostic, so it can later move to scipion-em-tomo after discussion with the Scipion team.

```
SetOfTomoEmbeddings (EMSet)
  _method        String   'tomotwin' | later 'cryosiam', ...
  _dimensions    Integer  embedding length (e.g. 32)
  _coordinates   Pointer  -> SetOfCoordinates3D, a sibling output of the same protocol;
                            every coordinate carries _embeddingRow (Integer)
  items: TomoEmbeddings (EMObject)
    _tsId          String   tomogram id
    _fileName      String   embeddings file, native format (.temb for TomoTwin)
    _umapFileName  String   optional 2D projection file (.tumap)
    _count         Integer  rows in the file
```

Files stay in their native format in the producing protocol's `extra/`.

**Row link.** Coordinate `c` with `c._tomoId == tsId` and `c._embeddingRow == i` is row `i` of that tomogram's embeddings file.

## Protocols

| # | Protocol | Inputs | Outputs |
|---|----------|--------|---------|
| 1 | `ProtPickyMateEmbedTomoTwin` | `SetOfCoordinates3D` (tomograms from its precedents) | `SetOfCoordinates3D` (copies of the inputs plus `_embeddingRow`), `SetOfTomoEmbeddings` |
| 2 | `ProtPickyMateImportEmbeddings` | `SetOfTomograms`; `.temb` (+ optional `.tumap`) per tomogram, matched by tsId; optional `SetOfCoordinates3D` | same as #1 |
| 3 | `ProtPickyMateCurate` | `SetOfTomoEmbeddings`; optional companion `SetOfTomograms`; optional previous curate protocol | one `SetOfCoordinates3D` per PickyMate set |

**1. Embed (GPU).** For each tomogram:
1. Write `extra/picks/{tsId}.txt` in the set's own order, with no sorting.
2. Run `tomotwin_embed_picks.py -m <model> -v <tomo> -c picks/{tsId}.txt -o tomotwin/`.
3. Optional 2-D map, chosen in the form: umap-learn in PickyMate's env (default), or `tomotwin_tools.py umap -i tomotwin/{tsId}.temb -o tomotwin/`, or none.

Both programs run through `tomotwin.Plugin.getProgram` and its model variable.

**2. Import (no GPU).** Used for development and for the tests.
- With coordinates: compare the `.temb` X/Y/Z against the coordinates row by row with `atol=1.0`, as PickyMate does, and fail on a mismatch.
- Without coordinates: create the coordinates from the `.temb` X/Y/Z, with no orientation or score.
- Either way the output coordinates carry `_embeddingRow`.

**3. Curate (interactive step, emantomo boxer pattern).**

*Setup*
1. If a previous curate protocol is given, copy its whole `extra/` (working directories and session caches) first, so the user continues from that state without touching the earlier protocol's files. Duplicating a curate protocol without this input starts from scratch.
2. For each tomogram, write `extra/candidates/{tsId}/Candidates.txt` from the embeddings' coordinates, in `_embeddingRow` order. Every tomogram's import set is then named **`Candidates`**.

*Launch*

3. Write `extra/session.csv` with these columns:
   - `tomogram`
   - `working_dir` = `{tsId}_picks`
   - `embedded_particle_list`
   - `tomotwin_embeddings`, `tomotwin_umap`
   - `companion_tomogram`, from the companion set matched by tsId.
4. Run `pickymate --session session.csv` in the PickyMate env and wait for it to close.

*Read back*

5. Ask whether to save, then read every set file of every working directory.
6. Make one output per set name across tomograms. The output name is `output` plus the set name with non-alphanumerics removed, e.g. `outputConfirmed`, `outputRecycleBin`, `outputCandidates`.
7. Each row becomes a coordinate:
   - A row with an `embedding_row` becomes a **clone** of the original coordinate, keeping orientation, score and groupId.
   - A row with an empty `embedding_row` (hand pick) becomes a new `Coordinate3D` with no orientation.
8. **Saving replaces this protocol's outputs**, so downstream protocols must be re-run. To branch safely, start a new curate protocol from this one (setup step 1).

**Extensibility.**
- A new method adds one embed protocol that outputs `SetOfTomoEmbeddings` with its own `_method`.
- Curate maps `_method` → manifest columns (`tomotwin` → `tomotwin_embeddings`/`tomotwin_umap`). Nothing else changes.

## Plugin and install

- **Package.** `pickymate` (Scipion plugin), entry point `[project.entry-points."pyworkflow.plugin"] pickymate = "pickymate"`. PickyMate's own package is also called `pickymate` (since 0.1.1; it was `boxer`), as with the tomotwin plugin and TomoTwin: the two never meet, because PickyMate runs in its own env with Scipion's `PYTHONPATH` removed, and the helper scripts' folder holds no `pickymate` package.
- **Requirements.** `scipion-em`, `scipion-pyworkflow`, `scipion-em-tomo`.
- **scipion-em-tomotwin is optional.**
  - It is imported in exactly one place, lazily, inside the embed protocol.
  - Without it, the embed protocol's `_validate` says "install scipion-em-tomotwin", and import and curate still work.
  - Making it a hard dependency later is a one-line change to the requirements.
- **`defineBinaries`.**
  - Package `pickymate`, version `0.1.1`, `tar='void.tgz'`.
  - Command: `conda create -n pickymate-0.1.1 python=3.12 pip`, then `pip install pickymate==0.1.1` from PyPI. `tools/` and `tutorial/` come from the same release's GitHub archive (tag `v0.1.1`) into `software/em/pickymate-0.1.1`. Needs `wget`, no longer `git`.
  - The command ends with a target file, as in scipion-em-tomotwin.
- **Variables.**
  - `PICKYMATE_ENV_ACTIVATION`, default `conda activate pickymate-0.1.1`.
  - `PICKYMATE_HOME`, default `pickymate-0.1.1` under `software/em`. It locates `tools/` and `tutorial/`.
  - Dev override: set both in `scipion.conf` to point at your own clone (it has `tools/` and `tutorial/`) and env.
- **Helpers.** `getActivationCmd()`, `getProgram(cmd)`, and `getEnviron()`, which drops `PYTHONPATH`.

## Tests = the tutorial

The tests reuse PickyMate's tutorial as it is, so each test also serves as a tutorial walkthrough:
- EMPIAR-10988 DEF, TS_027 and TS_028.
- Picks from `PICKYMATE_HOME/tutorial/GapStop_ribosomes/`.
- `.temb`/`.tumap` from `PICKYMATE_HOME/tutorial/TomoTwin/`.
- Tomograms (1.8 GB + 0.9 GB) downloaded from EMPIAR on the first run into `$SCIPION_TESTS/pickymate_tutorial/tomograms/`, then reused.
- Tests skip with a clear message when offline and the cache is empty.
- The GUI step is checked by hand. Curate's read-back is tested headless, on set files written by the test.

## Milestones

**M1 — the plugin installs PickyMate.**
- Scope: skeleton (`pyproject.toml`, `pickymate/__init__.py`, `constants.py`, an empty `protocols.conf`), `defineBinaries`, variables and helpers.
- Acceptance:
  1. `scipion3 installp -p plugins/scipion-em-pickymate --devel` succeeds.
  2. `scipion3 installb pickymate` creates the env and the clone at `v0.1.0`.
  3. A Scipion test runs `Plugin.getProgram("pickymate --help")` with exit status 0. (Passed, then removed 2026-11-28: a test that needs the install to run cannot test the install. The M2+ tests exercise the env anyway.)
- Prerequisites, owner: push tag `v0.1.0` to github.com/Image-Analysis-Hub/PickyMate (done).
- Prerequisites, M2+: install `scipion-em-tomo` (devel, from `plugins/`) and add it to the dependencies.
- As built:
  - Dependencies are listed in `pyproject.toml`; there is no `requirements.txt`.
  - There is no `protocols.conf` yet, because M1 has no protocols. It arrives with M2.
  - The installer creates a `pickymate_installed` marker file at the end, so a half-finished install is never counted as done.
- Install note: when `scipion.cnb.csic.es` is down, `installb` hangs fetching `void.tgz`, an empty placeholder. Workaround: `tar czf software/em/void.tgz -T /dev/null`.

**M2 — the data model and the import protocol (#2).**
- Tutorial test: import TS_027/TS_028, with and without coordinates.
- Confirm the origin convention.

- As built:
  - `pickymate/objects.py`: `TomoEmbeddings`, `SetOfTomoEmbeddings` as specified.
  - `ProtPickyMateImportEmbeddings` reads `{tsId}.temb` (and `{tsId}.tumap` when present) from one folder and copies them to `extra/tomotwin/`.
  - `.temb` files are read by `pickymate/read_temb.py`, run in PickyMate's env through `Plugin.getProgram('python')`. It uses PickyMate's own `pickymate.embeddings_io` loaders and repeats PickyMate's `.tumap` checks (row count, coordinates within `atol=1.0`).
  - With coordinates, the outputs are clones that keep the input set's precedents, sampling and box size. Every tomogram needs a `.temb`, and every coordinate's tomogram must be in the input; `_validate` names the ones that fail.
  - Without coordinates, the box size is a parameter (default 37, TomoTwin's window).
  - Without coordinates, the `.temb`'s recorded tomogram shape (`tomogram_input_shape`, when present) must equal the input tomogram's dimensions, or the import stops. This catches the same tsIds at another binning. PickyMate itself only warns on this mismatch (`main_window.py` `_note_volume_shape`); the plugin stops because it creates the coordinates from the `.temb` positions on these tomograms, so they would land in the wrong places. The check is skipped when the shape isn't recorded or the tomogram can't be read. With coordinates, the outputs stay on the coordinates' own tomograms and the row-for-row check compares positions only, so a `.temb` embedded on another binning from unscaled picks is not detected.
  - `_coordinates` is a pointer to the protocol with `extended='outputCoordinates'`; the test checks that it resolves after reloading.
  - Tests: with coordinates, without coordinates (origin check), and form validation (nothing launched). All runs pass; none fails on purpose. Inputs come only from the tutorial folder and the tomogram cache, never from tmp. Each run is labelled `input: ...` or `test: ...`. Tomograms come from tomo's `ProtImportTomograms` at 13.48 Å/px (TS_028's header; TS_027's header carries none); picks come from tomo's `.txt` importer.
  - Run: `scipion3 tests pickymate.tests.test_import pickymate.tests.test_curate pickymate.tests.test_embed` (the package name alone, `pickymate.tests`, finds no tests).
- Open (owner): the tutorial picks look **1-based**. Their x and y maxima equal the dimensions exactly (960, 928), and no coordinate is 0, so x = 960 is out of range if 0-based. It does not block: the plugin hands PickyMate the same numbers the standalone tutorial does, and a 1-voxel offset is within `atol`.

**M3 — the curate protocol (#3).**
- Covers Candidates naming, the companion tomogram, continuing from a previous protocol, replacing outputs, clones and hand picks.

- As built:
  - `ProtPickyMateCurate`: a setup step (copy the previous curate's `extra/` on first setup only, write `candidates/{tsId}/Candidates.txt` and `session.csv`), then an interactive step (run `pickymate --session`, ask to save, read back), as in emantomo's boxer.
  - **Departure from step 7, pending the owner's OK:** a clone takes PickyMate's position when it differs from the original by more than 1 voxel (`atol=1.0`, beyond PickyMate's rounding/clamping), so particles the user dragged keep their new position. Orientation, score and group still come from the original.
  - `session.csv` paths inside the project are relative to the manifest; paths outside it stay absolute. PickyMate resolves relative paths against the manifest's folder and repairs its own saved embedding paths (`embeddings.settings`) from the manifest, so a moved project reopens, as long as Scipion's own links to the raw tomograms still work. If the raw data moved too, Scipion's project import with a search location (`Project.fixLinks`) relinks them. The test checks that no path is absolute.
  - Every output coordinate gets a fresh id (clones and hand picks would otherwise collide).
  - A hand pick is built from a clone of a coordinate of its tomogram, with every value cleared, then given its position, identity orientation, score 0, group 0 and an empty `_embeddingRow`. A Scipion set takes its columns from its first item: with a bare `Coordinate3D`, clones carrying extra attributes would either lose them (hand pick first) or crash the save (clone first). Both were checked on a scratch set.
  - Re-saving: a set that no longer exists keeps its output, now empty, rather than being deleted. `Project._updateProtocol` re-adds output names a run drops, so a deleted output would come back with stale data. A set file with no rows makes no new output. Output sqlite files are `coordinates3d_<outputName>.sqlite`.
  - `_validate`: the embeddings method must be known, and "continue from" must use the same embeddings set.
  - Tests drive the protocol in-process (setup for real, then the test writes the set files PickyMate would save, then read-back), and mark those runs finished; their labels say "simulated session". `session.csv` is parsed by PickyMate's own `Session.from_manifest` in its env, and every path is checked to exist.
  - Checked by hand: `pickymate --session` on a generated manifest starts under Scipion's environment (2026-11-28). Not yet checked: the save dialog, and relaunching a finished curate run from the GUI (the real re-save path, which syncs through the run's own database).

**M4 — the embed protocol (#1).**
- Needs scipion-em-tomotwin with its binaries and model.
- GPU check: embedding the tutorial picks should reproduce the tutorial `.temb` within float16 tolerance.

- As built:
  - `ProtPickyMateEmbedTomoTwin` subclasses the import protocol and shares its output step: it embeds into `extra/tomotwin/`, then reads and checks the files with the same `read_temb.py`. The tomograms are the coordinates' precedents; only tomograms with picks are embedded.
  - One step per tomogram: write `extra/picks/{tsId}.txt` (the set's own order, the order the cross-check uses), run PickyMate's `tools/tomotwin_embed_picks.py` in TomoTwin's env, make the 2-D map, read back. Outputs come in a last, non-GPU step.
  - The single lazy TomoTwin import point is `tomotwinPlugin()` (`Domain.getPluginModule('tomotwin')`). `_validate` asks for scipion-em-tomotwin when it is missing, and for the model when its file is missing.
  - Batch size is a parameter (default 128, TomoTwin's). On a 6 GB GPU 128 runs out of memory; 32 works.
  - **UMAP, a choice in the form (owner's call, 2026-11-28):** umap-learn on the CPU (default), TomoTwin's `tomotwin_tools.py umap`, or none. TomoTwin's runs on cuML/cuDF 24.08, which needs a Volta or newer GPU (compute capability 7.0); the dev machine's GTX 1060 (6.1) can't run it, so that branch is untested. umap-learn is a declared PickyMate dependency; `pickymate/umap_temb.py` uses the settings of PickyMate's own session map (`pickymate/umap_worker.py`: 15 neighbours, min_dist 0.1, no fixed seed) and writes a `.tumap` (X, Y, Z, umap_0, umap_1). Without a `.tumap`, PickyMate has no per-tomogram map, only its session-wide one. A tomogram with fewer than 4 picks gets no map, whichever option is chosen, because UMAP fails on so few points: umap-learn on 2, and on 3 before 0.6; cuML on 1 and 2. `embedStep` decides this from the pick count, after deleting any `.tumap` an earlier attempt of the same run left behind.
  - The tool clamps picks up to 2 px outside the volume only for cutting the box; the `.temb` keeps the original X/Y/Z, so the `atol=1.0` cross-check still holds.
  - The tool's `.temb` has no `coord_index` column (the tutorial's has); PickyMate's loader and `read_temb.py` read both.
  - GPU check (2026-11-28, GTX 1060, TS_027 by hand): same X/Y/Z row for row, largest value difference 0.0012, lowest cosine 0.999997. The test asserts cosine > 0.999 for both tomograms, with PickyMate's loader.
  - Environment note: a shell `LD_LIBRARY_PATH` pointing at a system CUDA 11.4 breaks cupy in TomoTwin's env (wrong `libcublasLt`). Embedding is unaffected; TomoTwin's UMAP would fail with it set.
  - Test `test_embed.py`: skipped without scipion-em-tomotwin, its model, or `nvidia-smi`. Batch size 32.

## Decisions (interview 2026-11-27)

| Topic | Decision |
|---|---|
| Install source | PyPI `pickymate`; `tools/` and `tutorial/` from the release's GitHub archive (changed 2026-11-30; was git clone + `pip install -e .`) |
| Env | dedicated `pickymate-<ver>`, python 3.12 |
| Pin | release `0.1.1` (PyPI and tag `v0.1.1`) |
| Embeddings | computed by the plugin; also importable (needed for GPU-less dev and tests) |
| Protocols | embed, import, curate |
| Pick order | the set's own order |
| Outputs | every PickyMate set, one output per set name |
| Import inputs | `.temb`; coordinates optional and cross-checked when given (`atol=1.0`) |
| Link to curate | new PickyMate-agnostic `SetOfTomoEmbeddings`, one item per tomogram |
| Launch | interactive step, always `--session` |
| Import set name | uniform `Candidates` (the plugin names the list file) |
| Re-save | replaces outputs; a new curate can start from a copy of a previous one |
| MVP extras | UMAP, orientation-preserving clones, hand picks, companion tomogram |
| TomoTwin plugin | optional; one lazy import point (the switch to a hard dependency later) |
| Tests | the PickyMate tutorial; EMPIAR tomograms cached in `$SCIPION_TESTS` |
| Order | M1 install → M2 model + import → M3 curate → M4 embed |

## Not in the MVP

- CryoSiam.
- Several embedding methods on the same picks.
- Sorting picks by score.
- Streaming.
- Tomograms larger than 2048 voxels along an axis (the float16 `.temb` coordinates; revisit if needed).
