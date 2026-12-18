import math
from vtkmodules.vtkCommonDataModel import vtkPlane
from opalx_viz.rendering.geometry import field_string, geometry_leaves

def passage_position(bunch_bounds):
    """Position of the passage plane along the selected bunch's forward axis, in metres."""
    if not bunch_bounds:
        return None
    low, high = bunch_bounds[4:6]
    if low > high or not math.isfinite(low + high):
        return None
    return .5 * (low + high)


def element_passage(source, z):
    """Return elements whose near and far faces respectively have crossed the plane."""
    entered, cleared = set(), set()
    for leaf, _, selector, _ in geometry_leaves(source):
        if leaf and leaf.GetNumberOfPoints() and field_string(leaf, "display_part") != "face":
            low, high = leaf.GetBounds()[4:6]
            if low <= high and low <= z:
                entered.add(selector)
                if high <= z:
                    cleared.add(selector)
    return entered, cleared


class PassagePlanes:
    """Clip only the lattice actors in the local trame renderer, including interactive LOD."""
    def __init__(self):
        self.ahead = vtkPlane()
        self.ahead.SetNormal(0, 0, 1)
        self.behind = vtkPlane()
        self.behind.SetNormal(0, 0, -1)
        self.bindings = {}
        self.z = None

    def move(self, z):
        if self.z != z:
            self.z = z
            if z is not None:
                self.ahead.SetOrigin(0, 0, z)
                self.behind.SetOrigin(0, 0, z)

    def attach(self, display, plane):
        actor = display.GetClientSideObject().GetActiveRepresentation().GetActor()
        for mapper in (actor.GetMapper(), actor.GetLODMapper()):
            if mapper and mapper not in self.bindings:
                mapper.AddClippingPlane(plane)
                self.bindings[mapper] = plane

    def detach(self):
        for mapper, plane in self.bindings.items():
            mapper.RemoveClippingPlane(plane)
        self.bindings.clear()
