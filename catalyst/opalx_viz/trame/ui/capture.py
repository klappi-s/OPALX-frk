from trame.widgets import html
from trame_client.widgets.core import HtmlElement


def capture_drawer(app):
    html.Button("Save PNG",click=app.snapshot,disabled=("display_step === null || camera === 'None'",))
    with html.Fieldset(disabled=("recording",)):
        html.Legend("Recording")
        with html.Label():
            html.Span("Step interval")
            html.Input(type="number", min=1, max=10000, step=1, required=True, v_model_lazy=("record_interval",),
                       raw_attrs=['aria-label="Recording step interval"'], style="width:95px")
        with html.Label():
            html.Span("Maximum frames")
            html.Input(type="number", min=1, step=1, required=True, v_model_lazy=("record_max_frames",),
                       disabled=("record_unlimited",), style="width:95px", raw_attrs=['aria-label="Maximum frames"'])
        with html.Label(classes="op-check"):
            html.Input(type="checkbox", v_model=("record_unlimited",))
            html.Span("Unlimited")
        html.P("Each frame is saved as a PNG on disk.", v_if=("record_unlimited",))
    invalid = ("!Number.isSafeInteger(record_interval) || record_interval < 1 || record_interval > 10000 || "
               "(!record_unlimited && (!Number.isSafeInteger(record_max_frames) || record_max_frames < 1))")
    html.Button("Record", v_if=("!recording",),
                click=(app.record, "[record_interval, record_unlimited ? null : record_max_frames]"),
                disabled=("encoding || display_step === null || camera === 'None' || " + invalid,))
    html.Button("Stop recording",v_if=("recording",),click=app.end_recording)
    html.P("{{ encoding ? 'Encoding movie…' : capture_notice }}", role="status")
    HtmlElement("opalx-capture-history", raw_attrs=['base="captures/"', ':entries="JSON.stringify(capture_history)"'],
                v_memo=("[capture_history]",))
    html.A("Open gallery", href="captures/index.html", target="_blank", rel="noopener")
