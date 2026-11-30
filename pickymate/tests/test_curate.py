"""M3: the curate protocol on the PickyMate tutorial.

PickyMate's GUI can't run in a test, so each curate run is driven in-process: its
setup step runs for real, then the test writes the set files PickyMate would save
(derived from the tutorial picks) into the run's own working dirs, and the run
reads them back. Those runs are labelled "simulated session"."""
import csv
import filecmp
import os

import numpy as np
import pyworkflow.utils as pwutils
from tomo.constants import BOTTOM_LEFT_CORNER

from pickymate import Plugin
from pickymate.protocols import ProtPickyMateCurate, ProtPickyMateImportEmbeddings
from pickymate.tests.test_import import TutorialBase, tutorialPath

HAND_PICK = (100.0, 120.0, 140.0)
MOVED_ROW, MOVE = 3, np.array([20.0, 0.0, 0.0])

# Parsed by PickyMate itself, in its env: every path in the manifest must exist.
CHECK_SESSION = """
import os, sys
from pickymate.session import Session
s = Session.from_manifest(sys.argv[1])
assert s.names == ['TS_027', 'TS_028'], s.names
for e in s.entries:
    paths = [e.tomogram, e.companion] + [p for p in e.import_flags.values() if p]
    assert len(paths) == 5 and all(os.path.isfile(p) for p in paths), paths
"""


def writeSetFile(path, rows):
    with open(path, 'w', newline='') as f:
        w = csv.writer(f)
        w.writerow(['x', 'y', 'z', 'uid', 'embedding_row', 'score'])
        w.writerows(rows)


class TestCurate(TutorialBase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        prot = cls.newProtocol(ProtPickyMateImportEmbeddings, inputTomograms=cls.tomograms,
                               embeddingsDir=tutorialPath('TomoTwin'), inputCoordinates=cls.picks)
        prot.setObjLabel('input: tutorial TomoTwin embeddings of the picks')
        cls.launchProtocol(prot)
        cls.embeddings = prot.outputEmbeddings

    def newCurate(self, label, previous=None):
        prot = self.newProtocol(ProtPickyMateCurate, inputEmbeddings=self.embeddings,
                                companionTomograms=self.tomograms, previousCurate=previous)
        prot.setObjLabel(label)
        self.proj.saveProtocol(prot)
        prot.makePathsAndClean()
        prot.setupStep()
        return prot

    def finish(self, prot):
        prot.createOutputs()
        prot.setFinished()
        self.proj._storeProtocol(prot)
        prot = self.proj.mapper.selectById(prot.getObjId())  # as read back from the project
        prot.setMapper(self.proj.mapper)  # a relaunch would run with one
        return prot

    def simulateSession(self, prot):
        """What PickyMate saves: TS_027 gets a hand pick (first row), 10 confirmed
        with one of them moved, 10 in the Recycle Bin and the rest left as
        Candidates; TS_028 only 5 confirmed (its other sets never saved)."""
        def rows(tsId, start, stop):
            xyz = np.loadtxt(prot._getExtraPath('candidates', tsId, 'Candidates.txt'))
            return [[*xyz[i], i, i, ''] for i in range(start, min(stop, len(xyz)))]

        work = prot._getExtraPath('TS_027_picks')
        pwutils.makePath(work)
        confirmed = rows('TS_027', 0, 10)
        confirmed[MOVED_ROW][:3] = list(np.array(confirmed[MOVED_ROW][:3]) + MOVE)
        writeSetFile(os.path.join(work, 'Confirmed.txt'), [[*HAND_PICK, 9000, '', '']] + confirmed)
        writeSetFile(os.path.join(work, 'Recycle Bin.txt'), rows('TS_027', 10, 20))
        writeSetFile(os.path.join(work, 'Candidates.txt'), rows('TS_027', 20, 10 ** 6))
        work = prot._getExtraPath('TS_028_picks')
        pwutils.makePath(work)
        writeSetFile(os.path.join(work, 'Confirmed.txt'), rows('TS_028', 0, 5))

    def test_read_back_and_resave(self):
        prot = self.newCurate('test: curate session.csv, read-back and re-save (simulated session)')
        pwutils.runJob(None, Plugin.getProgram('python'),
                       ['-c', CHECK_SESSION, os.path.abspath(prot._getExtraPath('session.csv'))],
                       env=Plugin.getEnviron())
        with open(prot._getExtraPath('session.csv'), newline='') as f:  # relative: the project can move
            self.assertFalse([v for row in csv.DictReader(f) for v in row.values() if os.path.isabs(v)])
        self.simulateSession(prot)
        prot = self.finish(prot)
        self.assertEqual(prot.outputConfirmed.getSize(), 1 + 10 + 5)
        self.assertEqual(prot.outputRecycleBin.getSize(), 10)
        n027 = len(np.loadtxt(tutorialPath('GapStop_ribosomes', 'TS_027.txt')))
        self.assertEqual(prot.outputCandidates.getSize(), n027 - 20)

        orig = {(c.getTomoId(), c._embeddingRow.get()): c.getPosition(BOTTOM_LEFT_CORNER)
                for c in self.embeddings.getCoordinates().iterCoordinates()}
        confirmed = [c.clone() for c in prot.outputConfirmed.iterCoordinates(orderBy='id')]  # iteration reuses one object
        hand = confirmed[0]
        self.assertIsNone(hand._embeddingRow.get())
        self.assertEqual(hand.getPosition(BOTTOM_LEFT_CORNER), HAND_PICK)
        self.assertEqual((hand.getScore(), hand.getGroupId()), (0, 0))
        self.assertTrue(np.allclose(hand.getMatrix(), np.eye(4)))
        for c in confirmed[1:]:
            key = (c.getTomoId(), c._embeddingRow.get())
            expected = np.array(orig[key]) + (MOVE if key == ('TS_027', MOVED_ROW) else 0)
            self.assertEqual(c.getPosition(BOTTOM_LEFT_CORNER), tuple(expected))

        # Saving again replaces the outputs: a set gone since the last save is left empty
        os.remove(prot._getExtraPath('TS_027_picks', 'Recycle Bin.txt'))
        prot = self.finish(prot)
        self.assertEqual(prot.outputRecycleBin.getSize(), 0)
        self.assertEqual(prot.outputConfirmed.getSize(), 16)

    def test_continue_from_previous(self):
        first = self.newCurate('test: curate to continue from (simulated session)')
        self.simulateSession(first)
        first = self.finish(first)
        second = self.newCurate('test: curate continued from the one above', previous=first)
        second = self.finish(second)
        for name, out in first.iterOutputAttributes():
            self.assertEqual(getattr(second, name).getSize(), out.getSize())
        # a copy: same files, in the second run's own folder
        cmp = filecmp.dircmp(first._getExtraPath('TS_027_picks'), second._getExtraPath('TS_027_picks'))
        self.assertFalse(cmp.diff_files or cmp.left_only or cmp.right_only)
        self.assertNotEqual(first.getWorkingDir(), second.getWorkingDir())

        # continuing needs the same embeddings: the copied rows refer to their coordinates
        other = self.newProtocol(ProtPickyMateImportEmbeddings, inputTomograms=self.tomograms,
                                 embeddingsDir=tutorialPath('TomoTwin'), inputCoordinates=self.picks)
        other.setObjLabel('input: the same embeddings imported again (for the check above)')
        self.launchProtocol(other)
        wrong = self.newProtocol(ProtPickyMateCurate, inputEmbeddings=other.outputEmbeddings,
                                 previousCurate=first)
        self.assertIn('same embeddings', ' '.join(wrong.validate()))  # form check only, not launched
