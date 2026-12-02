"""Name -> detector factory, for the harness and the real-LED test."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "pipeline"))
import core  # noqa: E402


def get(name, hz=1.0, work=None, w=None, **kw):
    w = core.W_LUMA if w is None else w
    if name == "ols_z":
        import baseline
        return baseline.ols(w=w, hz=hz)
    if name == "ols_margin":
        import baseline
        return baseline.ols(w=w, hz=hz, margin=True)
    if name.startswith("gls"):
        import numpy as np
        import stat_detector
        if work is not None and "Hs" not in kw:
            kw["Hs"] = np.load(Path(work) / "homographies.npy")
        return stat_detector.from_name(name, w=w, hz=hz, **kw)
    if name.startswith("learned"):
        import learned
        return learned.from_name(name, w=w, hz=hz, work=work, **kw)
    raise KeyError(name)
