"""Per-particle embeddings for tomography picks. Kept PickyMate-agnostic so it
can later move to scipion-em-tomo (see SPEC.md, "Data model")."""
from pwem.objects import EMObject, EMSet
from pyworkflow.object import Integer, Pointer, String


class TomoEmbeddings(EMObject):
    """One tomogram's embeddings file: row i belongs to the coordinate of this
    tsId whose _embeddingRow is i."""

    def __init__(self, tsId=None, fileName=None, umapFileName=None, count=None, **kwargs):
        EMObject.__init__(self, **kwargs)
        self._tsId = String(tsId)
        self._fileName = String(fileName)
        self._umapFileName = String(umapFileName)  # optional 2D projection
        self._count = Integer(count)

    def getTsId(self):
        return self._tsId.get()

    def getFileName(self):
        return self._fileName.get()

    def getUmapFileName(self):
        return self._umapFileName.get()

    def getCount(self):
        return self._count.get()


class SetOfTomoEmbeddings(EMSet):
    ITEM_TYPE = TomoEmbeddings

    def __init__(self, **kwargs):
        EMSet.__init__(self, **kwargs)
        self._method = String()  # 'tomotwin', later 'cryosiam', ...
        self._dimensions = Integer()
        self._coordinates = Pointer()  # SetOfCoordinates3D whose items carry _embeddingRow

    def getMethod(self):
        return self._method.get()

    def getDimensions(self):
        return self._dimensions.get()

    def getCoordinates(self):
        return self._coordinates.get()
