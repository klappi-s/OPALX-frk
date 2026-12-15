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

## Local Live services

Choose the Live client in the deck. This example waits up to 90 seconds for a browser and exposes the gun voltage and solenoid strength.

```text
OPTION, ENABLE_CATALYST_VIZ=TRUE;
CATALYST, LIVE=TRUE, LIVE_MODE="TRAME", SERVICE_PORT=8080, WAIT_FOR_CLIENT=90,
          PIPELINE="particles", GEOMETRY=TRUE, PNG=FALSE,
          STEER={"GUN->VOLT", "SOLF->KS"};
```

| `LIVE_MODE` | How to use it |
|---|---|
| `MANUAL` (default) | Start a Catalyst listener yourself. OPALX launches no viewer. |
| `DESKTOP` | OPALX opens its configured local ParaView desktop and pauses at the first Live frame. Existing `PARAVIEW_AUTOSTART=TRUE` decks select this mode. |
| `PVSERVER` | Connect a matching ParaView desktop to the printed `cs://127.0.0.1:PORT` endpoint. Use **Catalyst → Connect** in that server session with the second port printed by OPALX. Alternatively start the GUI with `paraview --url=cs://127.0.0.1:PORT --live=LIVE_PORT`. |
| `TRAME` | Open the printed HTTP address in a browser. The service loads the steering proxy and subscribes to the sources in the selected bundled OPALX profile. |

For steering through `PVSERVER`, start the client with the existing OPALX steering helper. Supply the run’s XML on the machine running the GUI. The helper loads the proxy and marks changed properties for transmission when you select **Apply**.

```bash
OPALX_LIVE_PROXY_XML=/path/to/run/data/catalyst/catalyst_proxy.xml \
  paraview --url=cs://127.0.0.1:PORT --live=LIVE_PORT \
           --script=/path/to/OPALX/catalyst/profiles/opalx_steering_live.py
```

The two hosted modes run one service on MPI rank zero. Both ports bind to loopback. Omit `SERVICE_PORT`, or set it to `0`, to choose a free port. The trame browser can reuse a fixed port immediately after a run finishes. Concurrent sessions need separate ports. The session endpoint and log are in `data/catalyst/live-*/`. OPALX closes the service when tracking ends. A desktop disconnect ends its single-client `pvserver` session. For trame, tabs share one view and the steering controls. Use this prototype with one operator.

`WAIT_FOR_CLIENT` is a maximum startup wait in seconds, default zero. Unattended runs continue when it expires. A browser connected during the requested wait opens on a paused first Live frame. **Continue** resumes tracking. Closing the last browser tab also resumes a paused run. The browser shows the tracking step, the number of points in the particle extract and the scene layers supplied by the profile. Open **Particle Visualization** for particles and fields, or **Beamline Visualization** for the lattice. The toolbar offers **None**, **Beam**, **Beamline** and **Both**. **Fit** reframes each visible camera to its subject. **Apply** submits a setpoint in deck units. The OPALX log records the effective tracking step.

For trame, the matching ParaView `pvpython` must be able to import `trame` 3, `trame-vtk` 2 and `trame-vuetify` 3. `OPALX_TRAME_PYTHONPATH` may point to a separate package directory built for that Python ABI. Other modes need no trame packages. Hosted mode locates `pvpython` or `pvserver` alongside the Catalyst implementation or on `PATH`. The browser opens with the first configured camera. Custom profiles can use the bundled `Scene` helper to publish their Live source names and camera.

### Browser diagnostics and controls

By default, the browser offers these per-bunch diagnostics every ten completed tracking steps, in the order shown.

| First quantity | Second quantity |
|---|---|
| Mean kinetic energy (`energy`, MeV) | RMS kinetic-energy spread (`dE`, MeV) |
| Normalized emittance x (`emit_x`, m) | RMS transverse size σx (`rms_x`, m) |
| Normalized emittance y (`emit_y`, m) | RMS transverse size σy (`rms_y`, m) |
| Normalized emittance z (`emit_s`, m) | RMS bunch length (`rms_s`, m) |
| Signed total charge (`charge`, C) | Macroparticle count (`numParticles`) |

The emittances use the same projected RMS values as the OPALX `.stat` file. The longitudinal quantity uses bunch position z and normalized longitudinal momentum. It includes their covariance, so a linear momentum chirp can increase the momentum spread while leaving the emittance unchanged.

Use `DIAGNOSTICS` to select a subset in any order or include the transverse centroids (`mean_x`, `mean_y`, m). An empty list disables the stream.

```text
CATALYST, DIAGNOSTICS={"charge","rms_x","rms_y","rms_s","dE"}, DIAGNOSTICS_EVERY=2;
```

Use the top menu to open **Particle Visualization**, **Beamline Visualization**, **Steering**, or **Capture** in the left drawer. Select the active menu again, or use its close button, to give the viewport the full width. On compact screens the drawer overlays the scene. **Diagnostics** and **Top view** open independently on the right. When both are open, the top view starts below the scrolling charts. Its header arrow swaps their order.

- The right drawer starts at one sixth of the desktop window width with a 190 px minimum. Drag its left edge to make more room for charts or the top view.
- **Toolbar.** Pause or continue tracking, follow the selected bunch, change between the saved bunch and beamline cameras, or fit the current subject. Click **X**, **Y** or **Z** to alternate between the positive (↑) and negative (↓) bunch-frame axes. **Oblique** alternates between the deck azimuth and its mirror across the beamline, keeping the same elevation. With the default angles, both views look downstream from 12° above, one from +37° azimuth and one from −37°. All four buttons preserve the focal point and zoom. Rotating freely clears the highlight when the camera leaves that orientation. In **Both**, click a pane or focus it with Tab. The outlined pane receives the direction buttons. Select **Couple camera angles** to give both cameras the selected pane’s angle and rotate them together from either pane. Each keeps its own focal point and zoom.
- **Particle rendering.** Choose points, Gaussian spheres or Gaussian blur. Adjust the size, choose a solid colour, or select an attribute, vector component and colour palette. For attribute colours, **Track current frame** fits each Live frame separately. **Track run range** (default) uses the smallest and largest values since the first Catalyst sample, including samples before that quantity or bunch was selected. Uncheck both to hold the current limits. **Fit current frame now** fits once and holds. Limits are separate for each bunch, attribute, vector component and magnitude. The size multiplier scales point width in pixels or Gaussian radius relative to the bunch extent. The primary view and its PNG/movie captures share the chosen representation.
- **Computational domain** in **Particle Visualization** shows the selected bunch’s IPPL spatial layout. Choose **Whole domain**, **All MPI ranks**, or **Single MPI rank** and its zero-based rank. The cyan boxes show the layout at the Live callback, including empty ranks and excluding ghost cells. Particles can advance or change reference frame between a layout update and that callback. **Fit domain** frames the chosen outline in the active pane, which is useful when the bunch occupies a small fraction of the mesh. The overlay starts off and requires a Catalyst particle channel with the `rankdomain` block.
- **Show particle losses** in **Particle Visualization** places a red cross at each selected bunch particle’s laboratory position when the tracker removes it at an aperture, an absorber, the backward source plane or a sigma cut. The cross stays at that location as the bunch moves. It appears in the Beam and Beamline views and their captures. You can enable it late or hide and show it again. A trame run saves the completed step, particle ID and laboratory x, y, z in metres in `data/catalyst/live-*/losses-<bunch>-<rank>.csv` for each rank and bunch with losses. Records cover this tracking session. Decay conversions and MPI migrations are excluded.
- **Beamline Visualization.** Open this top-menu drawer and choose **Overall**, **By type** or **By element**. Under **Overall**, **Show beamline in Beam view** and **Show beamline in Beamline view** control lattice visibility separately. The same switches control the two panes in **Both**. Overall also sets the default opacity and element legend. By type changes visibility, opacity and colour for a class such as SOLENOID. By element changes one placed occurrence. Opacity inherits from the element type, then the overall default. Colour inherits from the type and its model palette. Use the reset controls to restore inheritance. Switching off a type or the whole beamline preserves each element's settings. Geometry styles, opacity and colours are shared. Each pane and its captures show the element legend only when geometry and the legend are enabled for display. The legend names visible colour overrides individually. A custom VTM without type metadata can still be styled by element.
- **Field rendering.** Choose a slice, a volume, or arrows for the Cartesian self electric field. Slice normal and position control the cutting plane. Arrows point along the full vector, their length scales with magnitude and their colour can show a signed component. Up to 350 spatial sample locations are requested. Electric-field volumes use a 48³ visualization grid. Density volumes interpolate the 32³ histogram cells to points for rendering. The opacity slider affects the volume only. A fixed colour range applies to the chosen field and component across frames and representations. **Automatic** restores the current data range. Particle and field palettes are independent. Volume rendering and arrows run in the visualization process when their layer is visible.

- **Diagnostics** plots the selected bunch against time (ns), reference path (m) or completed step. Check any combination of the deck’s observables. Choose one, two or three chart columns. Drag the drawer’s left edge to change its width, or focus the edge and use the arrow keys. Scroll inside the drawer to see more charts. Under **History**, choose **Entire history** or **Last N samples** (default 512). Enter a positive whole number and press Enter or leave the field to apply it to every chart. N counts recorded samples for the selected bunch. The window advances as new samples arrive. Switching to **Entire history** includes earlier samples recorded while the drawer was closed. Rank zero writes all requested samples to the session’s `diagnostics.csv` independently of `STATDUMPFREQ`. OPALX reuses the global moments computed by tracking. In per-particle charge mode it sums the live charges across MPI ranks when charge is requested.
- **Top view** shows the laboratory beamline from above, with z horizontal and x vertical in metres. The legend identifies the element types drawn on the map. The blue dot marks the selected bunch’s moving frame origin at the displayed Live step. The map uses the geometry and initial element types from the profile and also works with the 3D camera set to **None**. Runs without geometry still show the frame coordinates.
- **Bunch** chooses the particle container. **Beam** and **Beamline** remember their camera positions. **None** hides both 3D panes while diagnostics, playback and steering stay available. Selecting a view restores it at the current step. Each visible view has its own **Follow bunch** checkbox. Both cameras start with **Follow bunch** checked. Check a box to centre that camera on the bunch at its current angle and zoom. Clear it to keep that camera fixed in the laboratory as particles pass. **Both** shows both checkboxes and retains the same settings when you switch back to a single view. **Pause** stops tracking at a Live callback.
- In **Layers**, use **Particles** and **Field layer** to show or hide each independently. The browser can colour particles by an available point attribute. The Cartesian PIC3D electric field is available for bunch 0 when that solver is active. Choose magnitude or X, Y or Z. Where the profile publishes particle positions and charges, **Binned charge density** displays signed charge per cubic metre on a 32³ histogram spanning the selected bunch. Cell volumes integrate to the represented charge. A bunch with zero extent has no density slice.
- **Geometry rendering** in **Beamline Visualization → Overall** offers Surface, Wireframe (mesh edges) and Hidden. Enable **Change style after bunch passage** to choose a second style. In the default **Continuous** mode a plane perpendicular to the selected bunch’s forward axis cuts through each mesh on every Live frame. Geometry ahead uses **Geometry rendering** and geometry behind uses **After passage**. Choose **Hidden** behind the plane to progressively uncover the bunch, or **Wireframe** to retain the upstream mesh edges. The plane follows the midpoint of the bunch’s longitudinal bounds. **Entrance** and **Exit** switch whole elements at their projected near or far face. This is a spatial comparison on each displayed frame. On folded beamlines it can classify nearby branches differently from their order along the reference orbit.
- **Particle trails** starts unchecked by default. Enable it in **Particle Visualization** and choose an exact count (default 24, limited to the available particles) or a percentage of the current bunch, rounded up. Set the length in observed Live frames (default 64). Sampling uses a repeatable priority per particle ID across ranks. Emission and losses can change which IDs qualify. A missing observation breaks that particle’s line. Positions are recorded in laboratory coordinates and drawn in the current bunch frame in both panes. After enabling trails, continue for at least two Live frames. **Fit bunch and trails** includes the recorded path in the bunch camera. The toolbar **Fit** still frames the bunch itself. Each line fades toward its older end. It follows the solid particle colour or uses the particle palette and the scalar, vector component or magnitude recorded at each sample. The shared particle legend expands to include values observed while that quantity is selected. When you switch quantities, earlier samples without that quantity use the palette’s missing-value colour. Changing the count or percentage keeps recorded paths for IDs still selected. Newly selected IDs start at the current frame. You can hide and restore trails on a paused frame. Changing bunch or advancing while trails are off starts a new history. Shortening the length trims it immediately. Longer histories and larger samples use more viewer memory.
- **Capture** saves the visible camera in **Beam** or **Beamline**, and the two current cameras side by side in **Both**. **Save PNG** takes a snapshot. **Record** samples once per requested interval in completed tracking steps, up to 300 frames. Closing the last tab or ending tracking also stops the recording.
- **Capture history** lists this Live session’s snapshots and recordings by step, newest first. Pick an entry to preview it and download it. Movie playback and download rates are 5, 10 (default), 15, 24, 30 and 60 fps. FFmpeg encodes the captured frames once with VP9 and saves a WebM copy with new timestamps for each additional rate. The chosen rate changes the playback duration and preserves every captured frame.
- **Open gallery** opens the history in a separate tab. After tracking ends, open `data/catalyst/live-*/captures/index.html` directly in a browser. Keep the entire `captures/` folder together when copying the gallery. Each recording directory also contains the individual PNGs, `frames.csv`, the original `view.webm` at 10 fps and the other playback rates. Deck-controlled PNG extraction uses its own cadence and output directory.
- **Steering** lists the element selectors from the input deck. Choose an **Element**, then a **Parameter**, for example `GUN` followed by `VOLT (MV/m)` or `LAG (rad)`. Indexed occurrences and group selectors keep their full paths. The drawer shows the initial settings of the matched elements. **Apply** submits the draft. A separate tracker message gives the effective step and value after OPALX assigns it. An initially mixed group requires confirmation for its first common setting. The session’s `steering.csv` records applications and rejected batches.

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
