"""Collect the Live frame and preserve explicit role indices across MPI ranks."""
from paraview import simple as pv
from opalx_viz.scene.ranges import ParticleRangeHistory


class LiveSources:
    def __init__(self, args, inputs):
        from vtkmodules.vtkParallelCore import vtkMultiProcessController
        source, block, transform = inputs.producer, inputs.block, inputs.transform
        particles, points, overlay = inputs.particles, inputs.points, inputs.overlay_for
        self.browser_outputs = []
        self.particle_histories = []
        bunches = {}
        browser_volume = None
        if points is not None and args.browser_self_field:
            browser_volume = pv.PassArrays(registrationName="Browser electric field", Input=points)
            browser_volume.PointDataArrays = ["E_self"]
            browser_volume.CellDataArrays = []
        # ParaView 6.1 Live receives each extract with ANY_SOURCE and a shared MPI tag.
        # Two senders can then mix blocks from different extracts. Collect one tree per frame.
        grouped = args.browser_bunches and vtkMultiProcessController.GetGlobalController().GetNumberOfProcesses() > 2
        for index in args.browser_bunches:
            producer = source if index == 0 else pv.PVTrivialProducer(registrationName=f"particle_bunch_{index}")
            if index == 0:
                bunch_particles = inputs.particles if particles is not None else block(source, "particles", "Bunch particles")
                channels = dict(particles=bunch_particles, transform=transform, overlay=inputs.overlay, volume=browser_volume)
            else:
                tf = block(producer, "transform", f"Bunch {index} transform")
                lattice = overlay(tf, f"Lattice in bunch {index} frame") if args.geometry else None
                channels = dict(particles=block(producer, "particles", f"Bunch {index} particles"),
                                transform=tf, overlay=lattice)
            if grouped:
                # A multiblock tree needs leaf datasets for the two partitioned collections.
                for role in ("particles", "transform"):
                    channels[role] = pv.MergeBlocks(registrationName=f"Bunch {index} live {role}",
                                                    Input=channels[role], MergePoints=0)
            regions = block(producer, "rankdomain", f"Bunch {index} owned regions")
            # Transport one hexahedron per simulation rank before Live combines the pieces.
            channels["domain"] = pv.MergeBlocks(registrationName=f"Bunch {index} MPI domains",
                                                Input=regions, MergePoints=0)
            bunch = {role: proxy for role, proxy in channels.items() if proxy is not None}
            self.browser_outputs.extend(proxy for proxy in bunch.values()
                                        if proxy is not inputs.particles and proxy is not inputs.overlay)
            history = ParticleRangeHistory(bunch["particles"], index)
            self.particle_histories.append(history)
            bunch["ranges"] = history.source
            bunches[str(index)] = bunch

        self.live_group = None
        if grouped:
            outputs = [source for bunch in bunches.values() for source in bunch.values()]
            self.live_group = pv.GroupDatasets(registrationName="OPALX Live frame", Input=outputs,
                                               OutputType="vtkMultiBlockDataSet", CombineFirstLayerMultiblock=0)

        self.bunches = bunches
        self.outputs = outputs if grouped else []

    def description(self, primary):
        names = {proxy.GetGlobalID(): name for (name, _), proxy in pv.GetSources().items()}
        channels = names if self.live_group is None else {
            source.GetGlobalID(): i for i, source in enumerate(self.outputs)}
        return dict(live_group=names[self.live_group.GetGlobalID()] if self.live_group is not None else None,
                    bunches={i: {role: channels[p.GetGlobalID()] for role, p in proxies.items()}
                             for i, proxies in self.bunches.items()},
                    sources={role: names[p.GetGlobalID()] for role, p in primary.items() if p is not None})

    def update(self, time):
        for output in self.browser_outputs:
            output.UpdatePipeline(time)
        for history in self.particle_histories:
            history.update(time)
        if self.live_group is not None:
            self.live_group.UpdatePipeline(time)
