"""Controls and diagnostic chart for the OPALX Live browser."""
from trame.ui.vuetify3 import VAppLayout
from trame.widgets.vuetify3 import VIcon
from opalx_geometry import GEOMETRY_STYLES
from opalx_domain import DOMAIN_MODES
from opalx_rendering import FIELD_MODES, PALETTES, PARTICLE_STYLES
from trame.widgets import html
from trame.widgets import paraview as web
from trame_client.widgets.core import HtmlElement

UNITS = {"numParticles": "Particle count", "energy": "Mean kinetic energy (MeV)",
         "rms_x": "RMS transverse size σx (m)", "rms_y": "RMS transverse size σy (m)", "rms_s": "RMS bunch length (m)",
         "emit_x": "Normalized emittance x (m)", "emit_y": "Normalized emittance y (m)",
         "emit_s": "Normalized emittance z (m)",
         "charge": "Total charge (C)", "dE": "RMS energy spread (MeV)",
         "mean_x": "Centroid x (m)", "mean_y": "Centroid y (m)"}
AXES = {"t":"Time (ns)", "s":"Reference path (m)", "step":"Completed step"}


def choice(label, key, values, change, args="[$event.target.value]", disabled=None):
    with html.Label():
        html.Span(label)
        with html.Select(change=(change,args), disabled=(disabled,) if disabled else False, raw_attrs=[f'aria-label="{label}"']):
            if isinstance(values, str):
                html.Option("{{ item }}", v_for="item in " + values, value=("item",), selected=(f"{key} === item",))
            else:
                for value in values:
                    html.Option(value, value=value, selected=(f"{key} === '{value}'",))



def checkbox(label, checked, handler, args="[$event.target.checked]", disabled=None):
    with html.Label(classes="op-check"):
        html.Input(type="checkbox", checked=(checked,), change=(handler, args),
                   disabled=(disabled,) if disabled else False)
        html.Span(label)


def slider(label, key, lo, hi, step, handler, args="[$event.target.value]"):
    with html.Label():
        html.Span(label)
        html.Input(type="range", min=lo, max=hi, step=step,
                   raw_attrs=[f'aria-label="{label}"', f'v-slider-value="{key}"'], change=(handler, args))


def number_field(label, key, handler, step=1, **limits):
    with html.Label():
        html.Span(label)
        # Only a change to the applied setting should rewrite an unfinished keyboard edit.
        html.Input(type="number", value=(key,), v_memo=(f"[{key}]",), step=step, required=True,
                   raw_attrs=[f'aria-label="{label}"'], **limits,
                   v_on_keydown_enter="$event.target.blur()",
                   v_on_change_capture=f"$event.target.validity.valid || ($event.target.value = {key})",
                   change=(handler, f"['{key}', $event.target.valueAsNumber]"))


def style_drawer(app):
    with html.Fieldset(disabled=("display_step === null",)):
        html.Legend("Layers")
        for role, name in (("particles","Particles"), ("field","Field layer")):
            with html.Div(v_if=(f"layers.includes('{role}')",)):
                checkbox(name, f"visible.includes('{role}')", app.visibility, f"['{role}', $event.target.checked]")
    with html.Fieldset(v_if=("layers.includes('particles')",)):
        html.Legend("Particles")
        choice("Particle rendering", "particle_style", PARTICLE_STYLES, app.particle_style,
               "[$event.target.value,particle_size]")
        slider("Particle size", "particle_size", .25, 5, .25, app.particle_style, "[particle_style,$event.target.value]")
        choice("Particle colour", "particle_color", "available_colors", app.color_particles)
        with html.Label(v_if=("particle_color === 'Solid'",)):
            html.Span("Solid colour")
            html.Input(type="color", value=("particle_rgb",), v_memo=("[particle_rgb]",),
                       change=(app.solid_colour, "[$event.target.value]"),
                       raw_attrs=['aria-label="Solid colour"'])
        with html.Div(v_if=("particle_components.length > 0",)):
            choice("Particle component","particle_component","particle_components",app.color_particles,
                   "[particle_color,$event.target.value]")
        with html.Div(v_if=("particle_color !== 'Solid'",)):
            choice("Particle palette", "particle_palette", PALETTES, app.palette, "['particles',$event.target.value]")
            with html.Fieldset(classes="op-particle-range"):
                html.Legend("Particle colour range")
                checkbox("Track current frame", "particle_range_mode === 'Frame'", app.set_particle_range,
                         "[$event.target.checked ? 'Frame' : 'Hold']")
                checkbox("Track run range", "particle_range_mode === 'Run'", app.set_particle_range,
                         "[$event.target.checked ? 'Run' : 'Hold']", disabled="!has_run_ranges")
                html.Button("Fit current frame now", click=(app.set_particle_range, "['Fit']"),
                            title="Fit the current particle values and hold these limits", disabled=("!points",))
                html.Div("{{ particle_limits.map(v => Number(v.toPrecision(6))).join(' … ') }}",
                         v_if=("particle_limits",), classes="op-readout", raw_attrs=['aria-label="Particle colour limits"'])
        checkbox("Show particle losses", "loss_on", app.losses_enabled)
        html.Div("{{ loss_count }} loss {{ loss_count === 1 ? 'marker' : 'markers' }}", v_if=("loss_on",),
                 classes="op-readout", raw_attrs=['aria-label="Loss markers"'])
        with html.Div(v_if=("has_ids",)):
            checkbox("Particle trails", "trail_on", app.trails_enabled)
            with html.Div(v_if=("trail_on",)):
                choice("Trail sample", "trail_mode", ("Count", "Percent"), app.trail_settings,
                       "['trail_mode', $event.target.value]")
                with html.Div(v_if=("trail_mode === 'Count'",)):
                    number_field("Particle count", "trail_count", app.trail_settings, min=0)
                with html.Div(v_else=True):
                    number_field("Particles (%)", "trail_percent", app.trail_settings,
                                 step="any", min=0, max=100)
                number_field("Trail length (Live frames)", "trail_length", app.trail_settings, min=2)
                html.Button("Fit bunch and trails", click=(app.fit, "['particles',true]"),
                            disabled=("!trail_points || camera === 'None' || camera === 'Beamline'",))
                html.P("{{ trail_selected }} selected · {{ trail_points }} trail points")
                html.P("Continue tracking to build trails from new Live frames.", v_if=("paused && !trail_points && trail_selected",))
    with html.Fieldset(v_if=("domain_ranks > 0",)):
        html.Legend("Computational domain")
        choice("Domain outline", "domain_mode", DOMAIN_MODES, app.domain_settings,
               "[$event.target.value, domain_rank]")
        with html.Label(v_if=("domain_mode === 'Single MPI rank'",)):
            html.Span("MPI rank (0–{{ domain_ranks - 1 }})")
            html.Input(type="number", min=0, max=("domain_ranks - 1",), step=1, required=True,
                       value=("domain_rank",), v_memo=("[domain_rank, domain_ranks]",),
                       raw_attrs=['aria-label="MPI rank"'], v_on_keydown_enter="$event.target.blur()",
                       change=(app.domain_settings, "[domain_mode, $event.target.valueAsNumber]"),
                       v_on_change_capture="$event.target.validity.valid || ($event.target.value = domain_rank)")
        html.Button("Fit domain", v_if=("domain_mode !== 'Off'",), disabled=("camera === 'None'",),
                    click=(app.fit_domain, "[split_pane]"))
    with html.Fieldset(v_if=("field_arrays.length && visible.includes('field')",)):
        html.Legend("Field")
        choice("Field", "field_array", "field_arrays", app.color_field, "[$event.target.value,field_component]")
        with html.Label():
            html.Span("Field rendering")
            with html.Select(raw_attrs=['aria-label="Field rendering"'], change=(app.field_mode,"[$event.target.value]")):
                for mode in FIELD_MODES:
                    html.Option(mode, value=mode, selected=(f"field_mode === '{mode}'",),
                                disabled=("field_array !== 'E_self'",) if mode == "Vector arrows" else False)
        with html.Div(v_if=("field_array === 'E_self'",)):
            choice("Component","field_component",["Magnitude","X","Y","Z"],app.color_field,
                   "[field_array,$event.target.value]")
        with html.Div(v_if=("field_mode === 'Slice'",)):
            choice("Slice normal","slice_axis",["X","Y","Z"],app.slice_settings,"[$event.target.value,slice_fraction]")
            slider("Slice position","slice_fraction",0,1,.01,app.slice_settings,"[slice_axis,$event.target.value]")
        with html.Div(v_if=("field_mode === 'Volume'",)):
            slider("Volume opacity","volume_opacity",.05,1,.05,app.opacity)
        choice("Field palette","field_palette", PALETTES, app.palette,"['field',$event.target.value]")
        with html.Details(classes="op-range"):
            html.Summary("Colour range · {{ fixed_range ? 'Fixed' : 'Automatic' }}")
            with html.Div(classes="op-limits"):
                for key, label in (("range_low","Minimum"), ("range_high","Maximum")):
                    with html.Label():
                        html.Span(label)
                        html.Input(type="number", step="any", v_model_lazy=(key,),raw_attrs=[f'aria-label="{label}"'])
            html.Button("Set limits",click=(app.field_range,"[false,range_low,range_high]"))
            html.Button("Automatic",click=(app.field_range,"[true]"))
            html.P("{{ range_notice }}", role="status", v_if=("range_notice",))


def beamline_rows(app, scope):
    by_type = scope == "type"
    loop = "kind in Object.keys(type_defaults)" if by_type else "item in elements"
    key = "kind" if by_type else "item.key"
    label = "kind" if by_type else "item.label"
    kind = "kind" if by_type else "item.type"
    hidden = "hidden_types" if by_type else "hidden_elements"
    opacities = "type_opacities" if by_type else "element_opacities"
    colours = "type_colours" if by_type else "individual_colours"
    opacity = "type_opacities[kind] ?? geometry_opacity" if by_type else \
              "element_opacities[item.key] ?? type_opacities[item.type] ?? geometry_opacity"
    colour = f"type_colours[{kind}] ?? type_defaults[{kind}] ?? '#b8c7d9'"
    if not by_type:
        colour = "individual_colours[item.key] ?? " + colour

    with html.Div(v_for=loop, key=(key,), classes="op-beam-item"):
        with html.Div(classes="op-beam-heading"):
            with html.Label(classes="op-check"):
                html.Input(type="checkbox", checked=(f"!{hidden}.includes({key})",),
                           change=(app.beamline_visibility, f"['{scope}', {key}, $event.target.checked]"),
                           raw_attrs=[f''':aria-label="'Show ' + {label}"'''])
                html.Strong("{{ " + label + " }}")
            if not by_type:
                html.Small("{{ item.type }}{{ hidden_types.includes(item.type) ? ' · hidden' : '' }}")
        with html.Label(classes="op-beam-opacity"):
            html.Span("Opacity")
            html.Input(type="range", min=0, max=1, step=.01,
                       change=(app.beamline_opacity, f"['{scope}', {key}, $event.target.value]"),
                       raw_attrs=[f''':aria-label="{label} + ' opacity'"''', f'v-slider-value="{opacity}"'])
            html.Span("{{ Math.round(100 * (" + opacity + ")) }}%")
        with html.Label(classes="op-beam-colour"):
            html.Span("Colour")
            html.Input(type="color", value=(colour,),
                       change=(app.beamline_colour, f"['{scope}', {key}, $event.target.value]"),
                       raw_attrs=[f''':aria-label="{label} + ' colour'"'''])
        with html.Div(classes="op-beam-reset"):
            html.Button("Inherit opacity", v_if=(f"{key} in {opacities}",),
                        click=(app.beamline_opacity, f"['{scope}', {key}]"),
                        raw_attrs=[f''':aria-label="'Inherit opacity for ' + {label}"'''])
            html.Button("Reset colour" if by_type else "Inherit colour", v_if=(f"{key} in {colours}",),
                        click=(app.beamline_colour, f"['{scope}', {key}]"),
                        raw_attrs=[f''':aria-label="'Reset colour for ' + {label}"'''])


def beamline_drawer(app):
    html.P("No beamline geometry is available in this run.", v_if=("!layers.includes('overlay')",))
    with html.Div(v_else=True):
        with html.Div(classes="op-beam-tabs", raw_attrs=['role="group"', 'aria-label="Beamline settings scope"']):
            for tab in ("Overall", "By type", "By element"):
                html.Button(tab, click=f"beamline_tab = '{tab}'",
                            raw_attrs=[f''':aria-pressed="beamline_tab === '{tab}'"'''])
        with html.Fieldset(classes="op-beam-settings"):
            with html.Div(v_if=("beamline_tab === 'Overall'",)):
                checkbox("Show beamline in Beam view", "geometry_in_beam", app.geometry_visibility,
                         "['Bunch', $event.target.checked]")
                checkbox("Show beamline in Beamline view", "geometry_in_beamline", app.geometry_visibility,
                         "['Beamline', $event.target.checked]")
                slider("Geometry opacity", "geometry_opacity", 0, 1, .01, app.geometry_opacity)
                checkbox("Show element legend", "element_legend", app.element_legend)
                choice("Geometry rendering", "geometry_style", GEOMETRY_STYLES, app.geometry_settings,
                       "['geometry_style', $event.target.value]")
                checkbox("Change style after bunch passage", "passage", app.geometry_settings,
                         "['passage', $event.target.checked]")
                with html.Div(v_if=("passage",)):
                    choice("After passage", "passed_style", GEOMETRY_STYLES, app.geometry_settings,
                           "['passed_style', $event.target.value]")
                    choice("Passage mode", "crossing", ("Continuous", "Entrance", "Exit"), app.geometry_settings,
                           "['crossing', $event.target.value]")
                    html.P("{{ crossing_count }} intersected · {{ passed_count }} fully passed",
                           v_if=("crossing === 'Continuous'",))
                    html.P("{{ passed_count }} of {{ elements.length }} elements passed.", v_else=True)
            with html.Div(v_else=True):
                html.P("Beamline geometry is hidden in both views.", v_if=("!geometry_in_beam && !geometry_in_beamline",))
                with html.Div(v_if=("beamline_tab === 'By type'",)):
                    html.P("This model has no element-type labels. Use By element to style its blocks.",
                           v_if=("!Object.keys(type_defaults).length",))
                    beamline_rows(app, "type")
                with html.Div(v_else=True):
                    beamline_rows(app, "element")


def capture_drawer(app):
    html.Button("Save PNG",click=app.snapshot,disabled=("display_step === null || camera === 'None'",))
    with html.Label():
        html.Span("Every")
        html.Input(type="number",min=1,max=10000,v_model_lazy=("record_interval",),
                   raw_attrs=['aria-label="Recording step interval"'],style="width:58px")
        html.Span("steps")
    html.Button("Record",v_if=("!recording",),click=(app.record,"[record_interval]"),
                disabled=("encoding || display_step === null || camera === 'None'",))
    html.Button("Stop recording",v_if=("recording",),click=app.end_recording)
    html.P("{{ encoding ? 'Encoding movie…' : capture_notice }}", role="status")
    HtmlElement("opalx-capture-history", raw_attrs=['base="captures/"', ':entries="JSON.stringify(capture_history)"'],
                v_memo=("[capture_history]",))
    html.A("Open gallery", href="captures/index.html", target="_blank", rel="noopener")


def steering_drawer(app):
    with html.Label():
        html.Span("Element")
        with html.Select(v_model=("steering_element",), raw_attrs=['aria-label="Element"'],
                         change="selected = steering_groups[$event.target.value][0].key"):
            html.Option("{{ element }}", v_for="(options, element) in steering_groups", key=("element",), value=("element",))
    with html.Label():
        html.Span("Parameter")
        with html.Select(v_model=("selected",), raw_attrs=['aria-label="Element parameter"']):
            html.Option("{{ p.label }}", v_for="p in steering_groups[steering_element]", key=("p.key",), value=("p.key",))
    # Wait for the selected proxy's setpoint and confirmation state before accepting an edit.
    with html.Div(v_if=("selected && selected === loaded_parameter",), key=("selected",)):
        html.P("{{ members }}")
        html.Input(type="number",step="any",v_model_lazy=("value",),raw_attrs=['aria-label="Setpoint"'])
        with html.Label(v_if=("needs_confirmation",)):
            html.Input(type="checkbox",v_model=("confirmed",))
            html.Span("Set all matched elements")
        html.Button("Apply",click=(app.apply,"[selected,value,confirmed]"),
                    disabled=("needs_confirmation && !confirmed",))
        html.P("{{ notice }}", role="status")
    html.P("{{ tracker_notice }}", role="status")


def diagnostics_drawer():
    with html.Section(id="op-diagnostics", v_show=("diagnostics_open",), classes="op-right-section",
                      raw_attrs=['aria-label="Diagnostics"']):
        with html.Div(classes="op-side-title"):
            html.H2("Diagnostics")
            html.Button("×", click="diagnostics_open = false", title="Close diagnostics",
                        raw_attrs=['aria-label="Close diagnostics"'])
        with html.Div(classes="op-diag-scroll"):
            html.P("Diagnostics disabled in the input deck", v_if=("!diagnostics_enabled",))
            with html.Div(v_else=True):
                start = "history_mode === 'Entire history' ? 0 : Math.max(0, sample_count - sample_limit)"
                html.P("Bunch {{ bunch }} · Showing {{ sample_count - (" + start + ") }} of {{ sample_count }} samples",
                       classes="op-readout", raw_attrs=['aria-label="Displayed diagnostic samples"'])
                with html.Div(classes="op-diag-options"):
                    with html.Label():
                        html.Span("History")
                        with html.Select(v_model=("history_mode",), raw_attrs=['aria-label="Diagnostic history"']):
                            html.Option("Entire history", value="Entire history")
                            html.Option("Last N samples", value="Last N samples")
                    with html.Label(v_if=("history_mode === 'Last N samples'",)):
                        html.Span("Samples")
                        html.Input(type="number", min=1, step=1, required=True, value=("sample_limit",),
                                   v_memo=("[sample_limit]",), raw_attrs=['aria-label="Diagnostic sample limit"'],
                                   v_on_keydown_enter="$event.target.blur()",
                                   v_on_change="$event.target.validity.valid && Number.isSafeInteger($event.target.valueAsNumber) "
                                               "? (sample_limit = $event.target.valueAsNumber) : ($event.target.value = sample_limit)")
                    with html.Label():
                        html.Span("Horizontal axis")
                        with html.Select(v_model=("axis",), raw_attrs=['aria-label="Horizontal axis"']):
                            for key, label in AXES.items():
                                html.Option(label, value=key)
                    with html.Label():
                        html.Span("Columns")
                        with html.Select(v_model=("columns",), raw_attrs=['aria-label="Chart columns"']):
                            for count in (1, 2, 3):
                                html.Option(str(count), value=(str(count),))
                with html.Fieldset(classes="op-observables"):
                    html.Legend("Observables")
                    with html.Label(v_for="key in observables", key=("key",), classes="op-check"):
                        html.Input(type="checkbox", v_model=("selected_observables",), value=("key",))
                        html.Span("{{ units[key] || key }}")
                html.P("Waiting for diagnostic columns…", v_if=("!observables.length",))
                html.P("Select an observable to plot.", v_if=("observables.length && !selected_observables.length",))
                with html.Div(v_if=("diagnostics_open",), classes="op-charts",
                              style=("{'--columns': columns}",)):
                    HtmlElement("opalx-chart", v_for="key in observables.filter(k => selected_observables.includes(k))",
                                key=("[bunch, axis, key].join(':')",),
                                raw_attrs=[':bunch="bunch"', ':observable="key"', ':axis="axis"',
                                           f':start="{start}"', ':stop="sample_count"',
                                           ':xlabel="axes[axis]"', ':ylabel="units[key] || key"'])


def right_drawer():
    with html.Aside(id="op-right", v_show=("diagnostics_open || top_view_open",), classes="op-right",
                    raw_attrs=['aria-label="Run monitors"', ':class="{stacked: diagnostics_open && top_view_open, first: top_view_first}"']):
        HtmlElement("opalx-splitter")
        diagnostics_drawer()
        with html.Section(id="op-top-view", v_show=("top_view_open",), classes="op-right-section op-top-view",
                          raw_attrs=['aria-label="Top view"']):
            with html.Div(classes="op-side-title"):
                html.H2("Top view")
                order_label = "top_view_first ? 'Move below diagnostics' : 'Move above diagnostics'"
                with html.Button(v_if=("diagnostics_open",), click="top_view_first = !top_view_first",
                                 classes="op-map-order", title=(order_label,), raw_attrs=[f':aria-label="{order_label}"']):
                    VIcon("{{ top_view_first ? 'mdi-arrow-down' : 'mdi-arrow-up' }}", size=17)
                html.Button("×", click="top_view_open = false", title="Close top view",
                            raw_attrs=['aria-label="Close top view"'])
            HtmlElement("opalx-top-view", v_if=("top_view_open",),
                        raw_attrs=[':lattice="top_view_map"', ':position="top_view_position"',
                                   ':bunch="bunch"', ':notice="top_view_notice"'])


def scene(app):
    def pane(role, visible, label):
        select = f"camera === 'Both' && (split_pane = '{role}')"
        current = f"camera === 'Both' && split_pane === '{role}'"
        return html.Div(v_if=(visible,), classes="op-stage", tabindex=("camera === 'Both' ? 0 : null",),
                        raw_attrs=['role="region"', f':aria-label="{label}"', f':aria-current="{current} ? true : null"'],
                        v_on_pointerdown_capture=select, v_on_focusin=select)

    with html.Div(classes="op-panes"):
        with pane("Bunch", "camera !== 'None'", "camera === 'Beamline' ? 'Beamline view' : 'Beam view'"):
            app.viewport = web.VtkRemoteView(app.view, interactive_ratio=.65)
        with pane("Beamline", "camera === 'Both'", "'Beamline view'"):
            app.overview_widget = web.VtkRemoteView(app.overview, interactive_ratio=.65)

def make_ui(app, server):
    server.state.units = UNITS
    server.state.axes = AXES
    with VAppLayout(server):
        with html.Div(classes="op-shell"):
            with html.Header():
                with html.Div(classes="op-menubar"):
                    html.Strong("OPALX Live", classes="op-title")
                    with html.Nav(raw_attrs=['aria-label="Tools"']):
                        for name, icon in (("Particle Visualization","mdi-tune-variant"), ("Beamline Visualization","mdi-magnet"),
                                           ("Steering","mdi-knob"),
                                           ("Capture","mdi-camera-outline"),):
                            with html.Button(click=(app.open_drawer,f"['{name}']"), title=name,
                                             raw_attrs=[f':aria-expanded="drawer_open && drawer === \'{name}\'"',
                                                        'aria-controls="op-drawer"']):
                                VIcon(icon, size=17)
                                html.Span(name)
                        with html.Button(click="diagnostics_open = !diagnostics_open", title="Diagnostics",
                                         raw_attrs=[':aria-expanded="diagnostics_open"', 'aria-controls="op-diagnostics"']):
                            VIcon("mdi-chart-line", size=17)
                            html.Span("Diagnostics")
                        with html.Button(click="top_view_open = !top_view_open", title="Top view",
                                         raw_attrs=[':aria-expanded="top_view_open"', 'aria-controls="op-top-view"']):
                            VIcon("mdi-map-outline", size=17)
                            html.Span("Top view")
                    html.Span("{{ status }}",classes="op-status",raw_attrs=['role="status"'])
                with html.Div(classes="op-tools", raw_attrs=['role="toolbar"', 'aria-label="Playback and camera"']):
                    with html.Button(click=(app.pause,"[!paused]"), disabled=("step === null",),classes="op-play"):
                        VIcon("{{ paused ? 'mdi-play' : 'mdi-pause' }}",size=17)
                        html.Span("{{ paused ? 'Continue' : 'Pause' }}")
                    with html.Div(classes="op-camera",raw_attrs=['role="group"','aria-label="Camera framing"']):
                        for name in ("None", "Bunch", "Beamline", "Both"):
                            title = {"None": "Hide both 3D views", "Both": "Bunch and beamline side by side"}.get(name, name)
                            html.Button("Beam" if name == "Bunch" else name, click=(app.camera, f"['{name}']"), title=title,
                                        disabled=("display_step === null" +
                                                  (" || !layers.includes('overlay')" if name in ("Beamline", "Both") else ""),),
                                        raw_attrs=[f':aria-pressed="camera === \'{name}\'"'])
                    with html.Div(v_if=("camera === 'Bunch' || camera === 'Both'",)):
                        checkbox("Follow bunch (Beam)", "follow_beam", app.follow,
                                 "['Bunch', $event.target.checked]", disabled="!points")
                    with html.Div(v_if=("camera === 'Beamline' || camera === 'Both'",)):
                        checkbox("Follow bunch (Beamline)", "follow_beamline", app.follow,
                                 "['Beamline', $event.target.checked]", disabled="!points")
                    html.Button("Fit", click=app.fit_views, classes="op-fit",
                                title="Refit each visible camera to its subject",
                                disabled=("display_step === null || camera === 'None'",))
                    with html.Div(v_if=("camera === 'Both'",)):
                        checkbox("Couple camera angles", "coupled", app.couple_angles, "[$event.target.checked, split_pane]")
                    pane_directions = "camera === 'Both' && split_pane === 'Beamline' ? overview_directions : primary_directions"
                    with html.Div(classes="op-camera op-directions", v_for=(f"directions in [camera === 'None' ? {{}} : {pane_directions}]",),
                                  raw_attrs=['role="group"', 'aria-label="Camera direction"']):
                        for axis in ("X", "Y", "Z", "Oblique"):
                            side = f"directions.{axis}"
                            front = "the deck angle" if axis == "Oblique" else f"+{axis}"
                            back = "the mirrored deck angle" if axis == "Oblique" else f"−{axis}"
                            title = (f"{side} === 1 ? 'Viewing from {front}. Click to view from {back}.' : "
                                     f"{side} === -1 ? 'Viewing from {back}. Click to view from {front}.' : 'View from {front}.'")
                            html.Button(axis, click=(app.direction, f"['{axis}', split_pane]"), title=(title,),
                                        raw_attrs=[f':aria-pressed="!!{side}"', f':data-side="{side}"'],
                                        disabled=("display_step === null || camera === 'None'",))
                    with html.Div(v_if=("bunches.length > 1",)):
                        choice("Bunch","bunch","bunches",app.set_bunch)
                    html.Span("Step {{ step ?? '—' }} · {{ points }} particles",classes="op-readout")
            with html.Div(classes="op-workspace", raw_attrs=[':class="{closed: !drawer_open}"']):
                with html.Aside(id="op-drawer",v_show=("drawer_open",),classes="op-side"):
                    with html.Div(classes="op-side-title"):
                        html.H2("{{ drawer }}")
                        html.Button("×",click="drawer_open = false",title="Close drawer",
                                    raw_attrs=['aria-label="Close drawer"'])
                    with html.Div(v_show=("drawer === 'Particle Visualization'",)):
                        style_drawer(app)
                    with html.Div(v_if=("drawer === 'Beamline Visualization' && drawer_open",)):
                        beamline_drawer(app)
                    with html.Div(v_show=("drawer === 'Steering'",)):
                        html.P("No steerable elements selected in the input deck.",v_if=("!steering_element",))
                        with html.Div(v_if=("steering_element",)):
                            steering_drawer(app)
                    with html.Div(v_show=("drawer === 'Capture'",)):
                        capture_drawer(app)
                with html.Main(classes="op-main"):
                    scene(app)
                right_drawer()
