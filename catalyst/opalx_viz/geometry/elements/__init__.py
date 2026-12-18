"""Geometry source registry indexed by the element types exported by OPALX."""
from .magnets import OpalXBendSource, OpalXMultipoleSource, OpalXSolenoidSource
from .ring import OpalXProbeSource, OpalXScalingFFASource, OpalXVariableRFSource
from .straight import OpalXBoxSource, OpalXCavitySource, OpalXDriftSource, OpalXGenericSource, OpalXMonitorSource

SOURCE_REGISTRY = {
    'BOX': OpalXBoxSource,
    'SOLENOID': OpalXSolenoidSource,
    'SBEND': OpalXBendSource,
    'RBEND': OpalXBendSource,
    'RBEND3D': OpalXBendSource,
    'MULTIPOLE': OpalXMultipoleSource,
    'MULTIPOLET': OpalXMultipoleSource,
    'DRIFT': OpalXDriftSource,
    'COLLIMATOR': OpalXDriftSource,
    'RFCAVITY': OpalXCavitySource,
    'TRAVELINGWAVE': OpalXCavitySource,
    'CONSTANTEFIELDCAVITY': OpalXCavitySource,
    'MONITOR': OpalXMonitorSource,
    'MARKER': OpalXMonitorSource,
    'PROBE': OpalXProbeSource,
    'SCALINGFFAMAGNET': OpalXScalingFFASource,
    'VARIABLE_RF_CAVITY': OpalXVariableRFSource,
}
