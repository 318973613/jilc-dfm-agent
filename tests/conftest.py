"""Shared optional paths for tests that use locally installed board projects."""
import os
from pathlib import Path

import pytest


def _optional_directory(variable, default, label):
    path = Path(os.environ.get(variable, default)).expanduser()
    if not path.is_dir():
        pytest.skip(f"{label} directory is unavailable: {path} (set {variable} to its location)")
    return path


@pytest.fixture
def example_projects_dir():
    """Official EasyEDA examples; defaults to ~/LCEDA-Pro/example-projects."""
    return _optional_directory(
        "DFM_EXAMPLE_PROJECTS", "~/LCEDA-Pro/example-projects", "Official example projects"
    )


@pytest.fixture
def fieldtest_dir():
    """Optional fieldtest boards; defaults to /workspace/work/fieldtest."""
    return _optional_directory("DFM_FIELDTEST", "/workspace/work/fieldtest", "Fieldtest")


def example_project(directory, filename):
    """Return an installed example or skip with the missing path explained."""
    source = directory / filename
    if not source.is_file():
        pytest.skip(f"Official example is unavailable: {source} (set DFM_EXAMPLE_PROJECTS)")
    return source
