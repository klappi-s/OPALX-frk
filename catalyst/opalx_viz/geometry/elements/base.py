import numpy as np
from abc import ABC, abstractmethod
from ..shapes import effective_transverse


class OpalXElementSource(ABC):
    """Base class for an element geometry source.

    Subclasses consume an element description (from the JSON file) and an
    command-line options. Each source returns geometry in laboratory coordinates.
    """

    def __init__(self, element, args, reference):
        self.element = element
        self.args = args
        self.reference = reference

    @abstractmethod
    def execute(self):
        """Return the laboratory-frame mesh for this element, or None."""

    def _effective_transverse(self):
        return effective_transverse(self.element, self.args, self.reference)

    def _add_metadata(self, mesh, clamped):
        mesh.field_data['element_name'] = [self.element['name']]
        mesh.field_data['element_type'] = [self.element['type']]
        mesh.field_data['clamped'] = [np.uint8(clamped)]
        return mesh

    def build(self):
        """Convenience wrapper that returns the laboratory-frame mesh (delegates to execute())."""
        return self.execute()
