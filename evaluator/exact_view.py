"""Stable, hash-checked Claude evidence views for identical request retries."""

import shutil
import tempfile
from pathlib import Path

from .errors import ContractError
from .hashing import sha256_file


class ExactViewDirectory:
    def __init__(self, request, prefix):
        self.temporary = None
        if request.get("exact_view_directory"):
            self.name = request["exact_view_directory"]
            Path(self.name).mkdir(parents=True, exist_ok=True)
        else:
            self.temporary = tempfile.TemporaryDirectory(prefix=prefix)
            self.name = self.temporary.name

    def cleanup(self):
        if self.temporary:
            self.temporary.cleanup()

    def __enter__(self):
        return self.name

    def __exit__(self, *args):
        self.cleanup()


def copy_evidence(source, target):
    target.parent.mkdir(parents=True, exist_ok=True)
    if target.exists() or target.is_symlink():
        if target.is_symlink() or sha256_file(target) != sha256_file(source):
            raise ContractError("exact view hash drift")
    else:
        shutil.copyfile(source, target)
        target.chmod(0o444)
