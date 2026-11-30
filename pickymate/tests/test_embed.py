"""M4: embed the PickyMate tutorial picks with TomoTwin (GPU) and get the tutorial's
own embeddings back. Skipped without scipion-em-tomotwin (binaries + model) or a GPU."""
import os
import shutil
import unittest

import pyworkflow.utils as pwutils
from tomo.constants import BOTTOM_LEFT_CORNER

from pickymate import Plugin
from pickymate.protocols import ProtPickyMateEmbedTomoTwin
from pickymate.protocols.protocol_embed_tomotwin import tomotwinPlugin
from pickymate.tests.test_import import TutorialBase, tutorialPath

# Run by PickyMate's own loader, in its env: same picks in the same rows, same
# embeddings up to float16 and mixed-precision rounding (measured: cosine >= 0.999997).
COMPARE = """
import sys
import numpy as np
from pickymate import embeddings_io
ours, ref = (embeddings_io.load_tomotwin_embeddings(p) for p in sys.argv[1:3])
assert np.array_equal(ours['coords_xyz'], ref['coords_xyz']), 'picks differ'
a, b = (np.asarray(e['embeddings'], dtype=np.float64) for e in (ours, ref))
cos = (a * b).sum(1) / np.linalg.norm(a, axis=1) / np.linalg.norm(b, axis=1)
assert cos.min() > 0.999, cos.min()
"""


class TestEmbedTomoTwin(TutorialBase):
    @classmethod
    def setUpClass(cls):
        tomotwin = tomotwinPlugin()
        if (tomotwin is None or not os.path.exists(tomotwin.getVar('TOMOTWIN_MODEL'))
                or not shutil.which('nvidia-smi')):
            raise unittest.SkipTest('Needs scipion-em-tomotwin (binaries + model) and an NVIDIA GPU.')
        super().setUpClass()

    def test_embed_tutorial_picks(self):
        prot = self.newProtocol(ProtPickyMateEmbedTomoTwin, inputCoordinates=self.picks,
                                batchSize=32)  # fits a 6 GB GPU; TomoTwin's 128 does not
        prot.setObjLabel('test: embed the tutorial picks with TomoTwin + umap-learn map (vs tutorial .temb)')
        self.launchProtocol(prot)
        prot = self.proj.mapper.selectById(prot.getObjId())  # outputs as read back from the project

        coords = self.checkOutputs(prot)
        orig = {c.getObjId(): c.getPosition(BOTTOM_LEFT_CORNER) for c in self.picks.iterCoordinates()}
        for c in coords.iterCoordinates():  # clones: same ids, same positions
            self.assertEqual(c.getPosition(BOTTOM_LEFT_CORNER), orig[c.getObjId()])
        for e in prot.outputEmbeddings:
            pwutils.runJob(None, Plugin.getProgram('python'),
                           ['-c', COMPARE, os.path.abspath(e.getFileName()),
                            tutorialPath('TomoTwin', f'{e.getTsId()}.temb')],
                           env=Plugin.getEnviron())
