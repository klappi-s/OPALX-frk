"""Shared Catalyst sources, built once even with several PNG definitions."""
from pathlib import Path
from paraview import simple as pv
from .snapshots import snapshot
from opalx_viz.rendering.fields import field_filters, position_field


class Sources:
    def __init__(self, args, particles, field):
        source = pv.PVTrivialProducer(registrationName="particle_bunch_0")
        self.particles = None
        self.mesh = None
        self.overlay = None
        self.fields = {}
        self.snapshot = snapshot(source)
        def block(producer, selector, name):
            extract = pv.ExtractBlock(registrationName=name, Input=producer)
            extract.Selectors = ["//" + selector]
            return extract

        if particles:
            self.particles = block(source, "particles", "Bunch particles")
        points = None
        if field or args.browser_self_field:
            mesh_block = block(source, "mesh", "Bunch mesh")
            mesh = pv.MergeBlocks(registrationName="Self-field mesh", Input=mesh_block)
            points = pv.CellDatatoPointData(Input=mesh)
        if field:
            self.mesh = mesh
        if args.geometry:
            lab = pv.XMLMultiBlockDataReader(registrationName="Laboratory lattice", FileName=[str(args.geometry)])
            helper = Path(__file__).resolve().parent / "bunch_transform_filter.py"
            transform_script = "INVERSE = True\n" + helper.read_text()

        def overlay(transform, name):
            result = pv.ProgrammableFilter(registrationName=name, Input=[lab, transform])
            result.Script = transform_script
            return result

        transform = None
        if args.geometry or args.browser_bunches:
            transform = block(source, "transform", "Bunch transform")
        if args.geometry:
            self.overlay = overlay(transform, "Lattice in bunch frame")

        self.producer = source
        self.transform = transform
        self.points = points
        self.block = block
        self.overlay_for = overlay

    def field_for(self, style):
        # The mesh and cell-to-point conversion are shared. Different planes and arrows
        # need independent filters so one scheduled image cannot move another image's slice.
        mode, axis = style.get("representation", "Slice"), style.get("axis", "Y")
        key = (mode, axis)
        if key not in self.fields:
            self.fields[key] = FieldOutput(self.points, mode, axis)
        return self.fields[key]


class FieldOutput:
    def __init__(self, points, mode, axis):
        self.points, self.mode, self.axis = points, mode, axis
        self.filters = field_filters(points, "E_self", mode)
        self.output = self.filters[-1]
        label = {"X and Y slices": "Electric field X and Y slices", "Vector arrows": "Electric field arrows"}
        single = "Electric field slice" if axis == "Y" else f"Electric field {axis} slice"
        pv.RenameSource(label.get(mode, single), self.output)
        self.last_time = None

    def update(self, time, bounds):
        if self.last_time == time or bounds is None:
            return
        array = None
        if self.mode == "Vector arrows":
            self.points.UpdatePipeline(time)
            array = self.points.PointData["E_self"]
        position_field(self.filters, self.mode, bounds, self.axis, .5, array)
        self.output.UpdatePipeline(time)
        self.last_time = time
