"""Shared Catalyst sources, built once even with several PNG definitions."""
from pathlib import Path
from paraview import simple as pv
from .snapshots import snapshot


class Sources:
    def __init__(self, args, particles, field):
        source = pv.PVTrivialProducer(registrationName="particle_bunch_0")
        self.particles = None
        self.mesh = None
        self.overlay = None
        self.slice = None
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
            self.slice = pv.Slice(registrationName="Electric field slice", Input=points)
            self.slice.SliceType.Normal = [0, 1, 0]
            self.field_colored = False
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
        self.last_slice = None

    def update_slice(self, time):
        if self.mesh is None or self.last_slice == time:
            return
        from opalx_viz.rendering.cameras import _bounds, _center
        bounds = _bounds(self.mesh, time)
        if bounds:
            self.slice.SliceType.Origin = _center(bounds)
            self.slice.UpdatePipeline(time)
            self.last_slice = time
