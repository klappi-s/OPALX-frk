"""One layout per image sequence. Global cycles survive a restart."""
from paraview import simple as pv


class ImageSequence:
    def __init__(self, layout, root, name, interval, resolution, named):
        self.layout = layout
        self.interval = interval
        self.resolution = resolution
        self.directory = root / name if named else root
        self.directory.mkdir(parents=True, exist_ok=True)
        self.name = name

    def due(self, cycle):
        return cycle % self.interval == 0

    def save(self, cycle):
        path = self.directory / f"{self.name}_{cycle:06d}.png"
        pv.SaveScreenshot(str(path), self.layout, ImageResolution=self.resolution, SeparatorWidth=0)
