import math

PALETTES = ("Cool to Warm", "Viridis", "Inferno", "Plasma", "Grayscale", "Black-Body Radiation")
def colour_limits(low, high):
    try:
        low, high = float(low), float(high)
    except (ValueError, TypeError):
        return None
    return (low, high) if math.isfinite(low) and math.isfinite(high) and low < high else None


def style_colours(display, palette, limits, opacity=None, *, change_palette=True, vector_index=None):
    lut = display.LookupTable
    if not lut or not all(math.isfinite(v) for v in limits):
        return
    low, high = limits
    if low == high:
        padding = max(abs(low) * 1e-6, 1e-12)
        low, high = low-padding, high+padding
    if change_palette:
        lut.ApplyPreset(palette, True)
    if vector_index is not None:
        lut.VectorMode = "Magnitude" if vector_index < 0 else "Component"
        if vector_index >= 0:
            lut.VectorComponent = vector_index
    lut.AutomaticRescaleRangeMode = "Never"
    lut.RescaleTransferFunction(low, high)
    if opacity is not None:
        # Empty space (zero density or field) should stay transparent for either charge sign.
        pwf = display.ScalarOpacityFunction
        points = [low, opacity if abs(low) > abs(high) or low < 0 < high else 0., .5, 0.]
        if low < 0 < high:
            points += [0., 0., .5, 0.]
        points += [high, opacity if abs(high) >= abs(low) or low < 0 < high else 0., .5, 0.]
        pwf.Points = points
