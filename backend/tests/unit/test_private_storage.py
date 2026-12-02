import os
from pathlib import Path
from stat import S_IMODE

import pytest

from app.infrastructure.storage.local_storage import write_private_file


def test_private_file_is_created_with_owner_only_mode(tmp_path, monkeypatch):
    open_file = os.open
    created = []

    def observe_open(path, flags, mode=0o777, **kwargs):
        if Path(path).name.startswith(".upload-") and flags & os.O_CREAT:
            created.append((flags & os.O_EXCL != 0, mode))
        return open_file(path, flags, mode, **kwargs)

    monkeypatch.setattr(os, "open", observe_open)
    target = tmp_path / "private" / "content"
    write_private_file(target, b"synthetic document")

    assert created == [(True, 0o600)]
    assert target.read_bytes() == b"synthetic document"
    assert list(target.parent.iterdir()) == [target]
    if os.name == "posix":
        assert S_IMODE(target.stat().st_mode) & 0o077 == 0


def test_private_file_failed_replace_preserves_previous_file(tmp_path, monkeypatch):
    target = tmp_path / "content"
    write_private_file(target, b"original")

    def cannot_replace(*_):
        raise OSError("synthetic replace failure")

    monkeypatch.setattr(os, "replace", cannot_replace)
    with pytest.raises(OSError, match="synthetic replace failure"):
        write_private_file(target, b"replacement")

    assert target.read_bytes() == b"original"
    assert list(tmp_path.iterdir()) == [target]
