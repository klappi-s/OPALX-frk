from trame.ui.vuetify3 import VAppLayout
from trame.widgets.vuetify3 import VIcon
from trame.widgets import html
from opalx_viz.trame.views import web
from .widgets import manual, choice, checkbox
from .particles import style_drawer
from .beamline import beamline_drawer
from .capture import capture_drawer
from .steering import steering_drawer
from .diagnostics import UNITS, AXES, right_drawer


def scene(app):
    def pane(role, visible, label):
        select = f"camera === 'Both' && (split_pane = '{role}')"
        current = f"camera === 'Both' && split_pane === '{role}'"
        return html.Div(v_if=(visible,), classes="op-stage", tabindex=("camera === 'Both' ? 0 : null",),
                        raw_attrs=['role="region"', f':aria-label="{label}"', f':aria-current="{current} ? true : null"'],
                        v_on_pointerdown_capture=select, v_on_focusin=select)

    with html.Div(classes="op-panes"):
        with pane("Bunch", "camera !== 'None'", "camera === 'Beamline' ? 'Beamline view' : 'Beam view'"):
            html.Span("{{ time_label }}", v_if=("time_label",), classes="op-time")
            app.viewport = web.VtkRemoteView(app.view, interactive_ratio=.65)
        with pane("Beamline", "camera === 'Both'", "'Beamline view'"):
            app.overview_widget = web.VtkRemoteView(app.overview, interactive_ratio=.65)

def settings_menu(app):
    with html.Div(classes="op-presets"):
        with html.Select(change=(app.settings.level, "[$event.target.value]"), title="Feature level",
                         raw_attrs=['aria-label="Feature level"', ':value="feature_level"']):
            html.Option("{{ level }}", v_for=("level in feature_levels",), raw_attrs=[':value="level"'])
        with html.Select(change=(app.settings.apply, "[$event.target.value]"), title="Visualization preset",
                         raw_attrs=['aria-label="Visualization preset"', ':value="visual_preset"']):
            html.Option("Custom", value="Custom", disabled=True, selected=("visual_preset === 'Custom'",))
            html.Option("{{ item.reason ? item.name + ' — ' + item.reason : item.name }}",
                        v_for=("item in preset_items",), selected=("item.name === visual_preset",), raw_attrs=[':value="item.name"',
                            ':disabled="!!item.reason"', ':title="item.reason"'])
        html.Button("Reapply", click=(app.settings.apply, "[last_preset]"), title="Restore selected preset",
                    disabled=("!last_preset || !preset_items.some(i => i.name === last_preset && !i.reason)",))
        html.Button("Stop recording", click=app.end_recording,
                    v_if=("recording && !(drawer_open && drawer === 'Capture')",))


def make_ui(app, server):
    server.state.trame__title = "OPALX Live"
    server.state.units = UNITS
    server.state.axes = AXES
    with VAppLayout(server):
        with html.Div(classes="op-shell"):
            with html.Header():
                with html.Div(classes="op-menubar"):
                    with html.Strong(classes="op-title"):
                        html.Img(src="opalx-browser/opalx-logo-white.png", alt="OPALX")
                        html.Span("Live")
                    with html.Nav(raw_attrs=['aria-label="Tools"']):
                        for name, icon in (("Particle Visualization","mdi-tune-variant"), ("Beamline Visualization","mdi-magnet"),
                                           ("Steering","mdi-knob"),
                                           ("Capture","mdi-camera-outline"),):
                            show = f"features.includes('{name.lower()}')" if name in ("Steering", "Capture") else "true"
                            with html.Button(v_if=(show,), click=(app.open_drawer,f"['{name}']"), title=name,
                                             raw_attrs=[f':aria-expanded="drawer_open && drawer === \'{name}\'"',
                                                        'aria-controls="op-drawer"']):
                                VIcon(icon, size=17)
                                html.Span(name)
                        with html.Button(v_if=("features.includes('diagnostics')",), click="diagnostics_open = !diagnostics_open", title="Diagnostics",
                                         raw_attrs=[':aria-expanded="diagnostics_open"', 'aria-controls="op-diagnostics"']):
                            VIcon("mdi-chart-line", size=17)
                            html.Span("Diagnostics")
                        with html.Button(click="top_view_open = !top_view_open", title="Top view",
                                         raw_attrs=[':aria-expanded="top_view_open"', 'aria-controls="op-top-view"']):
                            VIcon("mdi-map-outline", size=17)
                            html.Span("Top view")
                    settings_menu(app)
                    html.Span("{{ status }}",classes="op-status",raw_attrs=['role="status"'])
                with html.Div(classes="op-tools", raw_attrs=['role="toolbar"', 'aria-label="Playback and camera"']):
                    with html.Button(click=(app.pause,"[!paused]"), disabled=("step === null",),classes="op-play"):
                        VIcon("{{ paused ? 'mdi-play' : 'mdi-pause' }}",size=17)
                        html.Span("{{ paused ? 'Continue' : 'Pause' }}")
                    with html.Div(classes="op-camera",raw_attrs=['role="group"','aria-label="Camera framing"']):
                        for name in ("None", "Bunch", "Beamline", "Both"):
                            title = {"None": "Hide both 3D views", "Both": "Bunch and beamline side by side"}.get(name, name)
                            html.Button("Beam" if name == "Bunch" else name, click=(manual(app, app.camera), f"['{name}']"), title=title,
                                        disabled=("display_step === null" +
                                                  (" || !layers.includes('overlay')" if name in ("Beamline", "Both") else ""),),
                                        raw_attrs=[f':aria-pressed="camera === \'{name}\'"'])
                    with html.Div(v_if=("camera === 'Bunch' || camera === 'Both'",)):
                        checkbox("Follow bunch (Beam)", "follow_beam", app.follow,
                                 "['Bunch', $event.target.checked]", disabled="!points")
                    with html.Div(v_if=("camera === 'Beamline' || camera === 'Both'",)):
                        checkbox("Follow bunch (Beamline)", "follow_beamline", app.follow,
                                 "['Beamline', $event.target.checked]", disabled="!points")
                    html.Button("Fit", click=manual(app, app.fit_views), classes="op-fit",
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
                            html.Button(axis, click=(manual(app, app.direction), f"['{axis}', split_pane]"), title=(title,),
                                        raw_attrs=[f':aria-pressed="!!{side}"', f':data-side="{side}"'],
                                        disabled=("display_step === null || camera === 'None'",))
                    with html.Div(v_if=("bunches.length > 1",)):
                        choice("Bunch","bunch","bunches",app.set_bunch)
                    html.Span("Step {{ step ?? '—' }} · {{ points }} particles{{ simulation_time ? ' · ' + simulation_time : '' }}",classes="op-readout")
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
                    with html.Div(v_if=("features.includes('steering') && drawer === 'Steering'",)):
                        html.P("No steerable elements selected in the input deck.",v_if=("!steering_element",))
                        with html.Div(v_if=("steering_element",)):
                            steering_drawer(app)
                    with html.Div(v_if=("features.includes('capture') && drawer === 'Capture'",)):
                        capture_drawer(app)
                with html.Main(classes="op-main"):
                    scene(app)
                right_drawer()
