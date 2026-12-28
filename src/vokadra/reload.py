"""Polling file watcher for vokadra --watch."""

from __future__ import annotations

from collections.abc import Iterable
from pathlib import Path


class FileWatcher:
    """Remember file stamps and report which watched files changed."""

    def __init__(self, paths: Iterable[Path] = ()) -> None:
        self.paths: set[Path] = set()
        self._stamps: dict[Path, tuple[int, int] | None] = {}
        for path in paths:
            self.watch(path)

    def watch(self, path: Path) -> None:
        path = Path(path)
        self.paths.add(path)
        self._stamps[path] = self._stamp(path)

    def changed(self) -> list[Path]:
        changed = []
        for path in sorted(self.paths):
            stamp = self._stamp(path)
            if stamp != self._stamps.get(path):
                changed.append(path)
                self._stamps[path] = stamp
        return changed

    @staticmethod
    def _stamp(path: Path) -> tuple[int, int] | None:
        try:
            stat = path.stat()
        except OSError:
            return None
        return (stat.st_mtime_ns, stat.st_size)
