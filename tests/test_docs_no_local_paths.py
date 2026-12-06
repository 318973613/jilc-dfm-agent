"""Keep public Markdown free of sandbox-specific absolute paths."""

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
LOCAL_PATHS = ("/workspace/", "/home/sandbox")


def test_public_docs_have_no_local_paths():
    paths = [ROOT / "README.md", ROOT / "CHANGELOG.md"]
    for directory in ("docs", "skill"):
        paths.extend(sorted((ROOT / directory).rglob("*.md")))

    failures = []
    for path in paths:
        for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
            for local_path in LOCAL_PATHS:
                if local_path in line:
                    failures.append(f"{path.relative_to(ROOT)}:{number}: {local_path}")

    assert not failures, "Sandbox paths in public documentation:\n" + "\n".join(failures)
