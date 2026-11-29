import csv
import os
import re
import shutil

import numpy as np
from pwem.protocols import EMProtocol
from pyworkflow import BETA
from pyworkflow.object import Integer, Scalar
import pyworkflow.protocol.params as params
import pyworkflow.utils as pwutils
from tomo.constants import BOTTOM_LEFT_CORNER
from tomo.objects import Coordinate3D, SetOfCoordinates3D, Tomogram

from .. import Plugin
from .protocol_import_embeddings import EMBEDDING_ROW

CANDIDATES = 'Candidates'  # the import set's name in PickyMate = the list file's base name
# SetOfTomoEmbeddings._method -> session manifest columns (embeddings, umap)
MANIFEST_COLUMNS = {'tomotwin': ('tomotwin_embeddings', 'tomotwin_umap')}
SESSION_HEADER = ['tomogram', 'working_dir', 'embedded_particle_list',
                  'tomotwin_embeddings', 'tomotwin_umap', 'companion_tomogram']


def outputName(setName):
    """'Recycle Bin' -> 'outputRecycleBin'."""
    return 'output' + re.sub('[^A-Za-z0-9]', '', setName)


def readSetFile(path):
    """PickyMate's set file: a header 'x,y,z,uid,embedding_row,score', one row per
    particle; embedding_row is empty for hand picks."""
    with open(path, newline='') as f:
        return list(csv.DictReader(f))


class ProtPickyMateCurate(EMProtocol):
    """Curate embedded picks interactively in PickyMate. Every PickyMate set
    (Confirmed, Recycle Bin, Candidates, your own) comes back as a
    SetOfCoordinates3D. Saving again replaces the outputs; to branch, start a new
    curate protocol from this one."""
    _label = 'curate'
    _devStatus = BETA

    def _defineParams(self, form):
        form.addSection(label='Input')
        form.addParam('inputEmbeddings', params.PointerParam, pointerClass='SetOfTomoEmbeddings',
                      label='Embeddings', important=True)
        form.addParam('companionTomograms', params.PointerParam, pointerClass='SetOfTomograms',
                      allowsNull=True, label='Companion tomograms (optional)',
                      help='E.g. denoised versions, matched by tsId; PickyMate can switch to them.')
        form.addParam('previousCurate', params.PointerParam, pointerClass='ProtPickyMateCurate',
                      allowsNull=True, label='Continue from (optional)',
                      help='Start from a copy of that curate protocol\'s PickyMate state. '
                           'Its own files are not touched.')

    def _insertAllSteps(self):
        self._insertFunctionStep(self.setupStep)
        self._insertFunctionStep(self.curateStep, interactive=True)

    # --------------------------- STEPS ---------------------------------------
    def setupStep(self):
        prev = self.previousCurate.get()
        # only on the first setup: a relaunch must never overwrite the user's work
        if prev is not None and not os.path.exists(self._getSessionFile()):
            shutil.copytree(prev._getExtraPath(), self._getExtraPath(), dirs_exist_ok=True)

        emb = self.inputEmbeddings.get()
        coords = emb.getCoordinates()
        tomos = {t.getTsId(): t.getFileName() for t in coords.getPrecedents()}
        companions = {}
        if self.companionTomograms.get() is not None:
            companions = {t.getTsId(): t.getFileName() for t in self.companionTomograms.get()}
        embCol, umapCol = MANIFEST_COLUMNS[emb.getMethod()]

        rows = []
        for e in emb:
            tsId = e.getTsId()
            xyz = [c.getPosition(BOTTOM_LEFT_CORNER) for c in self._embeddedCoords(tsId)]
            candidates = self._getExtraPath('candidates', tsId, CANDIDATES + '.txt')
            pwutils.makePath(os.path.dirname(candidates))
            np.savetxt(candidates, xyz, fmt='%g')
            rows.append({'tomogram': tomos[tsId], 'working_dir': f'{tsId}_picks',
                         'embedded_particle_list': candidates,
                         embCol: e.getFileName(), umapCol: e.getUmapFileName() or '',
                         'companion_tomogram': companions.get(tsId, '')})

        with open(self._getSessionFile(), 'w', newline='') as f:
            writer = csv.DictWriter(f, SESSION_HEADER)
            writer.writeheader()
            # Paths inside the project relative to the manifest, as PickyMate resolves them, so a
            # moved project still opens; outside ones stay absolute. working_dir is already relative.
            for row in rows:
                writer.writerow({k: os.path.relpath(v, self._getExtraPath())
                                 if v and k != 'working_dir' and not os.path.isabs(v) else v
                                 for k, v in row.items()})

    def curateStep(self):
        self.runJob(Plugin.getProgram('pickymate'), f'--session {self._getSessionFile()}',
                    env=Plugin.getEnviron())
        from pyworkflow.gui.dialog import askYesNo  # here, not at the top: the module also loads headless
        from pyworkflow.utils.properties import Message
        # parent=None: the dialog makes its own Tk root and sets Scipion's fonts, which a
        # protocol process has not done (a tk.Frame parent fails on gui.fontNormal)
        if askYesNo(Message.TITLE_SAVE_OUTPUT, Message.LABEL_SAVE_OUTPUT, None):
            self.createOutputs()

    # --------------------------- OUTPUTS -------------------------------------
    def createOutputs(self):
        """Replace this protocol's outputs with every set file of every working dir."""
        emb = self.inputEmbeddings.get()
        inCoords = emb.getCoordinates()
        tomos = {t.getTsId(): t.clone() for t in inCoords.getPrecedents()}

        sets = {}  # output name -> SetOfCoordinates3D
        for e in emb:
            tsId = e.getTsId()
            workDir = self._getExtraPath(f'{tsId}_picks')
            if not os.path.isdir(workDir):
                continue  # never opened in PickyMate
            byRow = {c.getAttributeValue(EMBEDDING_ROW): c for c in self._embeddedCoords(tsId)}
            for fn in sorted(os.listdir(workDir)):
                if not fn.endswith('.txt'):  # PickyMate's rule; skips UMAP Selection.csv, settings
                    continue
                name = outputName(fn[:-4])
                for row in readSetFile(os.path.join(workDir, fn)):
                    if name not in sets:
                        sets[name] = self._newSet(name, inCoords)
                    sets[name].append(self._toCoordinate(row, byRow, tomos[tsId]))

        # A set gone since the last save becomes empty rather than deleted: the project
        # re-adds outputs a run drops (Project._updateProtocol), so they would come back stale.
        for name, _ in list(self.iterOutputAttributes()):
            if name not in sets:
                sets[name] = self._newSet(name, inCoords)
        for name, coords in sets.items():
            self._defineOutputs(**{name: coords})
            self._defineSourceRelation(self.inputEmbeddings, coords)

    def _toCoordinate(self, row, byRow, tomo):
        xyz = np.array([float(row['x']), float(row['y']), float(row['z'])])
        if row['embedding_row']:
            c = byRow[int(row['embedding_row'])].clone()  # keeps orientation, score, group
            # PickyMate rounds and clamps on import (within 1 voxel); more means the user moved it
            if not np.allclose(c.getPosition(BOTTOM_LEFT_CORNER), xyz, atol=1.0):
                c.setPosition(*xyz, BOTTOM_LEFT_CORNER)
        else:  # hand pick, made from a clone so it has the same columns as the clones in its set
            template = next(iter(byRow.values()), None)
            c = template.clone() if template else Coordinate3D()
            for _, attr in c.getAttributes():
                if isinstance(attr, Scalar):
                    attr.set(None)  # nothing of the template survives, plugin-specific values included
            if template is None:
                setattr(c, EMBEDDING_ROW, Integer())
            c.setVolume(tomo)
            c.setPosition(*xyz, BOTTOM_LEFT_CORNER)
            c.setMatrix(np.eye(4))
            c.setGroupId(0)
            c.setScore(0)
        c.setObjId(None)  # fresh ids: clones and hand picks would otherwise collide
        return c

    def _newSet(self, name, inCoords):
        coords = SetOfCoordinates3D.create(self._getPath(), suffix=name)
        coords.copyInfo(inCoords)
        return coords

    # --------------------------- INFO ----------------------------------------
    def _validate(self):
        emb = self.inputEmbeddings.get()
        if emb is not None and emb.getMethod() not in MANIFEST_COLUMNS:
            return [f'Embeddings method "{emb.getMethod()}" is not supported yet.']
        prev = self.previousCurate.get()
        if prev is not None and emb is not None and prev.inputEmbeddings.get().getObjId() != emb.getObjId():
            return ['"Continue from" must use the same embeddings: its PickyMate rows '
                    'refer to those coordinates.']
        return []

    def _summary(self):
        outputs = [f'{name}: {out.getSize()} particles' for name, out in self.iterOutputAttributes()]
        return outputs or ['No output yet: curate in PickyMate, close it and answer Yes to save.']

    # --------------------------- UTILS ---------------------------------------
    def _getSessionFile(self):
        return self._getExtraPath('session.csv')

    def _embeddedCoords(self, tsId):
        """This tomogram's input coordinates in embedding-row order."""
        coords = self.inputEmbeddings.get().getCoordinates()
        tomo = coords.getPrecedents()[{Tomogram.TS_ID_FIELD: tsId}]
        return sorted((c.clone() for c in coords.iterCoordinates(tomo)),
                      key=lambda c: c.getAttributeValue(EMBEDDING_ROW))
