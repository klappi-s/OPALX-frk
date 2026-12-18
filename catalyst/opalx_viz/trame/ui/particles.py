from opalx_viz.trame.domain import DOMAIN_MODES
from opalx_viz.rendering import FIELD_MODES, PALETTES, PARTICLE_STYLES
from trame.widgets import html
from .widgets import manual, choice, checkbox, slider, number_field


def style_drawer(app):
    with html.Fieldset(disabled=("display_step === null",)):
        html.Legend("Layers")
        for role, name in (("particles","Particles"), ("field","Field layer")):
            with html.Div(v_if=(f"layers.includes('{role}')",)):
                checkbox(name, f"visible.includes('{role}')", manual(app, app.visibility), f"['{role}', $event.target.checked]")
    with html.Fieldset(v_if=("layers.includes('particles')",)):
        html.Legend("Particles")
        choice("Particle rendering", "particle_style", PARTICLE_STYLES, manual(app, app.particle_style),
               "[$event.target.value,particle_size]")
        slider("Particle size", "particle_size", .25, 5, .25, manual(app, app.particle_style), "[particle_style,$event.target.value]")
        choice("Particle colour", "particle_color", "available_colors", manual(app, app.color_particles))
        with html.Label(v_if=("particle_color === 'Solid'",)):
            html.Span("Solid colour")
            html.Input(type="color",
                       change=(manual(app, app.solid_colour), "[$event.target.value]"),
                       raw_attrs=['aria-label="Solid colour"', 'v-applied-value="particle_rgb"'])
        with html.Div(v_if=("particle_components.length > 0",)):
            choice("Particle component","particle_component","particle_components",manual(app, app.color_particles),
                   "[particle_color,$event.target.value]")
        with html.Div(v_if=("particle_color !== 'Solid'",)):
            choice("Particle palette", "particle_palette", PALETTES, manual(app, app.palette), "['particles',$event.target.value]")
            with html.Fieldset(classes="op-particle-range"):
                html.Legend("Particle colour range")
                checkbox("Track current frame", "particle_range_mode === 'Frame'", manual(app, app.set_particle_range),
                         "[$event.target.checked ? 'Frame' : 'Hold']")
                checkbox("Track run range", "particle_range_mode === 'Run'", manual(app, app.set_particle_range),
                         "[$event.target.checked ? 'Run' : 'Hold']", disabled="!has_run_ranges")
                html.Button("Fit current frame now", click=(manual(app, app.set_particle_range), "['Fit']"),
                            title="Fit the current particle values and hold these limits", disabled=("!points",))
                html.Div("{{ particle_limits.map(v => Number(v.toPrecision(6))).join(' … ') }}",
                         v_if=("particle_limits",), classes="op-readout", raw_attrs=['aria-label="Particle colour limits"'])
        checkbox("Show particle losses", "loss_on", manual(app, app.losses_enabled))
        html.Div("{{ loss_count }} loss {{ loss_count === 1 ? 'marker' : 'markers' }}", v_if=("loss_on",),
                 classes="op-readout", raw_attrs=['aria-label="Loss markers"'])
        with html.Div(v_if=("has_ids",)):
            checkbox("Particle trails", "trail_on", manual(app, app.trails_enabled))
            with html.Div(v_if=("trail_on",)):
                choice("Trail sample", "trail_mode", ("Count", "Percent"), manual(app, app.trail_settings),
                       "['trail_mode', $event.target.value]")
                with html.Div(v_if=("trail_mode === 'Count'",)):
                    number_field("Particle count", "trail_count", manual(app, app.trail_settings), min=0)
                with html.Div(v_else=True):
                    number_field("Particles (%)", "trail_percent", manual(app, app.trail_settings),
                                 step="any", min=0, max=100)
                number_field("Trail length (Live frames)", "trail_length", manual(app, app.trail_settings), min=2)
                html.Button("Fit bunch and trails", click=(manual(app, app.fit), "['particles',true]"),
                            disabled=("!trail_points || camera === 'None' || camera === 'Beamline'",))
                html.P("{{ trail_selected }} selected · {{ trail_points }} trail points")
                html.P("Continue tracking to build trails from new Live frames.", v_if=("paused && !trail_points && trail_selected",))
    with html.Fieldset(v_if=("domain_ranks > 0",)):
        html.Legend("Computational domain")
        choice("Domain outline", "domain_mode", DOMAIN_MODES, manual(app, app.domain_settings),
               "[$event.target.value, domain_rank]")
        with html.Label(v_if=("domain_mode === 'Single MPI rank'",)):
            html.Span("MPI rank (0–{{ domain_ranks - 1 }})")
            html.Input(type="number", min=0, max=("domain_ranks - 1",), step=1, required=True,
                       value=("domain_rank",), v_memo=("[domain_rank, domain_ranks]",),
                       raw_attrs=['aria-label="MPI rank"'], v_on_keydown_enter="$event.target.blur()",
                       change=(manual(app, app.domain_settings), "[domain_mode, $event.target.valueAsNumber]"),
                       v_on_change_capture="$event.target.validity.valid || ($event.target.value = domain_rank)")
        html.Button("Fit domain", v_if=("domain_mode !== 'Off'",), disabled=("camera === 'None'",),
                    click=(manual(app, app.fit_domain), "[split_pane]"))
    with html.Fieldset(v_if=("field_arrays.length && visible.includes('field')",)):
        html.Legend("Field")
        choice("Field", "field_array", "field_arrays", manual(app, app.color_field), "[$event.target.value,field_component]")
        with html.Label():
            html.Span("Field rendering")
            with html.Select(raw_attrs=['aria-label="Field rendering"'], change=(manual(app, app.field_mode),"[$event.target.value]")):
                for mode in FIELD_MODES:
                    html.Option(mode, value=mode, selected=(f"field_mode === '{mode}'",),
                                disabled=("field_array !== 'E_self'",) if mode == "Vector arrows" else False)
        with html.Div(v_if=("field_array === 'E_self'",)):
            choice("Component","field_component",["Magnitude","X","Y","Z"],manual(app, app.color_field),
                   "[field_array,$event.target.value]")
        with html.Div(v_if=("field_mode === 'Slice'",)):
            choice("Slice normal","slice_axis",["X","Y","Z"],manual(app, app.slice_settings),"[$event.target.value,slice_fraction]")
            slider("Slice position","slice_fraction",0,1,.01,manual(app, app.slice_settings),"[slice_axis,$event.target.value]")
        with html.Div(v_if=("field_mode === 'Volume'",)):
            slider("Volume opacity","volume_opacity",.05,1,.05,manual(app, app.opacity))
        choice("Field palette","field_palette", PALETTES, manual(app, app.palette),"['field',$event.target.value]")
        with html.Details(classes="op-range"):
            html.Summary("Colour range · {{ fixed_range ? 'Fixed' : 'Automatic' }}")
            with html.Div(classes="op-limits"):
                for key, label in (("range_low","Minimum"), ("range_high","Maximum")):
                    with html.Label():
                        html.Span(label)
                        html.Input(type="number", step="any", v_model_lazy=(key,),raw_attrs=[f'aria-label="{label}"'])
            html.Button("Set limits",click=(manual(app, app.field_range),"[false,range_low,range_high]"))
            html.Button("Automatic",click=(manual(app, app.field_range),"[true]"))
            html.P("{{ range_notice }}", role="status", v_if=("range_notice",))
