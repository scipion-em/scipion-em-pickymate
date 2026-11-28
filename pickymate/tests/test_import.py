"""M2: the PickyMate tutorial (EMPIAR-10988 DEF, TS_027/TS_028) imported into Scipion."""
import json
import unittest
import os
import urllib.request

import numpy as np
from pyworkflow import Config
from pyworkflow.tests import BaseTest, setupTestProject
from tomo.constants import BOTTOM_LEFT_CORNER
from tomo.protocols import ProtImportCoordinates3D, ProtImportTomograms

from pickymate import Plugin
from pickymate.protocols import ProtPickyMateImportEmbeddings

TS_IDS = ['TS_027', 'TS_028']
EMPIAR_URL = 'https://ftp.ebi.ac.uk/empiar/world_availability/10988/data/DEF/tomograms/'
SAMPLING = 13.48  # Å/px, from TS_028's header; TS_027's header carries none
TOMO_DIR = os.path.join(Config.SCIPION_TESTS, 'pickymate_tutorial', 'tomograms')


def tutorialPath(*p):
    return Plugin.getHome('tutorial', *p)


def getTomograms():
    """Download the tutorial tomograms once into $SCIPION_TESTS, then reuse them."""
    os.makedirs(TOMO_DIR, exist_ok=True)
    for tsId in TS_IDS:
        dest = os.path.join(TOMO_DIR, f'{tsId}.rec')
        if not os.path.exists(dest):
            print(f'Downloading {tsId}.rec from EMPIAR to {TOMO_DIR} (first run only)...')
            urllib.request.urlretrieve(EMPIAR_URL + f'{tsId}.rec', dest + '.part')
            os.replace(dest + '.part', dest)  # a broken download never looks cached
    return TOMO_DIR


class TutorialBase(BaseTest):
    """Tutorial tomograms and GapStop picks, imported with tomo's own importers."""
    @classmethod
    def setUpClass(cls):
        try:
            getTomograms()
        except OSError as e:
            raise unittest.SkipTest(f'Tutorial tomograms not cached and EMPIAR unreachable: {e}')
        setupTestProject(cls)
        prot = cls.newProtocol(ProtImportTomograms,
                               filesPath=TOMO_DIR, filesPattern='*.rec', samplingRate=SAMPLING)
        prot.setObjLabel('input: tutorial tomograms TS_027, TS_028')  # objLabel= kwarg is dropped
        cls.launchProtocol(prot)
        cls.tomograms = prot.Tomograms
        prot = cls.newProtocol(ProtImportCoordinates3D,
                               filesPath=tutorialPath('GapStop_ribosomes'), filesPattern='*.txt',
                               importTomograms=cls.tomograms, boxSize=37, samplingRate=SAMPLING)
        prot.setObjLabel('input: tutorial GapStop ribosome picks')
        cls.launchProtocol(prot)
        cls.picks = prot.outputCoordinates


    def checkOutputs(self, prot):
        """Shared by the import and embed tests: every tutorial pick has its embedding row."""
        emb, coords = prot.outputEmbeddings, prot.outputCoordinates
        self.assertEqual(emb.getMethod(), 'tomotwin')
        self.assertEqual(emb.getDimensions(), 32)
        self.assertEqual(emb.getCoordinates().getObjId(), coords.getObjId())
        rows = {}
        for c in coords.iterCoordinates(orderBy='id'):
            rows.setdefault(c.getTomoId(), []).append(c._embeddingRow.get())
        for e in emb:
            n = len(np.loadtxt(tutorialPath('GapStop_ribosomes', f'{e.getTsId()}.txt')))
            self.assertEqual(e.getCount(), n)
            self.assertEqual(rows[e.getTsId()], list(range(n)))
            self.assertTrue(os.path.exists(e.getFileName()) and os.path.exists(e.getUmapFileName()))
        return coords


class TestImportEmbeddings(TutorialBase):
    def newImport(self, label, coordinates=None, folder=None):
        prot = self.newProtocol(ProtPickyMateImportEmbeddings, inputTomograms=self.tomograms,
                                embeddingsDir=folder or tutorialPath('TomoTwin'),
                                inputCoordinates=coordinates)
        prot.setObjLabel(label)
        return prot

    def runImport(self, label, coordinates=None):
        prot = self.newImport(label, coordinates)
        self.launchProtocol(prot)
        return self.proj.mapper.selectById(prot.getObjId())  # outputs as read back from the project

    def test_with_coordinates(self):
        prot = self.runImport('test: import embeddings with picks (cross-check vs .temb)', self.picks)
        coords = self.checkOutputs(prot)
        orig = {c.getObjId(): c.getPosition(BOTTOM_LEFT_CORNER) for c in self.picks.iterCoordinates()}
        for c in coords.iterCoordinates():  # clones: same ids, same positions
            self.assertEqual(c.getPosition(BOTTOM_LEFT_CORNER), orig[c.getObjId()])

    def test_without_coordinates(self):
        prot = self.runImport('test: import embeddings without picks (coords + origin from .temb)')
        coords = self.checkOutputs(prot)
        tomo = {t.getTsId(): t for t in self.tomograms}['TS_027']
        with open(prot._getExtraPath('TS_027.json')) as f:
            info = json.load(f)
        # TomoTwin saw the same volume Scipion holds: (z, y, x) vs (x, y, z)
        self.assertEqual(tuple(info['shape_zyx'][::-1]), tomo.getDim())
        picks = np.loadtxt(tutorialPath('GapStop_ribosomes', 'TS_027.txt'))
        first = next(c for c in coords.iterCoordinates(orderBy='id') if c.getTomoId() == 'TS_027')
        self.assertEqual(first.getPosition(BOTTOM_LEFT_CORNER), tuple(picks[0]))
        # Origin: PickyMate's corner index x is stored in Scipion's centred frame as x - nx/2
        nx, ny, nz = tomo.getDim()
        self.assertEqual((first._x.get(), first._y.get(), first._z.get()),
                         tuple(picks[0] - np.array([nx, ny, nz]) / 2))

    def test_validate(self):
        # form checks only: nothing is launched, so no run appears in the project
        noTemb = self.newImport('', folder=tutorialPath('GapStop_ribosomes'))
        errors = ' '.join(noTemb.validate())
        self.assertIn('TS_027', errors)
        self.assertIn('TS_028', errors)
        noTomos = self.newProtocol(ProtPickyMateImportEmbeddings, embeddingsDir=tutorialPath('TomoTwin'))
        self.assertTrue(noTomos.validate())
