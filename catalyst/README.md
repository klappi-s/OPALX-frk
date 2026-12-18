# OPALX Catalyst in-situ visualization

OPALX uses IPPL’s Catalyst adaptor to publish the simulation data. The bundled [pipeline](pipeline.py) shares sources between PNG sequences and Live views. Each view has its own camera and rendering settings.

## Build and install

Use IPPL’s `catalyst-viz-dev` branch or another checkout that provides `CatalystAdaptor::Pipeline` and particle attribute selection. For example, from the parent of the OPALX checkout, use the following commands for a serial build with geometry and browser support.

```bash
cmake -S OPALX -B build_serial -DPLATFORMS=SERIAL \
    -DOPALX_ENABLE_CATALYST=ON -DOPALX_INSTALL_TRAME=ON \
    -DOPALX_PVPYTHON_EXECUTABLE=/path/to/ParaView/bin/pvpython \
    -DFETCHCONTENT_SOURCE_DIR_IPPL=/path/to/ippl \
    -DCMAKE_INSTALL_PREFIX="$PWD/install_serial"
cmake --build build_serial -j 8
cmake --install build_serial
```

Select the matching ParaView Catalyst implementation at runtime. Both the build and installation trees run without activating a Python environment. OPALX never installs packages during tracking.

| CMake option | Default | Use |
|---|---|---|
| `OPALX_ENABLE_CATALYST` | `OFF` | Enables Catalyst and prepares a private geometry environment with NumPy, PyVista and VTK. |
| `OPALX_VIZ_PYTHON` | Empty | Give the absolute path to an existing Python executable to use its geometry packages. CMake checks imports and leaves the environment unchanged. |
| `OPALX_INSTALL_TRAME` | `OFF` | Adds Trame for ParaView’s Python. Leave this off for PNGs, desktop, `pvserver` or a site that already supplies Trame. |
| `OPALX_PVPYTHON_EXECUTABLE` | Automatic | Select the matching `pvpython` for a Trame build. Automatic lookup checks the ParaView override, Catalyst implementation paths and `PATH`. |
| `OPALX_VIZ_WHEELHOUSE` | Empty | Use only wheels from this directory during the build. |

Managed installations need a host Python with `venv` and `ensurepip`. The [geometry](requirements/geometry.txt) and [Trame](requirements/trame.txt) locks contain wheel hashes for Linux x86_64 and aarch64. They target CPython 3.12–3.14 for geometry and ParaView’s CPython 3.11–3.14 for Trame. On other platforms, supply an existing geometry interpreter and site Trame packages.

### Offline installation

On a connected machine with the same architecture and Python versions, build `opalx_viz_python`. Collect the verified wheels from that build, then configure the offline build with `-DOPALX_VIZ_WHEELHOUSE=/path/to/wheels`. The example assumes a fresh build directory with the desired options.

```bash
cmake --build build_serial -j 8 --target opalx_viz_python
mkdir -p wheels
cp build_serial/catalyst/python-cache/*/*/wheels/*.whl wheels/
```

Installation reuses the build’s wheels. Each prefix records its interpreter, versions and wheel hashes in `share/opalx/catalyst/python-dependencies.json`. After moving an installation, run `cmake --install build_serial --prefix /new/prefix` on the build host to recreate the virtual environment. Make the selected host Python and ParaView installation accessible on the execution host.

## Deck-controlled visualization

For a six-step run, this input saves the selected particle scene at global steps 2, 4 and 6.

```text
OPTION, ENABLE_CATALYST_VIZ=TRUE;
CATALYST, PNG=TRUE, EXTRACT_EVERY=2, GEOMETRY=FALSE;
```

The built-in `PIPELINE` choices are `particles`, `field-slice` and `particles-and-field-slice`. They display bunch 0. Custom scripts can access the other registered bunch channels. The field styles require the Cartesian PIC3D self-field. Relative folder and custom geometry paths resolve from the main input file. A custom style folder supplies `pipeline.py` and can request the self-field mesh by including a file named `requires-self-field`. The script receives IPPL’s usual channel arguments plus `--extract-every` and an optional `--geometry` path. See the [scene controller](opalx_viz/scene/controller.py).

The master switch `ENABLE_CATALYST_VIZ` allows deck-controlled outputs. Both start off, with `LIVE_MODE="OFF"` and `PNG=FALSE`. Choose `LIVE_MODE="MANUAL"` for a ParaView listener, `"DESKTOP"` for automatic desktop startup, `"PVSERVER"` for a hosted ParaView server or `"TRAME"` for a browser. PNG extraction is independent of the Live mode.

Each `CATALYST` command changes only the options it supplies. The last `LIVE_MODE` before tracking selects the viewer. With `"OFF"`, the run skips Live startup, client waits, pauses and steering. For example, a later `CATALYST, LIVE_MODE="OFF", PNG=TRUE;` requests only images. To disable both outputs, set `ENABLE_CATALYST_VIZ=FALSE` on `OPTION`.

When migrating older decks, remove the `LIVE` and `PARAVIEW_AUTOSTART` switches. Use `LIVE_MODE="MANUAL"` for a manual connection or `LIVE_MODE="DESKTOP"` for autostart. A PNG-only input needs no Live setting.

The bundled particle pipeline uses [presets/default.json](opalx_viz/presets/default.json) for desktop, trame and PNG. It shows yellow particles and translucent beamline elements coloured by type. Fields are off. The explicit field pipelines still select the electric field. The original environment-driven pipelines remain available for decks without visualization directives.

### Geometry

| `GEOMETRY` on `CATALYST` | Behaviour |
|---|---|
| Omitted | Convert the current lattice once if the initial Live view or any active PNG requests it. Unused presets do not trigger conversion. |
| `TRUE` | Always convert the lattice. A particle-only preset can start with geometry hidden and let the user enable it in trame. |
| `FALSE` | Skip conversion and suppress geometry in all views. Each active view still needs a visible layer. |
| `"custom.vtm"` | Validate and load an existing laboratory-frame model in metres, with its referenced blocks. |

Choose `GEOMETRY=FALSE` to run without the converter. External pipeline folders manage their own layers and continue to require an explicit geometry request. `GEOMETRY_STYLE="OFF"` on a named PNG hides the lattice in just that image. Output appears in `data/catalyst/png_extracts/`.

## Visual presets and PNG sequences

```text
OPTION, ENABLE_CATALYST_VIZ=TRUE;
OVERVIEW: CATALYST_PNG, VISUAL_PRESET="beamline", CAMERA_FIT="SCENE";
DETAIL: CATALYST_PNG, VISUAL_PRESET="magnetic-field",
        CAMERA_ANGLE={90,0}, RESOLUTION={1200,800}, EXTRACT_EVERY=50;
CATALYST, LIVE_MODE="TRAME", WAIT_FOR_CLIENT=90,
          TRAME_FEATURES="default", VISUAL_PRESET="beamline",
          LIVE_EVERY=5, EXTRACT_EVERY=10, PNG={OVERVIEW,DETAIL};
```

This writes `data/catalyst/png_extracts/OVERVIEW/OVERVIEW_000010.png` at step 10 and both sequences at step 50. Named sequences use the global completed step, including after restart. A single definition can contain multiple camera panels. `RESOLUTION` gives the total image size in pixels. A later `CATALYST` command replaces the selection if it specifies `PNG`. Omission preserves it. `PNG={}` and `PNG=FALSE` clear it. `PNG=TRUE` keeps the original single-sequence filenames.

| `VISUAL_PRESET` | Layers |
|---|---|
| `default` | Yellow points, translucent geometry coloured by type, legend and bunch camera |
| `beamline` | Yellow points and translucent elements coloured by type |
| `magnetic-field` | Gaussian particles coloured by magnetic field magnitude, beamline, legend and time |
| `electric-field` | Horizontal slice of the magnitude of `E_self` |
| `combined` | Magnetic-field view with the electric field slice |

The [shared catalogue](opalx_viz/presets/) supplies the Live starting view, desktop autostart and PNG definitions. Save your own presets beside the main input deck. For example, create `custom_viz/presets/side.json` with these settings.

```json
{
  "particles": "yellow-points",
  "geometry": "wireframe-by-type",
  "camera": {"fit": "SCENE", "angle": [90, 0], "zoom": 1.1},
  "legend": true
}
```

Choose it with `VISUAL_PRESET="side"`. Each layer references a JSON file in [styles](opalx_viz/styles/) by stem. A named PNG may also specify `PARTICLE_STYLE`, `FIELD_STYLE` and `GEOMETRY_STYLE` directly. Specifying layers without a preset selects only those layers. With a preset, the named settings override it and `"OFF"` removes an inherited layer. Camera values on an image override its preset. The shared `default` preset accepts the deck camera settings. Other presets can specify their own camera. The resolved configuration is saved in `data/catalyst/visualization.json`. Custom Python pipeline folders retain their own visualization and extraction logic.

`LIVE_EVERY` sets the Live cadence in accepted steps. Alternatively, `LIVE_INTERVAL_PS` requests the first available frame and then frames spaced in simulated picoseconds. A timed Live run also receives frames required by scheduled PNGs. `DIAGNOSTICS_EVERY` controls the separate diagnostic stream.

### Layer styles

Use the names below in `CATALYST_PNG` or in the corresponding `particles`, `fields` and `geometry` entries of a visual preset.

| Key | Styles |
|---|---|
| `PARTICLE_STYLE` | `yellow-points`, `gaussian-by-b-magnitude`, `gaussian-by-e-magnitude` |
| `FIELD_STYLE` | `slice-x-electric-magnitude`, `slice-y-electric-magnitude`, `slices-xy-electric-magnitude`, `glyphs-electric-vector` |
| `GEOMETRY_STYLE` | `transparent-by-type`, `translucent`, `wireframe-by-type` |

Particle colours use the magnitude of `B` or `E` stored on each particle. The `FIELD_STYLE` options require a Cartesian PIC3D mesh. Its styles use `E_self` interpolated from cells to points. The slice letter names the plane normal. The two-slice style intersects the centred Y–Z and X–Z planes and shares one colour range. Arrows point along the vector and scale with magnitude relative to the current mesh maximum. Older inputs using `electric-magnitude` keep the Y-normal slice. `wireframe` still selects `wireframe-by-type`.

### Custom styles and presets

OPALX reads the optional `custom_viz/` directory beside the **main input file**. Create only the folders you need. You can combine installed and local styles in the same preset.

```text
gun.in
custom_viz/
  presets/side.json
  styles/particles/bright-electrons.json
  styles/fields/warm-slice.json
  styles/geometry/light-edges.json
```

For example, save the following particle style as `custom_viz/styles/particles/bright-electrons.json`.

```json
{"representation": "Gaussian spheres", "colour": "#35F2DB", "size": 2.4}
```

Set `"particles": "bright-electrons"` in the preset above or use `PARTICLE_STYLE="bright-electrons"` in a `CATALYST_PNG` definition. Use the [installed styles](opalx_viz/styles/) as templates for the other layers. Trame lists local and built-in presets together.

To share one folder across several runs, point `CUSTOM_VIZ_DIR` at the directory containing `presets/` and `styles/`.

```text
CATALYST, LIVE_MODE="TRAME", CUSTOM_VIZ_DIR="../shared_viz", VISUAL_PRESET="side";
```

An explicit directory must exist. It can be absolute or relative to the main input file and replaces the local search paths. When you omit the setting, OPALX also reads the older `presets/` directory beside the input. Move existing files into `custom_viz/presets/` once, keeping a single copy. Names are case-sensitive. Duplicate names within one layer or among presets cause a configuration error, including clashes with installed files. `Custom` is reserved for manual changes in trame and `OFF` disables a layer.

### Beamline geometry

For generated models, `GEOMETRY_HINTS="placements.json"` supplies optional display dimensions and groups field maps into magnet bodies. The [placement reader](opalx_viz/geometry/placements.py) accepts a unique element name or an explicit `placement_id` such as `Q[2]`. Grouping only changes the display. The VTM retains source IDs. FFA magnets, probes and variable RF cavities use the tracking geometry directly.

Generated models use a [shared palette](opalx_viz/geometry/colors.py) in PNGs, ParaView desktop, trame and the laboratory top view. Blue denotes bends and sectors, mint denotes focusing elements, amber denotes cavities and cyan denotes field models. Apertures are coral, drifts are grey and diagnostics are neon pink. Yellow identifies the bunch.

The [geometry converter](opalx_viz/geometry/illustrated.py) draws the contour and optional translucent faces of each placement separately. They share a single control in trame. Coincident solenoids with the same appearance share a contour and retain their individual names. A multipole with a known pure order n has 2n pole faces. The windings, three stepped RF cells, six flush travelling-wave bands and probe height are visual symbols. They do not give physical winding counts, cell counts or acceptance limits. A cyclotron gap shows the radial interval of the RF field profile.

The default `face-and-outline` style for opposing `BOX` jaws fills the surface facing the opening and draws all twelve edges of each jaw. The converter pairs equal-sized, equally oriented blocks at the same longitudinal position when they are separated along one local transverse axis and each has exactly one match. Each jaw keeps its own visibility, colour and opacity controls. Unpaired or ambiguous blocks show only their outlines. To draw every face, add `"box_style": "solid"` to the geometry hints file and start a new run.

## Local Live services

Choose the Live client in the deck. This example waits up to 90 seconds for a browser and exposes the gun voltage and solenoid strength.

```text
OPTION, ENABLE_CATALYST_VIZ=TRUE;
CATALYST, LIVE_MODE="TRAME", SERVICE_PORT=8080, WAIT_FOR_CLIENT=90,
          VISUAL_PRESET="beamline", TRAME_FEATURES="advanced", PNG=FALSE,
          STEER={"GUN->VOLT", "SOLF->KS"};
```

| `LIVE_MODE` | How to use it |
|---|---|
| `OFF` (default) | Skip Live. Scheduled PNG output still runs. |
| `MANUAL` | Start a Catalyst listener yourself. OPALX launches no viewer. |
| `DESKTOP` | OPALX opens its configured local ParaView desktop and by default pauses at the first scheduled Live frame. |
| `PVSERVER` | Connect a matching ParaView desktop to the printed `cs://127.0.0.1:PORT` endpoint. Use **Catalyst → Connect** in that server session with the second port printed by OPALX. Alternatively start the GUI with `paraview --url=cs://127.0.0.1:PORT --live=LIVE_PORT`. |
| `TRAME` | Open the printed HTTP address in a browser. The service loads the steering proxy and subscribes to the sources in the selected Live view. |

For steering through `PVSERVER`, start the client with the existing OPALX steering helper. Supply the run’s XML on the machine running the GUI. The helper loads the proxy and marks changed properties for transmission when you select **Apply**.

```bash
OPALX_LIVE_PROXY_XML=/path/to/run/data/catalyst/catalyst_proxy.xml \
  paraview --url=cs://127.0.0.1:PORT --live=LIVE_PORT \
           --script=/path/to/OPALX/catalyst/opalx_viz/desktop/steering.py
```

The two hosted modes run one service on MPI rank zero. Both ports bind to loopback. Omit `SERVICE_PORT`, or set it to `0`, to choose a free port. The trame browser can reuse a fixed port immediately after a run finishes. Concurrent sessions need separate ports. The session endpoint and log are in `data/catalyst/live-*/`. OPALX closes the service when tracking ends. A desktop disconnect ends its single-client `pvserver` session. For trame, tabs share one view and the steering controls. Use this prototype with one operator.

`WAIT_FOR_CLIENT` is a maximum startup wait in seconds, default zero. Unattended runs continue when it expires. Automatic pausing in trame requires a browser to connect during that wait. Use a positive value such as `WAIT_FOR_CLIENT=90` for an interactive run. **Continue** resumes tracking. Closing the last browser tab also resumes a paused run. The browser shows the tracking step, the number of points in the particle extract and the scene layers supplied by the profile. Open **Particle Visualization** for particles and fields, or **Beamline Visualization** for the lattice. The toolbar offers **None**, **Beam**, **Beamline** and **Both**. **Fit** reframes each visible camera to its subject. **Apply** submits a setpoint in deck units. The OPALX log records the effective tracking step.

The browser uses ParaView’s `pvpython` and VTK. It checks an explicit `OPALX_TRAME_PYTHONPATH` first, then site packages, then the managed bundle. A broken explicit path stops startup. Use a directory containing Trame 3, trame-vtk 2 and trame-vuetify 3 for the same Python ABI, without a second VTK installation. The selected package paths appear in `service.log`. Movie export also requires FFmpeg with the VP9 encoder. Hosted mode locates `pvpython` or `pvserver` alongside the Catalyst implementation or on `PATH`. The browser opens with the first configured camera. Custom profiles can use the bundled `Scene` helper to publish their Live source names and camera.

### Initial pause

For the bundled `DESKTOP` and `TRAME` modes, set `PAUSE_AT` on the `CATALYST` command.

| Value | First Live frame |
|---|---|
| Omitted | Pause on the first regularly scheduled Live frame. |
| `"START"` | Pause after the first accepted tracking step, even if no particles have been emitted yet. |
| `"AFTER_EMISSION"` | Delay Live until all sources finish emitting, then pause. A fully injected bunch pauses after the first accepted step. |
| `"NEVER"` | Run without an automatic pause. The manual pause button still works. |

```text
OPTION, ENABLE_CATALYST_VIZ=TRUE;
CATALYST, LIVE_MODE="TRAME", WAIT_FOR_CLIENT=90,
          PAUSE_AT="AFTER_EMISSION", LIVE_EVERY=20;
```

The first requested pause can fall between scheduled Live frames. After Continue, the normal Live cadence applies. PNGs and diagnostics keep their own schedules during emission. If tracking ends before emission finishes, no completion frame is sent. To start trame immediately without waiting for a browser, set `WAIT_FOR_CLIENT=0`.

### Browser tools and presets

Choose the initial level with `TRAME_FEATURES`. The feature menu changes tools for the current session while preserving camera state, the active bunch and any ongoing recording.

| Level | Available tools |
|---|---|
| `simple` | Playback, cameras, particle and field visualization, beamline controls, top view and presets |
| `default` | Simple plus Diagnostics and Capture |
| `advanced` | Default plus Steering |

The deck controls writable parameters through `STEER`. A feature level only controls the interface. A deck-relative file such as `TRAME_FEATURES="tools.json"` can select the optional tools with `{"features":["capture","steering"]}`.

**Visualization preset** lists the shared and local presets. Unavailable presets explain the missing input or unsupported layout. A preset without a camera preserves the current camera. Manual edits select **Custom** and **Reapply** restores the last preset. Changes in the browser leave scheduled PNGs unchanged. In split view, use `["BEAM","SCENE"]` or `["AUTO","SCENE"]` in one row with particles, a visible beamline and no field layer. Named PNGs can have independent layouts.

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

In Advanced, use the top menu to open **Particle Visualization**, **Beamline Visualization**, **Steering**, or **Capture** in the left drawer. Select the active menu again, or use its close button, to give the viewport the full width. On compact screens the drawer overlays the scene. **Diagnostics** and **Top view** open independently on the right. When both are open, the top view starts below the scrolling charts. Its header arrow swaps their order.

- The right drawer starts at one sixth of the desktop window width with a 190 px minimum. Drag its left edge to make more room for charts or the top view.
- **Toolbar.** Pause or continue tracking, follow the selected bunch, change between the saved bunch and beamline cameras, or fit the current subject. Click **X**, **Y** or **Z** to alternate between the positive (↑) and negative (↓) bunch-frame axes. **Oblique** alternates between the deck azimuth and its mirror across the beamline, keeping the same elevation. With the default angles, both views look downstream from 12° above, one from +37° azimuth and one from −37°. All four buttons preserve the focal point and zoom. Rotating freely clears the highlight when the camera leaves that orientation. In **Both**, click a pane or focus it with Tab. The outlined pane receives the direction buttons. Select **Couple camera angles** to give both cameras the selected pane’s angle and rotate them together from either pane. Each keeps its own focal point and zoom.
- **Particle rendering.** Choose points, Gaussian spheres or Gaussian blur. Adjust the size, choose a solid colour, or select an attribute, vector component and colour palette. For attribute colours, **Track current frame** fits each Live frame separately. **Track run range** (default) uses the smallest and largest values since the first Catalyst sample, including samples before that quantity or bunch was selected. Uncheck both to hold the current limits. **Fit current frame now** fits once and holds. Limits are separate for each bunch, attribute, vector component and magnitude. The size multiplier scales point width in pixels or Gaussian radius relative to the bunch extent. The primary view and its PNG/movie captures share the chosen representation.
- **Computational domain** in **Particle Visualization** shows the selected bunch’s IPPL spatial layout. Choose **Whole domain**, **All MPI ranks**, or **Single MPI rank** and its zero-based rank. The cyan boxes show the layout at the Live callback, including empty ranks and excluding ghost cells. Particles can advance or change reference frame between a layout update and that callback. **Fit domain** frames the chosen outline in the active pane, which is useful when the bunch occupies a small fraction of the mesh. The overlay starts off and requires a Catalyst particle channel with the `rankdomain` block.
- **Show particle losses** in **Particle Visualization** places a red cross at each selected bunch particle’s laboratory position when the tracker removes it at an aperture, an absorber, the backward source plane or a sigma cut. The cross stays at that location as the bunch moves. It appears in the Beam and Beamline views and their captures. You can enable it late or hide and show it again. A trame run saves the completed step, particle ID and laboratory x, y, z in metres in `data/catalyst/live-*/losses-<bunch>-<rank>.csv` for each rank and bunch with losses. Records cover this tracking session. Decay conversions and MPI migrations are excluded.
- **Beamline Visualization.** Open this top-menu drawer and choose **Overall**, **By type** or **By element**. Under **Overall**, **Show beamline in Beam view** and **Show beamline in Beamline view** control lattice visibility separately. The same switches control the two panes in **Both**. Overall also sets the default opacity and element legend. By type changes visibility, opacity and colour for a class such as SOLENOID. By element changes one placed occurrence. Opacity inherits from the element type, then the overall default. Colour inherits from the type and its model palette. Use the reset controls to restore inheritance. Switching off a type or the whole beamline preserves each element's settings. Geometry styles, opacity and colours are shared. Each pane and its captures show the element legend only when geometry and the legend are enabled for display. The legend names visible colour overrides individually. A custom VTM without type metadata can still be styled by element.
- **Field rendering.** Choose a single slice, intersecting X- and Y-normal slices, a volume or arrows for the Cartesian self electric field. Slice normal and position control the cutting plane. Arrows point along the full vector, their length scales with magnitude and their colour can show a signed component. Up to 350 spatial sample locations are requested. Electric-field volumes use a 48³ visualization grid. Density volumes interpolate the 32³ histogram cells to points for rendering. The opacity slider affects the volume only. A fixed colour range applies to the chosen field and component across frames and representations. **Automatic** restores the current data range. Particle and field palettes are independent. Volume rendering and arrows run in the visualization process when their layer is visible.

- **Diagnostics** plots the selected bunch against time (ns), reference path (m) or completed step. Check any combination of the deck’s observables. Choose one, two or three chart columns. Drag the drawer’s left edge to change its width, or focus the edge and use the arrow keys. Scroll inside the drawer to see more charts. Under **History**, choose **Entire history** or **Last N samples** (default 512). Enter a positive whole number and press Enter or leave the field to apply it to every chart. N counts recorded samples for the selected bunch. The window advances as new samples arrive. Switching to **Entire history** includes earlier samples recorded while the drawer was closed. Rank zero writes all requested samples to the session’s `diagnostics.csv` independently of `STATDUMPFREQ`. OPALX reuses the global moments computed by tracking. In per-particle charge mode it sums the live charges across MPI ranks when charge is requested.
- **Top view** shows the laboratory beamline from above, with z horizontal and x vertical in metres. The legend identifies the element types drawn on the map. The blue dot marks the selected bunch’s moving frame origin at the displayed Live step. The map uses the geometry and initial element types from the profile and also works with the 3D camera set to **None**. Runs without geometry still show the frame coordinates.
- **Bunch** chooses the particle container. **Beam** and **Beamline** remember their camera positions. **None** hides both 3D panes while diagnostics, playback and steering stay available. Selecting a view restores it at the current step. Each visible view has its own **Follow bunch** checkbox. Both cameras start with **Follow bunch** checked. Check a box to centre that camera on the bunch at its current angle and zoom. Clear it to keep that camera fixed in the laboratory as particles pass. **Both** shows both checkboxes and retains the same settings when you switch back to a single view. **Pause** stops tracking at a Live callback.
- In **Layers**, use **Particles** and **Field layer** to show or hide each independently. The browser can colour particles by an available point attribute. The Cartesian PIC3D electric field is available for bunch 0 when that solver is active. Choose magnitude or X, Y or Z. Where the profile publishes particle positions and charges, **Binned charge density** displays signed charge per cubic metre on a 32³ histogram spanning the selected bunch. Cell volumes integrate to the represented charge. A bunch with zero extent has no density slice.
- **Geometry rendering** in **Beamline Visualization → Overall** offers Surface, Wireframe (contours for generated models, mesh edges for other models) and Hidden. Enable **Change style after bunch passage** to choose a second style. In the default **Continuous** mode a plane perpendicular to the selected bunch’s forward axis cuts through each mesh on every Live frame. Geometry ahead uses **Geometry rendering** and geometry behind uses **After passage**. Choose **Hidden** behind the plane to progressively uncover the bunch, or **Wireframe** to retain the upstream outlines. The plane follows the midpoint of the bunch’s longitudinal bounds. **Entrance** and **Exit** switch whole elements at their projected near or far face. This is a spatial comparison on each displayed frame. On folded beamlines it can classify nearby branches differently from their order along the reference orbit.
- **Particle trails** starts unchecked by default. Enable it in **Particle Visualization** and choose an exact count (default 24, limited to the available particles) or a percentage of the current bunch, rounded up. Set the length in observed Live frames (default 64). Sampling uses a repeatable priority per particle ID across ranks. Emission and losses can change which IDs qualify. A missing observation breaks that particle’s line. Positions are recorded in laboratory coordinates and drawn in the current bunch frame in both panes. After enabling trails, continue for at least two Live frames. **Fit bunch and trails** includes the recorded path in the bunch camera. The toolbar **Fit** still frames the bunch itself. Each line fades toward its older end. It follows the solid particle colour or uses the particle palette and the scalar, vector component or magnitude recorded at each sample. The shared particle legend expands to include values observed while that quantity is selected. When you switch quantities, earlier samples without that quantity use the palette’s missing-value colour. Changing the count or percentage keeps recorded paths for IDs still selected. Newly selected IDs start at the current frame. You can hide and restore trails on a paused frame. Changing bunch or advancing while trails are off starts a new history. Shortening the length trims it immediately. Longer histories and larger samples use more viewer memory.
- **Capture** saves the visible camera in **Beam** or **Beamline**, and the two current cameras side by side in **Both**. **Save PNG** takes a snapshot. **Record** samples once per requested interval in completed tracking steps, up to 300 frames. Closing the last tab or ending tracking also stops the recording.
- **Capture history** lists this Live session’s snapshots and recordings by step, newest first. Pick an entry to preview it and download it. Movie playback and download rates are 5, 10 (default), 15, 24, 30 and 60 fps. FFmpeg encodes the captured frames once with VP9 and saves a WebM copy with new timestamps for each additional rate. The chosen rate changes the playback duration and preserves every captured frame.
- **Open gallery** opens the history in a separate tab. After tracking ends, open `data/catalyst/live-*/captures/index.html` directly in a browser. Keep the entire `captures/` folder together when copying the gallery. Each recording directory also contains the individual PNGs, `frames.csv`, the original `view.webm` at 10 fps and the other playback rates. Deck-controlled PNG extraction uses its own cadence and output directory.
- **Steering** lists the element selectors from the input deck. Choose an **Element**, then a **Parameter**, for example `GUN` followed by `VOLT (MV/m)` or `LAG (rad)`. Indexed occurrences and group selectors keep their full paths. The drawer shows the initial settings of the matched elements. **Apply** submits the draft. A separate tracker message gives the effective step and value after OPALX assigns it. An initially mixed group requires confirmation for its first common setting. The session’s `steering.csv` records applications and rejected batches.

## Steer beamline elements

Enable Live and name the controls in the input deck. In this example one control adjusts every QF in each CELL. The sextupole and solenoid have independent controls.

```text
OPTION, ENABLE_CATALYST_VIZ=TRUE;
CATALYST, PIPELINE="particles", LIVE_MODE="DESKTOP",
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

In ParaView, edit the selected steering proxy in **Properties** and click **Apply**. An accepted edit takes effect on the next tracking step. Magnetic settings use the element's existing field normalization and keep the installed geometry and configured field errors. The run applies edits in memory. To repeat the settings in a later simulation, put the updated values in the deck.

## Start a configured ParaView Live desktop

On a local workstation, choose `LIVE_MODE="DESKTOP"` to open one GUI for the run. This example fits the initial view to the particle bunch. The lattice overlay is enabled, so nearby geometry is visible as the bunch travels. A single camera fit also hides the camera caption.

```text
OPTION, ENABLE_CATALYST_VIZ=TRUE;
CATALYST, PIPELINE="particles", LIVE_MODE="DESKTOP",
          PNG=FALSE, PAUSE_AT="START", CAMERA_FIT="BEAM";
```

Run OPALX as usual. Rank zero opens ParaView and waits for its local listener before tracking starts. The desktop subscribes to the selected style’s particles, electric-field representation and transformed geometry as applicable. It takes its initial cameras from the simulation once data is available. Tracking pauses on the first Live frame. Rotate or zoom to inspect it, then choose **Catalyst → Continue** to resume. Set `PNG=TRUE` too if you want scheduled image files.

For `LIVE_MODE="MANUAL"`, start a Catalyst listener on port 22222. Autostart requires a graphical display on rank zero and the ParaView desktop executable. OPALX looks near `CATALYST_IMPLEMENTATION_PATHS` and then on `PATH`. Set `OPALX_PARAVIEW_EXECUTABLE` to select a specific executable. Each automatic session uses its own port and writes its startup log under `data/catalyst/live-*/paraview.log`.

The three bundled styles use the shared `Scene` class to publish the Live outputs and fitted cameras. Custom pipelines using that class inherit the bundled desktop presentation. Standalone Catalyst scripts with their own display logic can use manual Live.

## Camera fitting and PNG layouts

The bundled styles accept one fit or an ordered list. This example puts a close view of the bunch on the left and the visible lattice and bunch on the right.

```text
OPTION, ENABLE_CATALYST_VIZ=TRUE;
CATALYST, PIPELINE="particles", PNG=TRUE,
          EXTRACT_EVERY=10, CAMERA_FIT={"BEAM","SCENE"}, ZOOM=1;
```

| `CAMERA_FIT` | What the camera frames |
|---|---|
| `AUTO` (default) | The mesh when the field layer is visible, otherwise the particles, or the lattice for geometry alone. |
| `BEAM` | The bunch, even with the field layer visible. Requires a particle layer. |
| `SCENE` | The combined bounds of the visible particles, field representation and lattice. |

`SCENE` fits each PNG as the lattice moves in the bunch frame. Other PNG cameras and the initial Live cameras fit once when bounds become available. Older decks and presets can still use `STYLE` for `AUTO`.

Use `LAYOUT` on a named `CATALYST_PNG` to choose how many panels go in each row. This example puts two bunch views above a full-width beamline view.

```text
OPTION, ENABLE_CATALYST_VIZ=TRUE;
TRIPLE: CATALYST_PNG, CAMERA_FIT={"BEAM","BEAM","SCENE"},
    LAYOUT={2,1}, CAMERA_ANGLE={0,0,90,0,70,12},
    ZOOM={1.3,1,2.4}, RESOLUTION={1600,900};
CATALYST, PNG={TRIPLE}, EXTRACT_EVERY=6;
```

Row counts must be positive integers and add up to the number of camera fits. Rows have equal height and panels within a row have equal width. Fits, angles and zooms run left to right, then top to bottom. Omit `LAYOUT` for a single row. A visual preset can store the same arrangement as `"camera": {"fit": ["BEAM","BEAM","SCENE"], "layout": [2,1]}`. A named output can override that layout.

`RESOLUTION` applies to the entire PNG. By default, multiply the largest row count by 800 for the width and the number of rows by 600 for the height. For example, `{2,1}` defaults to 1600 × 1200 pixels.

`CAMERA_ANGLE={azimuth,elevation}` places the camera around the focal point in the bunch frame. Angles are in degrees. At `{0,0}` the camera looks downstream from −Z with +Y up. Increasing azimuth moves the camera toward −X. Positive elevation raises it toward +Y. Azimuth wraps around 360° and elevation ranges from −90° to 90°. The bundled default, **`{37,12}`**, shows the beamline receding to the upper right. Use `{90,0}` for a horizontal side view or `{180,-90}` to reproduce the former view from −Y with +Z up. The electric-field slice lies in the bunch X–Z plane. The former view looks straight at it, and a camera at zero elevation sees it edge-on.

One pair applies to every panel. To compare directions at the same scale, repeat the fit and supply one pair per panel. This example shows the oblique and side views together.

```text
CATALYST, CAMERA_FIT={"SCENE","SCENE"}, CAMERA_ANGLE={37,12,90,0};
```

`ZOOM` defaults to 1. A value of 2 shows half the original width and height at the focal plane. One number applies to every panel. To set a different magnification for each, use a corresponding list such as `ZOOM={2,1}`. The default `CAMERA_FIT="AUTO", ZOOM=1` produces one 800 × 600 image. Two fits produce one 1600 × 600 PNG per scheduled step.

Custom pipelines using the bundled `Scene` get these controls. Other scripts can consume the optional `--camera-fit`, `--zoom` and `--camera-angle=AZ,EL` arguments. OPALX sends the angle argument once per explicit pair. ParaView Live exposes simulation sources to the desktop, which manages its own cameras. The automatic desktop initializes those cameras from the simulation’s layout.

## Package layout

- [scene](opalx_viz/scene/) binds Catalyst channels and shared filters. [rendering](opalx_viz/rendering/) applies styles, cameras and legends. [png](opalx_viz/png/) writes scheduled images.
- [geometry](opalx_viz/geometry/) builds the laboratory model. Use [prepare_geometry.py](opalx_viz/geometry/prepare_geometry.py) to convert OPALX descriptions or check a supplied VTM.
- [live](opalx_viz/live/) manages the shared session and service. [desktop](opalx_viz/desktop/) launches ParaView and subscribes to the scene.
- [trame](opalx_viz/trame/) contains the browser application, [drawers](opalx_viz/trame/ui/), [feature lists](opalx_viz/trame/features/) and [view backends](opalx_viz/trame/views/). `OPALX_TRAME_VIEW=auto` uses the native view if available. Use `jpeg` to select the fallback.
- [profiles/opalx_scene.py](profiles/opalx_scene.py) preserves the old `from opalx_scene import Scene` for external scripts.

## Environment variables

| Variable | Default | Effect |
|---|---|---|
| `BUNCH_TRANSFORM_INVERSE` | `1` | `0` uses the published bunch-to-lab transform, `1` its inverse |
| `BUNCH_TRANSFORM_DEBUG` | unset | `1` appends per-execution diagnostics to `/tmp/bunch_transform_filter_debug.txt` |
| `OPALX_CATALYST_DUMP_SNAPSHOT` | `0` | `N` creates a VTPC snapshot extractor writing on iteration `N` and every `N`th after |
| `OPALX_CATALYST_LIVE_FREQ` | `1` | Throttles Catalyst live updates to every `N`th tracking step |
| `OPALX_CATALYST_FIELDS` | unset | `ON` exports field channels on the bunch mesh (see `CatalystTracking.cpp`) |

Set `BUNCH_TRANSFORM_DEBUG=1` before a run to append filter diagnostics
(dataset traversal, transform origins, leaf point counts) to
`/tmp/bunch_transform_filter_debug.txt`.
