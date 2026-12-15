"""Identify and style individual elements in the local OPALX Live lattice extract."""
from collections import Counter
import json
import math
from pathlib import Path
import re

from paraview import simple as pv
from vtkmodules.vtkCommonColor import vtkColorSeries
from vtkmodules.vtkCommonDataModel import vtkCompositeDataSet, vtkPlane


def rgb(value):
    if isinstance(value, str) and re.fullmatch(r"#[0-9a-fA-F]{6}", value):
        return [int(value[i:i + 2], 16) / 255 for i in (1, 3, 5)]
    return None


def preset_colours(model):
    """Read the optional ParaView categorical preset written by the OPALX converter."""
    if not model:
        return {}
    path = Path(model)
    try:
        preset = json.loads(path.with_name(path.stem + "_Colors.json").read_text())[0]
        result = {}
        for i, name in enumerate(preset["Annotations"][::2]):
            values = preset["IndexedColors"][3*i:3*i+3]
            if isinstance(name, str) and len(values) == 3 and all(math.isfinite(v) and 0 <= v <= 1 for v in values):
                result[name] = "#" + "".join(f"{round(255*v):02x}" for v in values)
        return result
    except (OSError, ValueError, IndexError, KeyError, TypeError):
        return {}


GEOMETRY_STYLES = ("Surface", "Wireframe", "Hidden")


def geometry_leaves(source):
    data = source.GetClientSideObject().GetOutputDataObject(0)
    if data and data.IsA("vtkCompositeDataSet"):
        it = data.NewIterator()
        it.InitTraversal()
        while not it.IsDoneWithTraversal():
            index = it.GetCurrentFlatIndex()
            yield it.GetCurrentDataObject(), index, f"//*[@cid='{index}']", it.GetCurrentMetaData()
            it.GoToNextItem()
    elif data:
        yield data, 0, "/", None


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
        if leaf and leaf.GetNumberOfPoints():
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


def field_string(leaf, name):
    array = leaf.GetFieldData().GetAbstractArray(name)
    if array and array.IsA("vtkStringArray") and array.GetNumberOfValues():
        return array.GetValue(0)
    return ""


def geometry_elements(source):
    """Read the metadata and composite index of each leaf once per lattice extract."""
    elements = []

    for leaf, index, selector, meta in geometry_leaves(source):
        block_name = meta.Get(vtkCompositeDataSet.NAME()) if meta else None
        name = field_string(leaf, "element_name") or block_name or f"Block {index}"
        elements.append(dict(key=f"{index}:{name}", name=name, type=field_string(leaf, "element_type"),
                             selector=selector))

    counts = Counter(item["name"] for item in elements)
    occurrence = Counter()
    for item in elements:
        name = item["name"]
        occurrence[name] += 1
        item["label"] = f"{name} [{occurrence[name]}]" if counts[name] > 1 else name
    return elements


def element_colours(elements, defaults):
    types = {item["type"] for item in elements if item["type"]}
    palette = vtkColorSeries()
    palette.SetColorScheme(vtkColorSeries.BREWER_QUALITATIVE_SET3)
    colours = {}
    for i, name in enumerate(sorted(types)):
        fallback = palette.GetColorRepeating(i)
        colours[name] = defaults.get(name) or "#" + "".join(f"{v:02x}" for v in fallback)
    return colours


def block_styles(elements, opacity, type_colours, hidden_types, hidden_elements,
                 type_opacities, element_opacities, element_colours):
    """Resolve the three scopes once for both panes. ParaView expects absolute block opacities."""
    selectors, opacities, colours = [], [], []
    shown_types, individual = {}, []
    for item in elements:
        key, kind, selector = item["key"], item["type"], item["selector"]
        if kind in hidden_types or key in hidden_elements:
            continue
        selectors.append(selector)
        alpha = element_opacities.get(key, type_opacities.get(kind, opacity))
        if alpha != opacity:
            opacities.extend((selector, str(alpha)))
        if key in element_colours:
            value = element_colours[key]
            colours.extend([selector, *map(str, rgb(value))])
            if alpha > 0:
                individual.append((key, item["label"], value))
        elif alpha > 0:
            shown_types[kind] = type_colours.get(kind, "#b8c7d9")

    # Type names are the FIELD values used by the categorical lookup table. Each
    # explicit block colour gets its own labelled swatch, including repeated placements.
    entries = [(kind, kind or "Unspecified type", shown_types[kind]) for kind in sorted(shown_types)]
    for key, label, value in individual:
        category = "@" + key
        while category in type_colours:
            category = "@" + category
        entries.append((category, label, value))
    props = dict(BlockSelectors=["/"] if len(selectors) == len(elements) else selectors,
                 BlockOpacities=opacities, BlockColors=colours)
    return props, entries


def geometry_legend(view):
    return pv.GetScalarBar(pv.GetColorTransferFunction("OPALXBeamlineElementType"), view)


def set_geometry_display(display, props, typed, opacity, representation):
    display.Set(Opacity=opacity, Representation=representation, **props)
    if typed:
        display.ColorArrayName = ["FIELD", "element_type"]
        display.LookupTable = pv.GetColorTransferFunction("OPALXBeamlineElementType")
    else:
        display.ColorArrayName = ["POINTS", ""]
        display.DiffuseColor = [.72, .78, .85]


def set_geometry_legend(view, entries, visible):
    lut = pv.GetColorTransferFunction("OPALXBeamlineElementType")
    if entries:
        lut.Set(InterpretValuesAsCategories=1, AnnotationsInitialized=1,
                Annotations=[text for category, label, _ in entries for text in (category, label)],
                IndexedColors=[v for _, _, value in entries for v in rgb(value)],
                IndexedOpacities=[1.] * len(entries), NanColor=[.72, .78, .85])
    bar = geometry_legend(view)
    show = bool(visible and entries)
    bar.Set(Title="Beamline elements", ComponentTitle="", WindowLocation="Upper Left Corner",
            HorizontalTitle=1, TitleFontSize=13, LabelFontSize=12, ScalarBarThickness=12,
            ScalarBarLength=min(.75, max(.12, .04 * len(entries))), DrawNanAnnotation=0,
            Visibility=show, Enabled=show)
