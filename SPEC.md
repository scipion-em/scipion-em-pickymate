# scipion-em-pickymate — specification

Status: design agreed with the owner on 2026-11-27. **M1 done** (2026-11-27, all three acceptance checks pass). **M2 is next.**

## Goal

Run PickyMate's curation loop inside Scipion:
template-matching picks (`SetOfCoordinates3D`) → embed every pick → curate interactively in PickyMate → every curated set back as a `SetOfCoordinates3D`.

The MVP supports TomoTwin embeddings only. Other methods (CryoSiam, …) plug in later as new embed protocols producing the same object type.

## Facts the design rests on

**PickyMate input.** A session manifest, `session.csv`, with one row per tomogram. Its columns are `tomogram, working_dir, embedded_particle_list, tomotwin_embeddings, tomotwin_umap, cryosiam_embeddings, cryosiam_umap, companion_tomogram`.
- Relative paths resolve against the manifest's folder.
- The import columns are used only on a tomogram's first open; after that its `working_dir` is resumed.

**Coordinates.**
- PickyMate uses 0-based voxel indices from the volume corner: `data[z, y, x]` (`boxer/volume.py:71`). In Scipion this is `BOTTOM_LEFT_CORNER`, to be confirmed by a test in M2.
- `embedding_row` is assigned 0..N-1 in the particle list's order (`boxer/main_window.py:1546`).
- The import set is named after the particle-list file's base name (`main_window.py:1622`).

**`.temb` files.**
- A `.temb` is a pickled DataFrame `Z, Y, X, "0".."D-1"` stored as **float16**. It keeps the original, unclamped pick coordinates.
- float16 holds integer voxel positions exactly only up to 2048. Above that, the cross-check against the particle list can fail.
- PickyMate's own cross-check uses `atol=1.0` (`main_window.py:1522`).

**PickyMate output.** One CSV per set in `<working_dir>/`, with columns `x,y,z,uid,embedding_row,score`. Hand picks have an empty `embedding_row`.

**Embedding tool.** `PickyMate/tools/tomotwin_embed_picks.py` embeds the picks row for row, in a TomoTwin Python (written against 0.9.1).
- `tools/` and `tutorial/` exist only in a clone; neither is in the pip package.
- No scipion-em-tomotwin protocol embeds picked coordinates.

**Scipion.** It has no embedding object; this plugin defines one.

**This machine.**
- Scipion 3.9.0 (pyworkflow 3.12.0, em 3.11.1).
- `scipion-em-tomo` and `scipion-em-tomotwin` are cloned under `plugins/` but not installed.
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
3. Run `tomotwin_tools.py umap -i tomotwin/{tsId}.temb -o tomotwin/`.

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

- **Package.** `pickymate` (Scipion plugin), entry point `[project.entry-points."pyworkflow.plugin"] pickymate = "pickymate"`. There is no clash with PickyMate itself, whose modules are `boxer`/`tomo_boxer` and live in their own env.
- **Requirements.** `scipion-em`, `scipion-pyworkflow`, `scipion-em-tomo`.
- **scipion-em-tomotwin is optional.**
  - It is imported in exactly one place, lazily, inside the embed protocol.
  - Without it, the embed protocol's `_validate` says "install scipion-em-tomotwin", and import and curate still work.
  - Making it a hard dependency later is a one-line change to the requirements.
- **`defineBinaries`.**
  - Package `pickymate`, version `0.1.0`, `tar='void.tgz'`.
  - Command: `git clone` PickyMate at tag `v0.1.0` into `software/em/pickymate-0.1.0`, `conda create -n pickymate-0.1.0 python=3.12 pip`, then `pip install -e .`.
  - The command ends with a target file, as in scipion-em-tomotwin.
- **Variables.**
  - `PICKYMATE_ENV_ACTIVATION`, default `conda activate pickymate-0.1.0`.
  - `PICKYMATE_HOME`, default `pickymate-0.1.0` under `software/em`. It locates `tools/` and `tutorial/`.
  - Dev override: set both in `scipion.conf` to point at your own clone and env.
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
  3. A Scipion test runs `Plugin.getProgram("pickymate --help")` with exit status 0.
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

**M3 — the curate protocol (#3).**
- Covers Candidates naming, the companion tomogram, continuing from a previous protocol, replacing outputs, clones and hand picks.

**M4 — the embed protocol (#1).**
- Needs scipion-em-tomotwin with its binaries and model.
- GPU check: embedding the tutorial picks should reproduce the tutorial `.temb` within float16 tolerance.

## Decisions (interview 2026-11-27)

| Topic | Decision |
|---|---|
| Install source | git clone + `pip install -e .` (keeps `tools/`, `tutorial/`) |
| Env | dedicated `pickymate-<ver>`, python 3.12 |
| Pin | tag `v0.1.0` (owner creates it) |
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
