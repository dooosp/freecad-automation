"""Supply the reviewed input modules for synthetic study-guard repositories."""

import io
import tarfile
from functools import cache
from pathlib import Path

from manufacturing_vision_studio.e1.historical_checkout import PACKAGE, SOURCE_COMMIT, git


@cache
def original_sources() -> dict[str, bytes]:
    root = Path(git(PACKAGE, "rev-parse", "--show-toplevel").decode().strip())
    archive = git(root, "archive", SOURCE_COMMIT, "src/manufacturing_vision_studio")
    sources = {}
    with tarfile.open(fileobj=io.BytesIO(archive)) as tree:
        for member in tree:
            if member.isfile() and member.name.endswith(".py"):
                stream = tree.extractfile(member)
                assert stream is not None
                sources[member.name] = stream.read()
    return sources


def study_fixture_bytes(relative: str) -> bytes:
    # Exercise the integrated study implementation against its declared corpus.
    # The shared registry, evidence service and other CAD modules evolve independently.
    if relative.startswith("src/") and not Path(relative).name.startswith("study_"):
        return original_sources()[relative]
    return (PACKAGE / relative).read_bytes()
