import math
from paraview import simple as pv
from .colours import colour_limits, style_colours

FIELD_MODES = ("Slice", "X and Y slices", "Volume", "Vector arrows")


def field_filters(source, name, mode):
    """Use the same slices and sampled arrows for PNGs, desktop extracts and trame."""
    if mode == "Vector arrows":
        glyph = pv.Glyph(Input=source, GlyphType="Arrow")
        glyph.OrientationArray = ["POINTS", name]
        glyph.ScaleArray = ["POINTS", name]
        glyph.VectorScaleMode = "Scale by Magnitude"
        glyph.GlyphMode = "Uniform Spatial Distribution (Bounds Based)"
        glyph.MaximumNumberOfSamplePoints = 350
        return [glyph]
    if mode == "X and Y slices":
        planes = [pv.Slice(Input=source) for _ in range(2)]
        # One output gives both planes a common colour scale and a single Live extract.
        return [*planes, pv.AppendDatasets(Input=planes)]
    return [pv.Slice(Input=source)]


def position_field(filters, mode, bounds, axis, fraction, array):
    if mode == "Vector arrows":
        peak = array.GetRange(-1)[1]
        span = max(bounds[i+1] - bounds[i] for i in (0, 2, 4))
        filters[-1].ScaleFactor = .1 * span / peak if math.isfinite(peak) and peak > 0 else 0.
        return
    axes = "XY" if mode == "X and Y slices" else axis
    if mode == "X and Y slices":
        fraction = .5  # The interactive position slider only controls a single slice.
    for plane, normal in zip(filters, axes):
        index = "XYZ".index(normal)
        origin = [(bounds[i]+bounds[i+1])/2 for i in (0, 2, 4)]
        origin[index] = bounds[2*index] + fraction*(bounds[2*index+1] - bounds[2*index])
        plane.SliceType.Normal = [int(i == index) for i in range(3)]
        plane.SliceType.Origin = origin


class FieldRendering:
    """Own only the active field filters. The input belongs to the current bunch."""
    def __init__(self, view):
        self.view = view
        self.key = None
        self.filters = []
        self.display = None
        self.colour_key = None
        self.style_key = None

    def clear(self):
        if self.display is not None:
            # This display uses separate colour/opacity maps. Recreating modes must not accrue legends.
            lut = self.display.LookupTable
            opacity = getattr(lut, "ScalarOpacityFunction", None)
            self.display.SetScalarBarVisibility(self.view, False)
            if lut:
                pv.Delete(pv.GetScalarBar(lut, self.view))
            pv.Delete(self.display)
            if lut:
                pv.Delete(lut)
            if opacity:
                pv.Delete(opacity)
        for item in reversed(self.filters):
            pv.Delete(item)
        self.filters.clear()
        self.display = self.key = self.colour_key = self.style_key = None

    def hide(self):
        if self.display is not None:
            self.display.SetScalarBarVisibility(self.view, False)
            self.display.Visibility = 0

    def update(self, source, name, mode, component, axis, fraction, palette, limits, opacity):
        bounds = source.GetDataInformation().GetBounds()
        vector = name == "E_self"
        arrays = source.PointData if vector else source.CellData
        array = arrays[name] if name in arrays.keys() else None
        if array is None or not all(math.isfinite(v) for v in bounds) or any(
                bounds[i] >= bounds[i+1] for i in (0, 2, 4)):
            self.hide()
            return
        component_index = "XYZ".index(component) if vector and component in ("X","Y","Z") else -1
        data_range = array.GetRange(component_index if vector else 0)
        key = (source.GetGlobalID(), mode)
        if key != self.key:
            self.clear()
            if mode != "Volume":
                self.filters = field_filters(source, name, mode)
            elif vector:
                # A scalar image gives volume colours and opacity the same physical component.
                scalar = pv.Calculator(Input=source)
                scalar.ResultArrayName = "Electric field component"
                image = pv.ResampleToImage(Input=scalar)
                image.SamplingDimensions = [48, 48, 48]
                self.filters.extend((scalar, image))
            else:
                self.filters.append(pv.CellDatatoPointData(Input=source))
            self.key = key
        output = self.filters[-1]
        colour = ("POINTS", name, str(component_index) if component_index >= 0 else "Magnitude") if vector else ("CELLS", name)
        scale = max(bounds[i+1] - bounds[i] for i in (0, 2, 4))
        if mode != "Volume":
            position_field(self.filters, mode, bounds, axis, fraction, array)
        elif vector:
            self.filters[0].Function = "mag(E_self)" if component_index < 0 else f"E_self_{component}"
            colour = ("POINTS", self.filters[0].ResultArrayName)
        else:
            colour = ("POINTS", name)
        output.UpdatePipeline()
        if self.display is None:
            self.display = pv.Show(output, self.view)
            self.display.Representation = "Volume" if mode == "Volume" else "Surface"
        self.display.Visibility = 1
        if (colour, component) != self.colour_key:
            pv.ColorBy(self.display, colour, separate=True)
            self.colour_key = (colour, component)
            self.style_key = None
        colour_range = limits or data_range
        style = (palette, *colour_range, opacity if mode == "Volume" else None)
        if self.style_key != style:
            style_colours(self.display, palette, colour_range, style[-1],
                          change_palette=self.style_key is None or self.style_key[0] != palette,
                          vector_index=component_index if vector and mode != "Volume" else None)
            self.style_key = style
        if mode == "Volume":
            self.display.ScalarOpacityUnitDistance = scale / 24
        bar = pv.GetScalarBar(self.display.LookupTable, self.view)
        bar.Title = "Self electric field" if vector else "Binned charge density"
        bar.ComponentTitle = f"{component} (V/m)" if vector else "(C/m³)"
        self.display.SetScalarBarVisibility(self.view, True)
