from pathlib import Path

import pytest

from manufacturing_vision_studio.e1.historical_checkout import prepare_checkout


@pytest.fixture(scope="session")
def frozen_e1_checkout(tmp_path_factory: pytest.TempPathFactory) -> Path:
    checkout = tmp_path_factory.mktemp("frozen-e1") / "source"
    prepare_checkout(checkout)
    return checkout
