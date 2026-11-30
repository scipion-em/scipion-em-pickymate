"""Runs in PickyMate's env, never imported by Scipion.

    python umap_temb.py TEMB TUMAP

A 2-D UMAP of a TomoTwin .temb with umap-learn (CPU), written as the .tumap
`tomotwin_tools.py umap` writes (X, Y, Z, umap_0, umap_1), for GPUs cuML can't
use. Same settings as PickyMate's own session map (pickymate/umap_worker.py).
"""
import sys

import numpy as np
import pandas as pd
import umap
from pickymate import embeddings_io  # PickyMate's package, from its own env


def main(temb, tumap):
    emb = embeddings_io.load_tomotwin_embeddings(temb)
    xy = umap.UMAP(n_neighbors=15, min_dist=0.1, low_memory=True).fit_transform(
        np.asarray(emb["embeddings"], dtype=np.float32))
    frame = pd.DataFrame(emb["coords_xyz"], columns=["X", "Y", "Z"])
    frame["umap_0"], frame["umap_1"] = xy[:, 0], xy[:, 1]
    frame.to_pickle(tumap)


if __name__ == "__main__":
    main(*sys.argv[1:])
