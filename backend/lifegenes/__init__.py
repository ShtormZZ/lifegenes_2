"""LifeGenes web port."""
import hashlib
import os
import shutil
from pathlib import Path


def _setup_numba_cache():
    """Key the Numba cache by a hash of all package sources.

    Numba's `cache=True` only notices changes to the file that defines a function, not to
    the functions it calls, so e.g. simulation._iterate would keep running a stale
    Iteration after life.py changes. A per-source-hash cache directory avoids that.
    Must run before numba is imported; an explicit NUMBA_CACHE_DIR wins.
    """
    if "NUMBA_CACHE_DIR" in os.environ:
        return
    pkg = Path(__file__).resolve().parent
    digest = hashlib.sha1()
    for src in sorted(pkg.glob("*.py")):
        digest.update(src.name.encode())
        digest.update(src.read_bytes())
    root = pkg.parent / ".numba_cache"
    current = root / digest.hexdigest()[:16]
    if root.is_dir():
        for old in root.iterdir():
            if old != current:
                shutil.rmtree(old, ignore_errors=True)
    os.environ["NUMBA_CACHE_DIR"] = str(current)


_setup_numba_cache()

# The version lives in a text file, not here: the Numba cache is keyed by the *.py
# sources, so a version bump does not recompile the simulation. History: Changelog.md.
__version__ = (Path(__file__).resolve().parent / "VERSION").read_text(encoding="utf-8").strip()
