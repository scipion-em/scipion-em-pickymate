# scipion-em-pickymate

Scipion plugin for [PickyMate](https://github.com/Image-Analysis-Hub/PickyMate):
interactive curation of cryo-ET template-matching picks, ranked by
pretrained-model embeddings. Design: [SPEC.md](SPEC.md).

## Install

```
scipion3 installp -p /path/to/scipion-em-pickymate --devel
```

This also installs the `pickymate` binary package, as `scipion3 installb pickymate`
would on its own. It clones PickyMate at tag `v0.1.0` into
`software/em/pickymate-0.1.0` and installs it (`pip install -e .`) in a new
conda env `pickymate-0.1.0`. To retry after a failed install, delete
`software/em/pickymate-0.1.0` first.

To use your own PickyMate clone and env instead, set in `scipion.conf`:

```
PICKYMATE_HOME = /path/to/PickyMate
PICKYMATE_ENV_ACTIVATION = conda activate my-pickymate-env
```

The embed protocol also needs [scipion-em-tomotwin](https://github.com/scipion-em/scipion-em-tomotwin)
with its binaries and model, and a GPU. Import and curate work without it.

## Test

The embed test is skipped without scipion-em-tomotwin or a GPU.

```
scipion3 tests pickymate.tests.test_import pickymate.tests.test_curate pickymate.tests.test_embed
```
