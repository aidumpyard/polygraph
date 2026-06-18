"""Deterministic YAML -> LangGraph Python code generation.

No LLM is involved: a validated :class:`GraphSpec` is turned into a render
context and fed through a Jinja2 template. The same input always produces the
same output, which is what makes the generated code safe to export and commit.
"""

from __future__ import annotations

from pathlib import Path
from typing import Dict, List

import yaml
from jinja2 import Environment, PackageLoader

from .schema import END_ALIASES, START_ALIASES, GraphSpec

# reducer name -> (import line, expression used inside Annotated[...])
_REDUCERS = {
    "add": ("import operator", "operator.add"),
    "add_messages": ("from langgraph.graph.message import add_messages", "add_messages"),
}

_STUB_BODY = '# TODO: implement this node\nreturn {}'


def load_spec(path: str | Path) -> GraphSpec:
    """Read and validate a YAML spec file."""
    data = yaml.safe_load(Path(path).read_text())
    if data is None:
        raise ValueError(f"{path} is empty")
    return GraphSpec.model_validate(data)


def _node_ref(name: str) -> str:
    """Render a node name as the Python expression LangGraph expects in an
    edge: the START/END constants, or a quoted string for real nodes."""
    lowered = name.lower()
    if lowered in START_ALIASES:
        return "START"
    if lowered in END_ALIASES:
        return "END"
    return repr(name)


def _build_context(spec: GraphSpec) -> Dict:
    imports: set[str] = {"from typing import TypedDict"}

    state_fields: List[Dict[str, str]] = []
    uses_any = False
    for field_name, field in spec.state.fields.items():
        if field.type == "Any":
            uses_any = True
        if field.reducer:
            import_line, reducer_expr = _REDUCERS[field.reducer]
            imports.add(import_line)
            imports.add("from typing import Annotated")
            annotation = f"Annotated[{field.type}, {reducer_expr}]"
        else:
            annotation = field.type
        state_fields.append({"name": field_name, "annotation": annotation})
    if uses_any:
        imports.add("from typing import Any")

    nodes: List[Dict[str, str]] = []
    for node in spec.nodes:
        nodes.append(
            {
                "name": node.name,
                "func": _safe_ident(node.name),
                "description": node.description,
                "body": (node.code or _STUB_BODY).strip("\n"),
            }
        )

    plain_edges: List[Dict[str, str]] = []
    conditional_edges: List[Dict] = []
    for edge in spec.edges:
        if edge.to is not None:
            plain_edges.append(
                {"src": _node_ref(edge.from_), "dst": _node_ref(edge.to)}
            )
        else:
            assert edge.condition is not None
            router = f"route_{_safe_ident(edge.from_)}"
            mapping = ", ".join(
                f"{key!r}: {_node_ref(target)}"
                for key, target in edge.condition.routes.items()
            )
            conditional_edges.append(
                {
                    "src": _node_ref(edge.from_),
                    "router": router,
                    "body": edge.condition.code.strip("\n"),
                    "mapping": "{" + mapping + "}",
                }
            )

    # START/END constants are always needed for a non-trivial graph.
    langgraph_import = "from langgraph.graph import StateGraph, START, END"

    return {
        "name": spec.name,
        "description": spec.description,
        "imports": sorted(imports),
        "langgraph_import": langgraph_import,
        "state_fields": state_fields,
        "nodes": nodes,
        "plain_edges": plain_edges,
        "conditional_edges": conditional_edges,
        "invoke_payload": _invoke_payload(spec),
    }


def _invoke_payload(spec: GraphSpec) -> str:
    """A best-effort empty initial state for the __main__ demo block."""
    parts = []
    for field_name, field in spec.state.fields.items():
        default = "[]" if field.reducer or field.type.startswith("list") else _zero(field.type)
        parts.append(f"{field_name!r}: {default}")
    return "{" + ", ".join(parts) + "}"


def _zero(type_str: str) -> str:
    return {
        "int": "0",
        "float": "0.0",
        "str": '""',
        "bool": "False",
        "list": "[]",
        "dict": "{}",
    }.get(type_str, "None")


def empty_state(spec: GraphSpec) -> dict:
    """An empty initial state dict, used to invoke a freshly built graph."""
    defaults = {"int": 0, "float": 0.0, "str": "", "bool": False, "dict": {}}
    state: dict = {}
    for field_name, field in spec.state.fields.items():
        if field.reducer or field.type.startswith("list"):
            state[field_name] = []
        else:
            state[field_name] = defaults.get(field.type, None)
    return state


def _safe_ident(name: str) -> str:
    ident = "".join(c if c.isalnum() or c == "_" else "_" for c in name)
    if ident and ident[0].isdigit():
        ident = "_" + ident
    return ident or "_node"


def _environment() -> Environment:
    env = Environment(
        loader=PackageLoader("playgraph", "templates"),
        trim_blocks=True,
        lstrip_blocks=True,
        keep_trailing_newline=True,
    )
    return env


def generate(spec: GraphSpec) -> str:
    """Render a validated spec to LangGraph Python source."""
    env = _environment()
    template = env.get_template("graph.py.j2")
    return template.render(**_build_context(spec))


def generate_from_file(path: str | Path) -> str:
    return generate(load_spec(path))
