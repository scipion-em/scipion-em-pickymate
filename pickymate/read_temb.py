"""Runs in PickyMate's env, never imported by Scipion (whose python has no pandas
to unpickle a .temb).

    python read_temb.py TEMB OUT_JSON [TUMAP]

Writes {"xyz": [[x, y, z], ...], "dimensions": D, "shape_zyx": [...] or null}
and, like PickyMate on import, fails if the .tumap's rows or own coordinates
disagree with the .temb.
"""
import json
import sys

import numpy as np
from pickymate import embeddings_io  # PickyMate's package, from its own env


def main(temb, outJson, tumap=None):
    emb = embeddings_io.load_tomotwin_embeddings(temb)
    xyz = emb["coords_xyz"]
    if tumap:
        umap = embeddings_io.load_umap("tomotwin", tumap)
        if len(umap["umap_xy"]) != len(xyz):
            sys.exit(f"{tumap} has {len(umap['umap_xy'])} rows, but {temb} has {len(xyz)}.")
        if not np.allclose(umap["coords_xyz"], xyz, atol=1.0):
            sys.exit(f"{tumap}'s coordinates don't match {temb}'s, row for row.")
    with open(outJson, "w") as f:
        json.dump({"xyz": xyz.tolist(),
                   "dimensions": int(emb["embeddings"].shape[1]),
                   "shape_zyx": emb["volume_shape_zyx"]}, f)


if __name__ == "__main__":
    main(*sys.argv[1:])
