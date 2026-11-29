import json
import os

import numpy as np
from pwem.protocols import EMProtocol
from pyworkflow import BETA
from pyworkflow.object import Integer
import pyworkflow.protocol.params as params
import pyworkflow.utils as pwutils
from tomo.constants import BOTTOM_LEFT_CORNER
from tomo.objects import Coordinate3D, SetOfCoordinates3D

from .. import Plugin
from ..objects import SetOfTomoEmbeddings, TomoEmbeddings

OUTPUT_COORDINATES = 'outputCoordinates'
OUTPUT_EMBEDDINGS = 'outputEmbeddings'
EMBEDDING_ROW = '_embeddingRow'
READ_TEMB = os.path.join(os.path.dirname(os.path.dirname(__file__)), 'read_temb.py')


def checkSameRows(tsId, embXyz, coordXyz):
    """PickyMate's own cross-check (main_window.py): same count, same positions
    row for row within one voxel (the .temb stores float16)."""
    if len(embXyz) != len(coordXyz):
        raise ValueError(f"{tsId}: the .temb holds {len(embXyz)} particles "
                         f"but the coordinates have {len(coordXyz)}.")
    if not np.allclose(embXyz, coordXyz, atol=1.0):
        raise ValueError(f"{tsId}: the .temb coordinates don't match the input "
                         f"coordinates row for row -- not the same picks in the same order.")


def tsCoordinates(coords, tomo):
    """One tomogram's coordinates in the set's own order: the order of the .temb rows."""
    return [c.clone() for c in coords.iterCoordinates(tomo, orderBy='id')]  # iteration reuses one object


class ProtPickyMateImportEmbeddings(EMProtocol):
    """Import TomoTwin embeddings (.temb, optional .tumap) computed outside Scipion,
    one file per tomogram named {tsId}.temb. With input coordinates, the files must
    hold the same picks in the same order; without, coordinates are created from
    the .temb positions."""
    _label = 'import embeddings'
    _devStatus = BETA
    _possibleOutputs = {OUTPUT_COORDINATES: SetOfCoordinates3D,
                        OUTPUT_EMBEDDINGS: SetOfTomoEmbeddings}

    def _defineParams(self, form):
        form.addSection(label='Input')
        form.addParam('inputTomograms', params.PointerParam, pointerClass='SetOfTomograms',
                      label='Tomograms', important=True)
        form.addParam('embeddingsDir', params.PathParam, label='Embeddings folder', important=True,
                      help='Holds {tsId}.temb for every tomogram, and optionally {tsId}.tumap.')
        form.addParam('inputCoordinates', params.PointerParam, pointerClass='SetOfCoordinates3D',
                      allowsNull=True, label='Coordinates (optional)',
                      help='The picks the embeddings were computed from, in the same order. '
                           'They are cross-checked against the .temb positions and kept '
                           '(orientation, score, group). Leave empty to create coordinates '
                           'from the .temb positions; the tomograms must then be the ones '
                           'TomoTwin embedded (same size, checked when the .temb records it).')
        form.addParam('boxSize', params.IntParam, default=37, label='Box size (px)',
                      help='Used only without input coordinates. 37 is TomoTwin\'s window.')

    def _insertAllSteps(self):
        self._insertFunctionStep(self.readEmbeddingsStep)
        self._insertFunctionStep(self.createOutputStep)

    # --------------------------- STEPS ---------------------------------------
    def readEmbeddingsStep(self):
        pwutils.makePath(self._getExtraPath('tomotwin'))
        for tsId in self._getTsIds():
            temb, tumap = self._getInputFiles(tsId)
            pwutils.copyFile(temb, self._getEmbFile(tsId, '.temb'))
            if os.path.exists(tumap):
                pwutils.copyFile(tumap, self._getEmbFile(tsId, '.tumap'))
            self._readEmbeddings(tsId)

    def _readEmbeddings(self, tsId):
        """Check this run's .temb (+ .tumap) as PickyMate will, and keep what the outputs need."""
        args = [self._getEmbFile(tsId, '.temb'), self._getExtraPath(f'{tsId}.json')]
        if os.path.exists(self._getEmbFile(tsId, '.tumap')):
            args.append(self._getEmbFile(tsId, '.tumap'))
        self.runJob(Plugin.getProgram('python'), ' '.join([READ_TEMB] + args),
                    env=Plugin.getEnviron())

    def createOutputStep(self):
        tomos = {t.getTsId(): t.clone() for t in self._getTomograms()}
        inCoords = self.inputCoordinates.get()

        coords = SetOfCoordinates3D.create(self._getPath())
        if inCoords is not None:
            coords.copyInfo(inCoords)  # its own precedents: positions are stored relative to them
        else:
            coords.setPrecedents(self.inputTomograms)
            coords.setSamplingRate(self.inputTomograms.get().getSamplingRate())
            coords.setBoxSize(self.boxSize.get())

        embeddings = SetOfTomoEmbeddings.create(self._getPath())
        embeddings._method.set('tomotwin')

        for tsId in self._getTsIds():
            with open(self._getExtraPath(f'{tsId}.json')) as f:
                info = json.load(f)
            embXyz = np.array(info['xyz'])
            embeddings._dimensions.set(info['dimensions'])

            if inCoords is not None:
                tsCoords = tsCoordinates(inCoords, tomos[tsId])
                checkSameRows(tsId, embXyz,
                              [c.getPosition(BOTTOM_LEFT_CORNER) for c in tsCoords])
            else:
                # shape: (z, y, x) of the tomogram TomoTwin saw, when recorded; dim: None if unreadable
                shape, dim = info['shape_zyx'], tomos[tsId].getDim()
                if shape and dim and tuple(shape[::-1]) != dim:
                    raise ValueError(f"{tsId}: the .temb was computed on a tomogram of {tuple(shape[::-1])} "
                                     f"voxels (x, y, z), but the input one has {dim}. "
                                     f"Choose the tomograms TomoTwin embedded (e.g. the same binning).")
                tsCoords = []
                for x, y, z in embXyz:
                    c = Coordinate3D()
                    c.setVolume(tomos[tsId])
                    c.setPosition(x, y, z, BOTTOM_LEFT_CORNER)  # PickyMate's 0-based data[z, y, x]
                    tsCoords.append(c)

            for row, c in enumerate(tsCoords):
                setattr(c, EMBEDDING_ROW, Integer(row))
                coords.append(c)

            tumap = self._getEmbFile(tsId, '.tumap')
            embeddings.append(TomoEmbeddings(tsId=tsId, fileName=self._getEmbFile(tsId, '.temb'),
                                             umapFileName=tumap if os.path.exists(tumap) else None,
                                             count=len(embXyz)))

        self._defineOutputs(**{OUTPUT_COORDINATES: coords})
        embeddings._coordinates.set(self)  # protocol + extended, so the link survives reloading
        embeddings._coordinates.setExtended(OUTPUT_COORDINATES)
        self._defineOutputs(**{OUTPUT_EMBEDDINGS: embeddings})
        for source in self._getSources():
            self._defineSourceRelation(source, coords)
            self._defineSourceRelation(source, embeddings)

    # --------------------------- INFO ----------------------------------------
    def _validate(self):
        errors = []
        folder = self.embeddingsDir.get()
        if not folder or not os.path.isdir(folder):
            return [f'Embeddings folder not found: {folder}']
        missing = [tsId for tsId in self._getTsIds() if not os.path.exists(self._getInputFiles(tsId)[0])]
        if missing:
            errors.append(f'No .temb in {folder} for: {", ".join(missing)}')
        inCoords = self.inputCoordinates.get()
        if inCoords is not None:
            extra = set(inCoords.getUniqueValues(Coordinate3D.TOMO_ID_ATTR)) - set(self._getTsIds())
            if extra:
                errors.append(f'Coordinates belong to tomograms not in the input: {", ".join(sorted(extra))}')
        return errors

    def _summary(self):
        if not self.hasAttribute(OUTPUT_EMBEDDINGS):
            return ['Output not ready yet.']
        emb = getattr(self, OUTPUT_EMBEDDINGS)
        return [f'{emb.getSize()} tomograms, {getattr(self, OUTPUT_COORDINATES).getSize()} '
                f'particles, TomoTwin {emb.getDimensions()}-d embeddings.']

    # --------------------------- UTILS ---------------------------------------
    def _getTomograms(self):
        return self.inputTomograms.get()

    def _getTsIds(self):
        return [t.getTsId() for t in self._getTomograms()]

    def _getSources(self):
        return [self.inputTomograms] + ([self.inputCoordinates] if self.inputCoordinates.get() is not None else [])

    def _getInputFiles(self, tsId):
        base = os.path.join(self.embeddingsDir.get(), tsId)
        return base + '.temb', base + '.tumap'

    def _getEmbFile(self, tsId, ext):
        return self._getExtraPath('tomotwin', tsId + ext)
