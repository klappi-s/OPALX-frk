"""Machine element labels and default colours exported alongside the VTM."""
import json


CATEGORY_COLORS = {
    'Solenoids': (1.0, 0.541, 0.0),
    'Drifts': (0.0, 0.0, 1.0),
    'Monitors': (0.55, 0.55, 0.55),
    'Quadrupoles': (1.0, 0.0, 0.0),
    'Multipoles': (0.537, 0.745, 0.525),
    'Bends': (1.0, 0.847, 0.0),
    'Collimators': (0.5, 0.5, 0.0),
    'Cavities': (1.0, 1.0, 0.0),
    'Other': (0.5, 0.5, 0.5),
}

# Cell-data ids written as 'category_id' so ParaView can color blocks by
# category.
CATEGORY_IDS = {
    'Solenoids': 0,
    'Drifts': 1,
    'Monitors': 2,
    'Quadrupoles': 3,
    'Multipoles': 4,
    'Bends': 5,
    'Collimators': 6,
    'Cavities': 7,
    'Other': 8,
}

# The same sRGB family palette is used in all three views and the top view.
FAMILIES = {
    "609FFF": "SBEND RBEND RBEND3D SCALINGFFAMAGNET VERTICALFFAMAGNET CYCLOTRONSECTOR",
    "43D6A6": "SOLENOID QUADRUPOLE MULTIPOLE MULTIPOLET CONSTANTFOCUSING",
    "FFA35C": "RFCAVITY CONSTANTEFIELDCAVITY TRAVELINGWAVE VARIABLE_RF_CAVITY",
    "59D9F5": "FIELDMAP LASER",
    "FF7579": "COLLIMATOR BOX",
    "FF42D0": "MARKER MONITOR PROBE",
    "9CAEC2": "DRIFT",
}
ETYPE_COLORS = {kind: tuple(value/255 for value in bytes.fromhex(colour))
                for colour, kinds in FAMILIES.items() for kind in kinds.split()}


_CATEGORIES = {
    'VERTICALFFAMAGNET': 'Bends',
    'CYCLOTRONSECTOR': 'Bends',
    'QUADRUPOLE': 'Quadrupoles',
    'MARKER': 'Monitors',
    'PROBE': 'Monitors',
    'SCALINGFFAMAGNET': 'Bends',
    'VARIABLE_RF_CAVITY': 'Cavities',
    'SOLENOID': 'Solenoids',
    'DRIFT': 'Drifts',
    'MONITOR': 'Monitors',
    'SBEND': 'Bends',
    'RBEND': 'Bends',
    'RBEND3D': 'Bends',
    'COLLIMATOR': 'Collimators',
    'BOX': 'Collimators',
    'RFCAVITY': 'Cavities',
    'TRAVELINGWAVE': 'Cavities',
    'CONSTANTEFIELDCAVITY': 'Cavities',
}


def category_of(element):
    """Return the visualization category for an element description."""
    etype = element['type']
    if etype in ('MULTIPOLE', 'MULTIPOLET'):
        if element.get('multipole_order') == 2:
            return 'Quadrupoles'
        return 'Multipoles'
    return _CATEGORIES.get(etype, 'Other')



def export_color_map(path, preset_name, types=None):
    """Write a ParaView color preset JSON for the given element types.

    Parameters
    ----------
    path : Path
        Output JSON path.
    preset_name : str
        Name shown in ParaView's color preset list.
    types : iterable of str or None
        Element types to include. If None, all defined types are exported.
    """
    if types is None:
        types = ETYPE_COLORS.keys()

    annotations = []
    indexed_colors = []
    for etype in types:
        color = ETYPE_COLORS.get(etype)
        if color is None:
            continue
        annotations.extend([etype, etype])
        indexed_colors.extend(float(c) for c in color)

    preset = {
        'Name': preset_name,
        'IndexedColors': indexed_colors,
        'Annotations': annotations,
        'NanColor': [0.5, 0.5, 0.5],
    }

    with open(path, 'w') as fh:
        json.dump([preset], fh, indent=2)
