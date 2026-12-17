"""Index complete diagnostic CSV rows per bunch and serve plot samples on demand."""
from array import array
from collections import defaultdict
import math


class BeamHistory:
    PAGE_SIZE = 2048

    def __init__(self, path):
        self.path = path
        self.stream = None
        self.columns = []
        self.offsets = defaultdict(lambda: array("Q"))

    def read(self):
        if self.stream is None:
            if not self.path.is_file():
                return False
            self.stream = self.path.open("rb")
        changed = False
        for _ in range(1024):
            position = self.stream.tell()
            line = self.stream.readline()
            if not line.endswith(b"\n"):
                self.stream.seek(position)
                break
            cells = line.rstrip(b"\r\n").split(b",")
            if not self.columns:
                if cells[:4] != [b"step", b"bunch", b"t", b"s"]:
                    raise ValueError("Unexpected OPALX diagnostic columns")
                self.columns = [cell.decode("ascii") for cell in cells]
                changed = True
            elif len(cells) == len(self.columns):
                self.offsets[cells[1].decode("ascii")].append(position)
                changed = True
        return changed

    def count(self, bunch):
        return len(self.offsets.get(bunch, ()))

    def page(self, bunch, observable, axis, start, stop):
        if (observable not in self.columns[4:] or axis not in ("step", "t", "s")
                or not isinstance(start, int) or not isinstance(stop, int) or start < 0):
            return []
        offsets = self.offsets.get(bunch, ())
        stop = min(stop, len(offsets), start + self.PAGE_SIZE)
        if start >= stop:
            return []
        x, y = self.columns.index(axis), self.columns.index(observable)
        samples = []
        # Polling and requests run on the same event loop. Restore the poll position,
        # including when the tracker has only written part of its next row.
        resume = self.stream.tell()
        try:
            for index in range(start, stop):
                self.stream.seek(offsets[index])
                cells = self.stream.readline().split(b",")
                a, b = float(cells[x]), float(cells[y])
                samples.append([a if math.isfinite(a) else None, b if math.isfinite(b) else None])
        finally:
            self.stream.seek(resume)
        return samples
