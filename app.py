"""playgraph authoring UI — a small Dash app.

Author or upload a YAML orchestration spec, validate it, generate the LangGraph
Python, and run the compiled graph right here to confirm it executes.

Run it with:

    pip install -e ".[ui]"
    python app.py

then open http://127.0.0.1:8050

NOTE: "Run graph" executes the generated Python in this process. It is a local
development tool meant for specs you author yourself; do not point it at
untrusted YAML.
"""

from __future__ import annotations

import base64
import importlib.util
import json
import sys
import tempfile
import traceback
import uuid
from pathlib import Path

from dash import Dash, Input, Output, State, ctx, dcc, html, no_update
from pydantic import ValidationError

import yaml

from playgraph import empty_state, generate
from playgraph.schema import GraphSpec

EXAMPLE_PATH = Path(__file__).resolve().parent / "examples" / "support_bot.yaml"

BLANK_TEMPLATE = """\
name: my_graph
description: ""

state:
  fields:
    messages:
      type: list
      reducer: add

nodes:
  - name: hello
    code: |
      return {"messages": ["hello world"]}

edges:
  - from: START
    to: hello
  - from: hello
    to: END
"""


def _spec_from_text(text: str) -> GraphSpec:
    data = yaml.safe_load(text)
    if data is None:
        raise ValueError("the editor is empty")
    return GraphSpec.model_validate(data)


def _run_graph(code: str, initial_state: dict):
    """Import the generated code as a real module and invoke its graph.

    A real module (rather than exec into a bare dict) is required so the State
    TypedDict has proper module globals — LangGraph resolves its annotations
    with typing.get_type_hints, which needs Annotated/operator importable.
    """
    modname = "playgraph_generated_" + uuid.uuid4().hex
    with tempfile.TemporaryDirectory() as tmpdir:
        path = Path(tmpdir) / f"{modname}.py"
        path.write_text(code)
        spec = importlib.util.spec_from_file_location(modname, path)
        module = importlib.util.module_from_spec(spec)
        sys.modules[modname] = module
        try:
            spec.loader.exec_module(module)
            graph = getattr(module, "graph", None)
            if graph is None:
                raise RuntimeError("generated module did not define 'graph'")
            return graph.invoke(initial_state)
        finally:
            sys.modules.pop(modname, None)


# ---------------------------------------------------------------------------
# Layout
# ---------------------------------------------------------------------------

_PANEL = {
    "whiteSpace": "pre-wrap",
    "fontFamily": "monospace",
    "fontSize": "13px",
    "background": "#0d1117",
    "color": "#c9d1d9",
    "padding": "12px",
    "borderRadius": "6px",
    "minHeight": "120px",
    "overflowX": "auto",
}

_BTN = {"marginRight": "8px", "padding": "8px 14px", "cursor": "pointer"}

app = Dash(__name__, title="playgraph")

app.layout = html.Div(
    style={"maxWidth": "1200px", "margin": "0 auto", "padding": "24px",
           "fontFamily": "system-ui, sans-serif"},
    children=[
        html.H2("playgraph — YAML → LangGraph"),
        html.P("Author or upload a spec, validate it, then generate and run "
               "the LangGraph code to confirm it executes."),
        html.Div(
            style={"display": "grid", "gridTemplateColumns": "1fr 1fr",
                   "gap": "20px"},
            children=[
                # ----- left: editor -----
                html.Div([
                    html.Div([
                        html.Button("Blank template", id="btn-blank", style=_BTN),
                        html.Button("Load example", id="btn-example", style=_BTN),
                        dcc.Upload(
                            id="upload",
                            children=html.Button("Upload .yaml", style=_BTN),
                            accept=".yaml,.yml",
                            style={"display": "inline-block"},
                        ),
                    ], style={"marginBottom": "8px"}),
                    dcc.Textarea(
                        id="editor",
                        value=BLANK_TEMPLATE,
                        style={"width": "100%", "height": "360px",
                               "fontFamily": "monospace", "fontSize": "13px"},
                    ),
                    html.Div([
                        html.Button("Validate", id="btn-validate", style=_BTN),
                        html.Button("Generate code", id="btn-generate", style=_BTN),
                        html.Button("Run graph", id="btn-run",
                                    style={**_BTN, "fontWeight": "bold"}),
                    ], style={"marginTop": "10px"}),
                    html.Label("Initial state (JSON, optional — blank uses an "
                               "empty state):",
                               style={"display": "block", "marginTop": "12px",
                                      "fontSize": "13px"}),
                    dcc.Textarea(
                        id="initial-state",
                        placeholder='{"messages": ["my invoice is wrong"]}',
                        style={"width": "100%", "height": "70px",
                               "fontFamily": "monospace", "fontSize": "13px"},
                    ),
                ]),
                # ----- right: output -----
                html.Div([
                    html.H4("Status"),
                    html.Div(id="status", style=_PANEL),
                    html.H4("Generated code"),
                    html.Div(id="code-out", style=_PANEL),
                    html.H4("Run output"),
                    html.Div(id="run-out", style=_PANEL),
                ]),
            ],
        ),
    ],
)


# ---------------------------------------------------------------------------
# Callbacks
# ---------------------------------------------------------------------------

@app.callback(
    Output("editor", "value"),
    Input("btn-blank", "n_clicks"),
    Input("btn-example", "n_clicks"),
    Input("upload", "contents"),
    prevent_initial_call=True,
)
def load_into_editor(_blank, _example, upload_contents):
    trigger = ctx.triggered_id
    if trigger == "btn-blank":
        return BLANK_TEMPLATE
    if trigger == "btn-example":
        return EXAMPLE_PATH.read_text()
    if trigger == "upload" and upload_contents:
        _header, b64 = upload_contents.split(",", 1)
        return base64.b64decode(b64).decode("utf-8")
    return no_update


def _ok(msg: str) -> html.Span:
    return html.Span(msg, style={"color": "#3fb950"})


def _err(msg: str) -> html.Span:
    return html.Span(msg, style={"color": "#f85149"})


@app.callback(
    Output("status", "children"),
    Output("code-out", "children"),
    Output("run-out", "children"),
    Input("btn-validate", "n_clicks"),
    Input("btn-generate", "n_clicks"),
    Input("btn-run", "n_clicks"),
    State("editor", "value"),
    State("initial-state", "value"),
    prevent_initial_call=True,
)
def handle_actions(_v, _g, _r, text, initial_state_text):
    trigger = ctx.triggered_id

    # Every action first needs a valid spec.
    try:
        spec = _spec_from_text(text or "")
    except (ValidationError, ValueError) as exc:
        return _err(f"Invalid spec:\n{exc}"), no_update, no_update

    summary = f"valid: {spec.name} ({len(spec.nodes)} nodes, {len(spec.edges)} edges)"

    if trigger == "btn-validate":
        return _ok("✓ " + summary), no_update, no_update

    # Generate is needed for both generate and run.
    code = generate(spec)

    if trigger == "btn-generate":
        return _ok("✓ generated — " + summary), code, no_update

    # trigger == "btn-run"
    try:
        if initial_state_text and initial_state_text.strip():
            initial_state = json.loads(initial_state_text)
        else:
            initial_state = empty_state(spec)
    except json.JSONDecodeError as exc:
        return _err(f"Initial state is not valid JSON:\n{exc}"), code, no_update

    try:
        result = _run_graph(code, initial_state)
    except ImportError:
        return (_err("langgraph is not installed. Install with: "
                     'pip install -e ".[ui]"'), code, no_update)
    except Exception:  # surface the real error to the user
        return (_err("✗ graph raised at runtime — " + summary), code,
                _err(traceback.format_exc()))

    pretty = json.dumps(result, indent=2, default=str)
    return _ok("✓ ran successfully — " + summary), code, _ok(pretty)


if __name__ == "__main__":
    import os

    # 8050 is Dash's default but may be busy; override with PLAYGRAPH_PORT.
    app.run(debug=True, port=int(os.environ.get("PLAYGRAPH_PORT", "8050")))
