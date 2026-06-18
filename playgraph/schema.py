"""Pydantic models describing the playgraph YAML orchestration spec.

The spec is intentionally small and declarative. It maps directly onto
LangGraph concepts:

    state   -> a TypedDict (with optional reducers via typing.Annotated)
    nodes   -> python functions ``def node(state) -> dict``
    edges   -> graph.add_edge / graph.add_conditional_edges

Validation happens here so the code generator can assume a well-formed spec.
"""

from __future__ import annotations

from typing import Dict, List, Optional

from pydantic import BaseModel, ConfigDict, Field, model_validator

# Reducer names the user may put on a state field, mapped in the generator to
# the import + callable LangGraph expects inside typing.Annotated[...].
KNOWN_REDUCERS = {"add", "add_messages"}

# Accepted spellings for the implicit start/end nodes.
START_ALIASES = {"start", "__start__"}
END_ALIASES = {"end", "__end__"}


class StateField(BaseModel):
    """A single field on the graph state."""

    model_config = ConfigDict(extra="forbid")

    type: str = "Any"
    reducer: Optional[str] = None

    @model_validator(mode="after")
    def _check_reducer(self) -> "StateField":
        if self.reducer is not None and self.reducer not in KNOWN_REDUCERS:
            raise ValueError(
                f"unknown reducer {self.reducer!r}; "
                f"expected one of {sorted(KNOWN_REDUCERS)}"
            )
        return self


class StateSpec(BaseModel):
    model_config = ConfigDict(extra="forbid")

    fields: Dict[str, StateField] = Field(default_factory=dict)


class NodeSpec(BaseModel):
    """A graph node. ``code`` is the function body; if omitted a TODO stub is
    generated so the output is still importable."""

    model_config = ConfigDict(extra="forbid")

    name: str
    description: Optional[str] = None
    code: Optional[str] = None


class ConditionSpec(BaseModel):
    """A conditional edge. ``code`` is the body of a router function that
    returns one of the keys in ``routes``; each key maps to a target node."""

    model_config = ConfigDict(extra="forbid")

    code: str
    routes: Dict[str, str]


class EdgeSpec(BaseModel):
    model_config = ConfigDict(extra="forbid", populate_by_name=True)

    from_: str = Field(alias="from")
    to: Optional[str] = None
    condition: Optional[ConditionSpec] = None

    @model_validator(mode="after")
    def _exactly_one_target(self) -> "EdgeSpec":
        if bool(self.to) == bool(self.condition):
            raise ValueError(
                f"edge from {self.from_!r} must set exactly one of "
                f"'to' or 'condition'"
            )
        return self


class GraphSpec(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str
    description: Optional[str] = None
    state: StateSpec = Field(default_factory=StateSpec)
    nodes: List[NodeSpec] = Field(default_factory=list)
    edges: List[EdgeSpec] = Field(default_factory=list)

    @model_validator(mode="after")
    def _check_references(self) -> "GraphSpec":
        names = {n.name for n in self.nodes}
        if len(names) != len(self.nodes):
            raise ValueError("duplicate node names are not allowed")

        def is_terminal(target: str) -> bool:
            t = target.lower()
            return t in START_ALIASES or t in END_ALIASES

        def check_target(target: str, where: str) -> None:
            if not is_terminal(target) and target not in names:
                raise ValueError(f"{where} references unknown node {target!r}")

        has_start = False
        for edge in self.edges:
            if edge.from_.lower() in START_ALIASES:
                has_start = True
            check_target(edge.from_, "edge 'from'")
            if edge.to is not None:
                check_target(edge.to, f"edge from {edge.from_!r} 'to'")
            if edge.condition is not None:
                for key, target in edge.condition.routes.items():
                    check_target(
                        target,
                        f"conditional edge from {edge.from_!r} route {key!r}",
                    )

        if self.nodes and not has_start:
            raise ValueError(
                "graph has no entry point: add an edge from 'START'"
            )
        return self
