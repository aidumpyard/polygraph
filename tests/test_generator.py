"""Tests for the YAML -> LangGraph code generator."""

import ast
from pathlib import Path

import pytest
from pydantic import ValidationError

from playgraph import GraphSpec, generate
from playgraph.generator import generate_from_file, load_spec

EXAMPLE = Path(__file__).resolve().parent.parent / "examples" / "support_bot.yaml"


def test_example_generates_valid_python():
    code = generate_from_file(EXAMPLE)
    # The single strongest guarantee for a codegen tool: output must parse.
    ast.parse(code)


def test_example_contains_expected_structure():
    code = generate_from_file(EXAMPLE)
    assert "class State(TypedDict):" in code
    assert "messages: Annotated[list, operator.add]" in code
    assert "import operator" in code
    assert 'graph.add_node("classify", classify)' in code
    assert "graph.add_edge(START, 'classify')" in code
    assert "def route_classify(state: State) -> str:" in code
    assert "graph.add_conditional_edges('classify', route_classify," in code
    assert "graph.add_edge('handle_billing', END)" in code


def test_node_without_code_gets_stub():
    spec = GraphSpec.model_validate(
        {
            "name": "stubby",
            "state": {"fields": {"x": {"type": "int"}}},
            "nodes": [{"name": "a"}],
            "edges": [
                {"from": "START", "to": "a"},
                {"from": "a", "to": "END"},
            ],
        }
    )
    code = generate(spec)
    ast.parse(code)
    assert "# TODO: implement this node" in code


def test_missing_entry_point_is_rejected():
    with pytest.raises(ValidationError):
        GraphSpec.model_validate(
            {
                "name": "bad",
                "nodes": [{"name": "a"}],
                "edges": [{"from": "a", "to": "END"}],
            }
        )


def test_edge_to_unknown_node_is_rejected():
    with pytest.raises(ValidationError):
        GraphSpec.model_validate(
            {
                "name": "bad",
                "nodes": [{"name": "a"}],
                "edges": [
                    {"from": "START", "to": "a"},
                    {"from": "a", "to": "ghost"},
                ],
            }
        )


def test_edge_needs_exactly_one_target():
    with pytest.raises(ValidationError):
        GraphSpec.model_validate(
            {
                "name": "bad",
                "nodes": [{"name": "a"}],
                "edges": [{"from": "START"}],
            }
        )


def test_load_spec_rejects_empty_file(tmp_path):
    empty = tmp_path / "empty.yaml"
    empty.write_text("")
    with pytest.raises(ValueError):
        load_spec(empty)
