import importlib

import pytest

import labpipe

SUBPACKAGES = ["synth", "pipeline", "analysis", "report", "ml"]


def test_version():
    assert labpipe.__version__


@pytest.mark.parametrize("name", SUBPACKAGES)
def test_subpackage_imports(name):
    importlib.import_module(f"labpipe.{name}")
