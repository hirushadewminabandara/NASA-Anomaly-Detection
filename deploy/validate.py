"""Validate every YAML file in deploy/** and .github/workflows/** (R10).

Multi-document manifests (the k8s Deployment+Service pairs) are parsed with
yaml.safe_load_all; single-document files with safe_load via the same call.
Runs fully offline; PyYAML is the only dependency.

Usage:
    python deploy/validate.py [repo_root]

Exit codes: 0 all files parse, 1 any failure.
"""

from __future__ import annotations

import sys
from pathlib import Path

import yaml


def main(argv: list[str]) -> int:
    root = (
        Path(argv[1]).resolve()
        if len(argv) > 1
        else Path(__file__).resolve().parent.parent
    )
    targets: list[Path] = []
    for base in (root / "deploy", root / ".github" / "workflows"):
        if not base.is_dir():
            print(f"MISSING {base}")
            return 1
        targets.extend(sorted(base.rglob("*.yml")))
        targets.extend(sorted(base.rglob("*.yaml")))
    # de-duplicate, keep order
    seen: set[Path] = set()
    files: list[Path] = []
    for t in targets:
        if t not in seen:
            seen.add(t)
            files.append(t)

    failures: list[str] = []
    total_docs = 0
    for path in files:
        rel = path.relative_to(root).as_posix()
        try:
            text = path.read_text(encoding="utf-8")
            docs = [d for d in yaml.safe_load_all(text) if d is not None]
            if not docs:
                failures.append(f"{rel}: no YAML documents found")
                print(f"FAIL {rel}: no YAML documents")
                continue
            total_docs += len(docs)
            kinds = [
                str(d.get("kind", "?")) for d in docs if isinstance(d, dict)
            ]
            suffix = f": {', '.join(kinds)}" if kinds else ""
            print(
                f"OK   {rel} ({len(docs)} document{'s' if len(docs) != 1 else ''}{suffix})"
            )
        except Exception as exc:  # validate.py reports, never crashes silently
            failures.append(f"{rel}: {exc}")
            print(f"FAIL {rel}: {exc}")

    print(f"\n{len(files)} files, {total_docs} documents, {len(failures)} failures")
    if failures:
        print("VALIDATION FAILED")
        return 1
    print("YAML VALIDATION CLEAR")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))