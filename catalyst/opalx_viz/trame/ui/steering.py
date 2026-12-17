from trame.widgets import html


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
        html.Button("Apply",click=(app.steering.apply,"[selected,value,confirmed]"),
                    disabled=("needs_confirmation && !confirmed",))
        html.P("{{ notice }}", role="status")
    html.P("{{ tracker_notice }}", role="status")
