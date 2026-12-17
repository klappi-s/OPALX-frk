from opalx_viz.rendering.geometry import GEOMETRY_STYLES
from trame.widgets import html
from .widgets import manual, choice, checkbox, slider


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
                           change=(manual(app, app.beamline_visibility), f"['{scope}', {key}, $event.target.checked]"),
                           raw_attrs=[f''':aria-label="'Show ' + {label}"'''])
                html.Strong("{{ " + label + " }}")
            if not by_type:
                html.Small("{{ item.type }}{{ hidden_types.includes(item.type) ? ' · hidden' : '' }}")
        with html.Label(classes="op-beam-opacity"):
            html.Span("Opacity")
            html.Input(type="range", min=0, max=1, step=.01,
                       change=(manual(app, app.beamline_opacity), f"['{scope}', {key}, $event.target.value]"),
                       raw_attrs=[f''':aria-label="{label} + ' opacity'"''', f'v-applied-value="{opacity}"'])
            html.Span("{{ Math.round(100 * (" + opacity + ")) }}%")
        with html.Label(classes="op-beam-colour"):
            html.Span("Colour")
            html.Input(type="color",
                       change=(manual(app, app.beamline_colour), f"['{scope}', {key}, $event.target.value]"),
                       raw_attrs=[f''':aria-label="{label} + ' colour'"''', f'v-applied-value="{colour}"'])
        with html.Div(classes="op-beam-reset"):
            html.Button("Inherit opacity", v_if=(f"{key} in {opacities}",),
                        click=(manual(app, app.beamline_opacity), f"['{scope}', {key}]"),
                        raw_attrs=[f''':aria-label="'Inherit opacity for ' + {label}"'''])
            html.Button("Reset colour" if by_type else "Inherit colour", v_if=(f"{key} in {colours}",),
                        click=(manual(app, app.beamline_colour), f"['{scope}', {key}]"),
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
                checkbox("Show beamline in Beam view", "geometry_in_beam", manual(app, app.geometry_visibility),
                         "['Bunch', $event.target.checked]")
                checkbox("Show beamline in Beamline view", "geometry_in_beamline", manual(app, app.geometry_visibility),
                         "['Beamline', $event.target.checked]")
                slider("Geometry opacity", "geometry_opacity", 0, 1, .01, manual(app, app.geometry_opacity))
                checkbox("Show element legend", "element_legend", manual(app, app.element_legend))
                choice("Geometry rendering", "geometry_style", GEOMETRY_STYLES, manual(app, app.geometry_settings),
                       "['geometry_style', $event.target.value]")
                checkbox("Change style after bunch passage", "passage", manual(app, app.geometry_settings),
                         "['passage', $event.target.checked]")
                with html.Div(v_if=("passage",)):
                    choice("After passage", "passed_style", GEOMETRY_STYLES, manual(app, app.geometry_settings),
                           "['passed_style', $event.target.value]")
                    choice("Passage mode", "crossing", ("Continuous", "Entrance", "Exit"), manual(app, app.geometry_settings),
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
