from trame.widgets.vuetify3 import VIcon
from trame.widgets import html
from trame_client.widgets.core import HtmlElement


UNITS = {"numParticles": "Particle count", "energy": "Mean kinetic energy (MeV)",
         "rms_x": "RMS transverse size σx (m)", "rms_y": "RMS transverse size σy (m)", "rms_s": "RMS bunch length (m)",
         "emit_x": "Normalized emittance x (m)", "emit_y": "Normalized emittance y (m)",
         "emit_s": "Normalized emittance z (m)",
         "charge": "Total charge (C)", "dE": "RMS energy spread (MeV)",
         "mean_x": "Centroid x (m)", "mean_y": "Centroid y (m)"}
AXES = {"t":"Time (ns)", "s":"Reference path (m)", "step":"Completed step"}


def diagnostics_drawer():
    with html.Section(id="op-diagnostics", v_if=("features.includes('diagnostics')",), v_show=("diagnostics_open",), classes="op-right-section",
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
