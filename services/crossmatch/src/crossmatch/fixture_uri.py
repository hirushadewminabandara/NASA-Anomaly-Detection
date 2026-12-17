"""Machine-independent display paths for ``astra-fixture://`` URIs.

The fixture adapter and the engine's ``_fixture_uri`` build a
``astra-fixture://<display>`` URI identifying the fixture file that
produced a query result. The display path used to fall back to the
ABSOLUTE fixture path whenever the file lived outside the crossmatch
package - and those URIs travel inside ``CrossMatchResult.to_dict()``,
so the integration harness's evidence payload (which hashes the full
crossmatch dict) carried the checkout root: a dev checkout
(``E:/AI PROJECT/NASA/...``) and a CI runner checkout
(``/home/runner/work/...``) produced different ``query_manifest_uri``
strings and therefore different pinned ``evidence_hash`` values (the
2026-12-17 CI fix; the integration determinism test caught it).

Resolution order (first hit wins):
1. relative to the crossmatch package root (crossmatch's own committed
   fixtures - unchanged display form),
2. relative to the REPO ROOT (fixtures owned by other packages - e.g.
   the integration harness repointing ``fixture_dir`` at
   ``services/integration/fixtures/...``): machine-independent,
3. absolute (last resort for genuinely external fixtures).
"""

from __future__ import annotations

from pathlib import Path

# src/crossmatch/fixture_uri.py -> crossmatch -> src -> services/crossmatch
_PACKAGE_ROOT = Path(__file__).resolve().parents[2]
# services/crossmatch -> services -> repo root
_REPO_ROOT = _PACKAGE_ROOT.parents[1]


def fixture_display_path(path: Path) -> str:
    """POSIX display path for a fixture file: package-relative, else
    repo-root-relative, else absolute."""
    for anchor in (_PACKAGE_ROOT, _REPO_ROOT):
        try:
            return path.relative_to(anchor).as_posix()
        except ValueError:
            continue
    return path.as_posix()