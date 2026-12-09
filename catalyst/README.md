# OPALX Catalyst in-situ visualization

ParaView/Catalyst state scripts and helper modules for OPALX in-situ
visualization. The state scripts in this directory are loaded by the
simulation through IPPL's Catalyst adaptor (`catalyst_execute` entry point).

## Deck-controlled visualization

Build with `OPALX_ENABLE_CATALYST=ON` and the IPPL checkout that provides `CatalystAdaptor::Pipeline` (set `FETCHCONTENT_SOURCE_DIR_IPPL` to that checkout). Select the ParaView Catalyst implementation in the runtime environment. For a six-step run, this input saves the selected particle scene at global steps 2, 4 and 6.

```text
OPTION, ENABLE_CATALYST_VIZ=TRUE;
CATALYST, PIPELINE="particles", PNG=TRUE, LIVE=FALSE, EXTRACT_EVERY=2, GEOMETRY=FALSE;
```

The bundled folders are `particles`, `field-slice` and `particles-and-field-slice`. They display bunch 0. Custom scripts can access the other registered bunch channels. The field styles require the Cartesian PIC3D self-field. Relative folder and custom geometry paths resolve from the main input file. A custom style folder supplies `pipeline.py` and can request the self-field mesh by including a file named `requires-self-field`. The script receives IPPL’s usual channel arguments plus `--extract-every` and an optional `--geometry` path. See the [bundled scenes](profiles/opalx_scene.py).

With only the enable switch, the defaults are the particle style, Live enabled, PNG disabled, frequency 1 and geometry disabled. The two output flags are independent. Images appear in `data/catalyst/png_extracts/`. Live can update between PNG frames.

Use `GEOMETRY=TRUE` to convert the current run’s lattice once. This requires a `python3` on PATH with PyVista and NumPy. A quoted VTM path uses an existing laboratory-frame model in metres and its referenced blocks. `GEOMETRY=FALSE` omits the overlay. The original environment-driven pipelines remain available for decks without visualization directives.

## Steer beamline elements

Enable Live and name the controls in the input deck. In this example one control adjusts every QF in each CELL. The sextupole and solenoid have independent controls.

```text
OPTION, ENABLE_CATALYST_VIZ=TRUE;
CATALYST, PIPELINE="particles", LIVE=TRUE, PARAVIEW_AUTOSTART=TRUE,
          STEER={"GUN->VOLT", "CELL::QF->K1", "SEXT->KN[3]", "SOL->KS"};
```

| Input element | Writable attributes in deck units |
|---|---|
| Static STANDING or IDEAL RFCAVITY | `VOLT` (MV/m), `LAG` (rad) |
| SBEND or analytic RBEND | `K0`, `K0S` (m⁻¹), `K1`, `K1S` (m⁻²) |
| QUADRUPOLE | `K1`, `K1S` (m⁻²) |
| MULTIPOLE | `KN[2]` through `KN[5]` (normal), `KS[2]` through `KS[5]` (skew), in m⁻² through m⁻⁵ |
| SOLENOID | `KS` (the deck's solenoid strength) |
| FIELDMAP | `BSCALE` and, on maps carrying an electric field, `ESCALE` |

Indices before the arrow select physical occurrences. For example, `CELL[2]::M[1]->KN[3]` adjusts the normal sextupole term of the first M in the second CELL. The index after the arrow is the one-based position in the deck array. Its first entry is reserved for the zero dipole. A shared control assigns the same absolute value to every match. OPALX checks overlaps before startup and requests confirmation for the first common setting of a group with unequal starting values.

In ParaView, edit the selected steering proxy in **Properties** and click **Apply**. An accepted edit takes effect on the next tracking step. Magnetic settings use the element's existing field normalization and keep the installed geometry and configured field errors. A checkpoint requested after an edit stops with a diagnostic because the checkpoint format cannot restore edited setpoints.

## Start a configured ParaView Live desktop

On a local workstation, enable `PARAVIEW_AUTOSTART` to open one GUI for the run. This example fits the initial view to the particle bunch. The lattice overlay is enabled, so nearby geometry is visible as the bunch travels. A single camera fit also hides the camera caption.

```text
OPTION, ENABLE_CATALYST_VIZ=TRUE;
CATALYST, PIPELINE="particles", LIVE=TRUE, PARAVIEW_AUTOSTART=TRUE,
          PNG=FALSE, GEOMETRY=TRUE, CAMERA_FIT="STYLE";
```

Run OPALX as usual. Rank zero opens ParaView and waits for its local listener before tracking starts. The desktop subscribes to the selected style’s particles, electric-field slice and transformed geometry as applicable. It takes its initial cameras from the simulation once data is available. Tracking pauses on the first Live frame. Rotate or zoom to inspect it, then choose **Catalyst → Continue** to resume. Set `PNG=TRUE` too if you want scheduled image files.

Autostart defaults to `FALSE`. With `LIVE=TRUE` alone, use the usual manual listener on port 22222, including for a remote job. Autostart requires a graphical display on rank zero and the ParaView desktop executable. OPALX looks near `CATALYST_IMPLEMENTATION_PATHS` and then on `PATH`. Set `OPALX_PARAVIEW_EXECUTABLE` to select a specific executable. Each automatic session uses its own port and writes its startup log under `data/catalyst/live-*/paraview.log`.

The three bundled styles use the shared `Scene` class to publish the Live outputs and fitted cameras. Custom pipelines using that class inherit the bundled desktop presentation. Standalone Catalyst scripts with their own display logic can use manual Live.

## Camera fitting and side-by-side PNGs

The bundled styles accept one fit or an ordered list. This example puts a close view of the bunch on the left and the visible lattice and bunch on the right.

```text
OPTION, ENABLE_CATALYST_VIZ=TRUE;
CATALYST, PIPELINE="particles", GEOMETRY=TRUE, LIVE=FALSE, PNG=TRUE,
          EXTRACT_EVERY=10, CAMERA_FIT={"STYLE","SCENE"}, ZOOM=1;
```

`STYLE` fits the bunch for the particle style and the mesh for the field styles. `SCENE` fits the visible particles, field slice and transformed geometry together. Both use the selected camera angle. Each camera fits once on its first step with usable bounds. It stays fixed as the simulation advances.

`CAMERA_ANGLE={azimuth,elevation}` places the camera around the focal point in the bunch frame. Angles are in degrees. At `{0,0}` the camera looks downstream from −Z with +Y up. Increasing azimuth moves the camera toward −X. Positive elevation raises it toward +Y. Azimuth wraps around 360° and elevation ranges from −90° to 90°. The bundled default, **`{37,12}`**, shows the beamline receding to the upper right. Use `{90,0}` for a horizontal side view or `{180,-90}` to reproduce the former view from −Y with +Z up. The electric-field slice lies in the bunch X–Z plane. The former view looks straight at it, and a camera at zero elevation sees it edge-on.

One pair applies to every panel. To compare directions at the same scale, repeat the fit and supply one pair per panel, left to right. For example, this shows the oblique and side views together:

```text
CATALYST, CAMERA_FIT={"SCENE","SCENE"}, CAMERA_ANGLE={37,12,90,0};
```

`ZOOM` defaults to 1. A value of 2 shows half the original width and height at the focal plane. One number applies to every panel. To set a different magnification for each, use a corresponding list such as `ZOOM={2,1}`. The default `CAMERA_FIT="STYLE", ZOOM=1` produces one 800 × 600 image. Two fits produce one 1600 × 600 PNG per scheduled step.

Custom pipelines using the bundled `Scene` get these controls. Other scripts can consume the optional `--camera-fit`, `--zoom` and `--camera-angle=AZ,EL` arguments. OPALX sends the angle argument once per explicit pair. ParaView Live exposes simulation sources to the desktop, which manages its own cameras. The automatic desktop initializes those cameras from the simulation’s layout.

## Layout

- `catalyst-muon-test-1.py` — single-bunch MUON test pipeline (particles +
  geometry + transform filter)
- `catalyst-muon-fields.py` — self-field visualization state script
- `catalyst-muon-combined.py` — combined particles + fields state script
- `paraview/bunch_transform_filter.py` — programmable filter transforming
  geometry/particles between the bunch reference frame and the lab frame
- `paraview/snapshot_extractor.py` — VTPC snapshot extractor for the legacy state scripts

## Environment variables

| Variable | Default | Effect |
|---|---|---|
| `BUNCH_TRANSFORM_INVERSE` | `1` | `0` uses the published bunch-to-lab transform, `1` its inverse |
| `BUNCH_TRANSFORM_FILTER` | repo path | Path to `bunch_transform_filter.py`, used by state-script loaders |
| `CATALYST_SNAPSHOT_SCRIPT` | repo path | Path to `snapshot_extractor.py`, used by state-script loaders |
| `BUNCH_TRANSFORM_DEBUG` | unset | `1` appends per-execution diagnostics to `/tmp/bunch_transform_filter_debug.txt` |
| `OPALX_CATALYST_DUMP_SNAPSHOT` | `0` | `N` creates a VTPC snapshot extractor writing on iteration `N` and every `N`th after |
| `OPALX_CATALYST_LIVE_FREQ` | `1` | Throttles Catalyst live updates to every `N`th tracking step |
| `OPALX_CATALYST_FIELDS` | unset | `ON` exports field channels on the bunch mesh (see `ParallelTracker.cpp`) |

Set `BUNCH_TRANSFORM_DEBUG=1` before a run to append filter diagnostics
(dataset traversal, transform origins, leaf point counts) to
`/tmp/bunch_transform_filter_debug.txt`.
