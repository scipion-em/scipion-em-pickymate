# scipion-em-pickymate

Scipion plugin for [PickyMate](https://github.com/Image-Analysis-Hub/PickyMate):
interactive curation of cryo-ET template-matching picks, ranked by
pretrained-model embeddings. Design: [SPEC.md](SPEC.md).

## Install

```
scipion3 installp -p /path/to/scipion-em-pickymate --devel
```

This also installs the `pickymate` binary package, as `scipion3 installb pickymate`
would on its own. It creates the conda env `pickymate-0.1.1` and installs PickyMate
from PyPI (`pip install pickymate==0.1.1`). PickyMate's `tools/` (the TomoTwin
embedding script) and `tutorial/` (test data) are not in that package; they are
taken from the same release on GitHub into `software/em/pickymate-0.1.1`. To retry
after a failed install, delete `software/em/pickymate-0.1.1` first.

To use your own PickyMate clone (it has `tools/` and `tutorial/`) and env instead,
set in `scipion.conf`:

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
