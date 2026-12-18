"""Identify and style individual elements in the local OPALX Live lattice extract."""
from collections import Counter
import json
import math
from pathlib import Path
import re

from paraview import simple as pv
from vtkmodules.vtkCommonColor import vtkColorSeries
from vtkmodules.vtkCommonDataModel import vtkCompositeDataSet
from vtkmodules.vtkParallelCore import vtkMultiProcessController
from vtkmodules.vtkIOXML import vtkXMLMultiBlockDataReader

BACKGROUND = [11/255, 20/255, 33/255]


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


def geometry_leaves(source, model=None):
    controller = vtkMultiProcessController.GetGlobalController()
    if model and controller and controller.GetNumberOfProcesses() > 1:
        # Distributed readers split the leaves across ranks. Resolve the same
        # block selectors on every rank once, before the first PNG.
        reader = vtkXMLMultiBlockDataReader()
        reader.SetFileName(str(model))
        reader.Update()
        data = reader.GetOutput()
    else:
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


def field_string(leaf, name):
    array = leaf.GetFieldData().GetAbstractArray(name)
    if array and array.IsA("vtkStringArray") and array.GetNumberOfValues():
        return array.GetValue(0)
    return ""


def geometry_elements(source, model=None):
    """Read the metadata and composite index of each leaf once per lattice extract."""
    elements = []
    faces = {}
    for leaf, index, selector, meta in geometry_leaves(source, model):
        block_name = meta.Get(vtkCompositeDataSet.NAME()) if meta else None
        name = field_string(leaf, "element_name") or block_name or f"Block {index}"
        key = field_string(leaf, "placement_id") or f"{index}:{name}"
        part = field_string(leaf, "display_part")
        if part == "face":
            faces[key] = selector
            continue
        elements.append(dict(key=key, name=name, type=field_string(leaf, "element_type"), selector=selector))
        if part == "outline":
            elements[-1]["outline"] = True
            if coil := field_string(leaf, "coil_group"):
                elements[-1]["coil"] = coil
        if shape := field_string(leaf, "display_shape"):
            elements[-1]["shape"] = shape

    counts = Counter(item["name"] for item in elements)
    occurrence = Counter()
    for item in elements:
        if item["key"] in faces:
            item["face"] = faces[item["key"]]
        name = item["name"]
        occurrence[name] += 1
        item["label"] = f"{name} [{occurrence[name]}]" if counts[name] > 1 else name
        if "shape" in item:
            item["label"] += f" ({item['shape']})"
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
                 type_opacities, element_opacities, element_colours, representation="Surface"):
    """Resolve the three scopes once for both panes. ParaView expects absolute block opacities."""
    selectors, opacities, colours = [], [], []
    shown_types, individual = {}, []
    coils = set()
    overlaps = Counter()
    total = len(elements) + sum("face" in item for item in elements)
    for item in elements:
        key, kind, selector = item["key"], item["type"], item["selector"]
        if kind in hidden_types or key in hidden_elements:
            continue
        alpha = element_opacities.get(key, type_opacities.get(kind, opacity))
        if "coil" in item and key not in element_colours:
            coil = item["coil"], alpha
            if coil in coils:
                overlaps[kind] += 1
                continue
            coils.add(coil)
        # Keep fine contours legible over faint faces, fading both to zero.
        line_alpha = 1 - (1 - alpha)**11 if item.get("outline") else alpha
        parts = [(selector, line_alpha)]
        if "face" in item and representation != "Wireframe":
            parts.append((item["face"], alpha))
        for block, part_alpha in parts:
            selectors.append(block)
            if part_alpha != opacity:
                opacities.extend((block, str(part_alpha)))
            if key in element_colours:
                colours.extend([block, *map(str, rgb(element_colours[key]))])
        if key in element_colours:
            value = element_colours[key]
            if alpha > 0:
                individual.append((key, item["label"], value))
        elif alpha > 0:
            shown_types[kind] = type_colours.get(kind, "#b8c7d9")

    # Type names are the FIELD values used by the categorical lookup table. Each
    # explicit block colour gets its own labelled swatch, including repeated placements.
    entries = []
    for kind in sorted(shown_types):
        label = kind or "Unspecified type"
        if overlaps[kind]:
            count = sum(item["type"] == kind and item["key"] not in hidden_elements
                        and item["key"] not in element_colours for item in elements)
            label += f" ×{count}"
        entries.append((kind, label, shown_types[kind]))
    for key, label, value in individual:
        category = "@" + key
        while category in type_colours:
            category = "@" + category
        entries.append((category, label, value))
    props = dict(BlockSelectors=["/"] if len(selectors) == total else selectors,
                 BlockOpacities=opacities, BlockColors=colours)
    return props, entries


def geometry_legend(view):
    return pv.GetScalarBar(pv.GetColorTransferFunction("OPALXBeamlineElementType"), view)


def set_geometry_display(display, props, typed, opacity, representation):
    display.Set(Opacity=opacity, Representation=representation, **props)
    display.LineWidth = 1.5
    if "Lighting" in display.ListProperties():
        display.Lighting = 0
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
