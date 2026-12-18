from trame.widgets import html


def manual(app, handler):
    def edit(*args):
        app.settings.custom()
        return handler(*args)
    return edit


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
                   raw_attrs=[f'aria-label="{label}"', f'v-applied-value="{key}"'], change=(handler, args))


def number_field(label, key, handler, step=1, **limits):
    with html.Label():
        html.Span(label)
        # Only a change to the applied setting should rewrite an unfinished keyboard edit.
        html.Input(type="number", value=(key,), v_memo=(f"[{key}]",), step=step, required=True,
                   raw_attrs=[f'aria-label="{label}"'], **limits,
                   v_on_keydown_enter="$event.target.blur()",
                   v_on_change_capture=f"$event.target.validity.valid || ($event.target.value = {key})",
                   change=(handler, f"['{key}', $event.target.valueAsNumber]"))
