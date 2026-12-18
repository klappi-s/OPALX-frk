"""Optional raw VTPC snapshots for offline inspection."""
import os
from paraview import simple as pv


def snapshot(source):
    interval = int(os.getenv("OPALX_CATALYST_DUMP_SNAPSHOT") or 0)
    if interval > 0:
        ext = pv.CreateExtractor("VTPC", source, registrationName="Snapshot_particle_bunch_0")
        ext.Trigger.Frequency = interval
        ext.Writer.FileName = "particle_bunch_0_snapshot/{timestep:06d}.vtpc"
        return ext
