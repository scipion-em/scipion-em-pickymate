import os

import numpy as np
from pwem import Domain
import pyworkflow.protocol.params as params
import pyworkflow.utils as pwutils
from tomo.constants import BOTTOM_LEFT_CORNER
from tomo.objects import Coordinate3D, Tomogram

from .. import Plugin
from .protocol_import_embeddings import ProtPickyMateImportEmbeddings, tsCoordinates

UMAP_LEARN, UMAP_TOMOTWIN, UMAP_NONE = range(3)
UMAP_TEMB = os.path.join(os.path.dirname(os.path.dirname(__file__)), 'umap_temb.py')


def tomotwinPlugin():
    """scipion-em-tomotwin's Plugin, or None: only this protocol needs that plugin."""
    try:
        return Domain.getPluginModule('tomotwin').Plugin
    except KeyError:
        return None


class ProtPickyMateEmbedTomoTwin(ProtPickyMateImportEmbeddings):
    """Embed picked coordinates with TomoTwin (GPU): one embedding per pick, in the
    set's own order, plus an optional 2-D UMAP for PickyMate's per-tomogram map.
    Needs scipion-em-tomotwin with its binaries and model."""
    _label = 'embed picks (TomoTwin)'

    def _defineParams(self, form):
        form.addSection(label='Input')
        form.addHidden(params.GPU_LIST, params.StringParam, default='0', label='GPU id',
                       help='TomoTwin embeds on one GPU.')
        form.addParam('inputCoordinates', params.PointerParam, pointerClass='SetOfCoordinates3D',
                      label='Coordinates', important=True,
                      help='Picks to embed; the tomograms are the ones they were picked on.')
        form.addParam('batchSize', params.IntParam, default=128, label='Batch size',
                      help='Boxes per GPU batch (TomoTwin\'s default 128). Lower it if the GPU '
                           'runs out of memory: a 6 GB card needs 32.')
        form.addParam('umap', params.EnumParam, default=UMAP_LEARN, label='2-D map (UMAP)',
                      choices=['umap-learn (CPU)', 'TomoTwin (GPU)', 'none'],
                      help='The per-tomogram map PickyMate shows next to the tomogram.\n'
                           'umap-learn: runs anywhere, in PickyMate\'s env.\n'
                           'TomoTwin: tomotwin_tools.py umap, on the GPU with cuML, which '
                           'needs a Volta or newer GPU (compute capability 7.0).\n'
                           'none: PickyMate can still compute its session-wide map.\n'
                           'A tomogram with fewer than 4 picks gets no map: UMAP fails on so few points.')

    def _insertAllSteps(self):
        for tsId in self._getTsIds():
            self._insertFunctionStep(self.embedStep, tsId)
        self._insertFunctionStep(self.createOutputStep, needsGPU=False)

    # --------------------------- STEPS ---------------------------------------
    def embedStep(self, tsId):
        tomotwin = tomotwinPlugin()
        tomo = self._getTomograms()[{Tomogram.TS_ID_FIELD: tsId}]
        picks = self._getExtraPath('picks', f'{tsId}.txt')
        pwutils.makePath(os.path.dirname(picks))
        xyz = [c.getPosition(BOTTOM_LEFT_CORNER) for c in tsCoordinates(self.inputCoordinates.get(), tomo)]
        np.savetxt(picks, xyz, fmt='%g')

        outDir = self._getExtraPath('tomotwin')
        temb = self._getEmbFile(tsId, '.temb')  # the tool names it after the picks file
        self.runJob(tomotwin.getProgram('python', useQueue=self.useQueue()),
                    f"{Plugin.getHome('tools', 'tomotwin_embed_picks.py')} "
                    f"-m {tomotwin.getVar('TOMOTWIN_MODEL')} -v {tomo.getFileName()} "
                    f"-c {picks} -o {outDir} -b {self.batchSize.get()}",
                    env=tomotwin.getEnviron())
        pwutils.cleanPath(self._getEmbFile(tsId, '.tumap'))  # a map from an earlier attempt of this run
        # UMAP fails on so few points (umap-learn on 2, and on 3 before 0.6; cuML on 1 and 2)
        umap = self.umap.get() if len(xyz) >= 4 else UMAP_NONE
        if umap == UMAP_TOMOTWIN:
            self.runJob(tomotwin.getProgram('tomotwin_tools.py', useQueue=self.useQueue()),
                        f'umap -i {temb} -o {outDir}', env=tomotwin.getEnviron())
        elif umap == UMAP_LEARN:
            self.runJob(Plugin.getProgram('python'),
                        f"{UMAP_TEMB} {temb} {self._getEmbFile(tsId, '.tumap')}",
                        env=Plugin.getEnviron())
        self._readEmbeddings(tsId)

    # --------------------------- INFO ----------------------------------------
    def _validate(self):
        tomotwin = tomotwinPlugin()
        if tomotwin is None:
            return ['This protocol needs scipion-em-tomotwin: install it, with its '
                    'TomoTwin binaries and model.']
        model = tomotwin.getVar('TOMOTWIN_MODEL')
        if not os.path.exists(model):
            return [f'TomoTwin model not found: {model}. Install tomotwin_model with scipion3 installb.']
        return []

    # --------------------------- UTILS ---------------------------------------
    def _getTomograms(self):
        return self.inputCoordinates.get().getPrecedents()

    def _getTsIds(self):
        """Only the tomograms that have picks: the tool can't embed an empty list."""
        picked = set(self.inputCoordinates.get().getUniqueValues(Coordinate3D.TOMO_ID_ATTR))
        return [t.getTsId() for t in self._getTomograms() if t.getTsId() in picked]

    def _getSources(self):
        return [self.inputCoordinates]
