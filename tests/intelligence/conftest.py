import os
from pathlib import Path

import pytest


def pytest_collection_modifyitems(items):
    if not os.environ.get("SAARATHI_TEST_SFI"):
        for i in items:
            if Path(__file__).parent in i.path.parents:
                i.add_marker(pytest.mark.skip(reason="needs Docker: run tests/intelligence/run.sh"))
