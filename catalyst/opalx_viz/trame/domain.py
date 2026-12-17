"""Render the owned IPPL region of each MPI rank as a box in the selected bunch frame."""
from paraview import simple as pv

DOMAIN_MODES = ("Off", "Whole domain", "All MPI ranks", "Single MPI rank")


class DomainOutlines:
    def __init__(self, regions):
        self.regions = regions
        self.filters = []
        self.outputs = {}
        self.displays = {}
        self.active = None
        self.selection = None

    def rank_count(self):
        self.regions.UpdatePipeline()
        owners = self.regions.CellData.GetArray("RankID")
        return int(owners.GetRange()[1]) + 1 if owners is not None and owners.GetNumberOfTuples() else 0

    def select(self, mode, rank, views):
        if mode != "Off" and mode not in self.outputs:
            if mode == "Whole domain":
                output = pv.Outline(Input=self.regions)
            elif mode == "All MPI ranks":
                # Disconnect adjacent cells so interfaces inside the global domain also have edges.
                separate = pv.Shrink(Input=self.regions, ShrinkFactor=1.)
                self.filters.append(separate)
                output = pv.ExtractEdges(Input=separate)
            else:
                self.selection = pv.Threshold(Input=self.regions, Scalars=["CELLS", "RankID"])
                self.filters.append(self.selection)
                output = pv.Outline(Input=self.selection)
            self.filters.append(output)
            self.outputs[mode] = output
        if mode == "Single MPI rank":
            self.selection.Set(LowerThreshold=rank, UpperThreshold=rank)
        self.active = self.outputs.get(mode)
        for (pane, source), display in self.displays.items():
            display.Visibility = source is self.active
        if self.active is not None:
            for view in views:
                self.show(view)

    def show(self, view):
        key = (view, self.active)
        if self.active is None or key in self.displays:
            return
        display = pv.Show(self.active, view)
        display.Set(ColorArrayName=["POINTS", ""], AmbientColor=[.2, .88, .95],
                    DiffuseColor=[.2, .88, .95], LineWidth=2., Pickable=0)
        self.displays[key] = display

    def close(self):
        for display in self.displays.values():
            pv.Delete(display)
        for source in reversed(self.filters):
            pv.Delete(source)
