# playgraph

Define a [LangGraph](https://langchain-ai.github.io/langgraph/) orchestration in
**YAML**, and generate clean, runnable **Python** from it. Generation is fully
deterministic (Pydantic validation + Jinja2 templates — no LLM), so the output
is reproducible and safe to commit, run, and own.

```
YAML spec ──validate──▶ GraphSpec ──generate──▶ graph.py (LangGraph)
```

## Why

- **Author fast.** Describe state, nodes, and edges declaratively.
- **Own the output.** The generated file is plain LangGraph — export it and
  walk away from playgraph any time.
- **Trust it.** Same YAML in, same Python out, every time. Validation catches
  unknown nodes, missing entry points, and malformed edges before codegen.

## Install

```bash
pip install -e .            # the generator
pip install -e ".[run]"     # also install langgraph to execute generated code
pip install -e ".[dev]"     # tests
```

## Use

```bash
playgraph validate examples/support_bot.yaml
playgraph generate examples/support_bot.yaml -o support_bot.py
python support_bot.py        # requires the [run] extra
```

Or from Python:

```python
from playgraph import generate_from_file
print(generate_from_file("examples/support_bot.yaml"))
```

## Web UI (Dash)

A small Dash app to author/upload a spec, validate it, generate the code, and
run the compiled graph in one place.

```bash
pip install -e ".[ui]"
python app.py                       # http://127.0.0.1:8050
PLAYGRAPH_PORT=8077 python app.py   # if 8050 is busy
```

- **Blank template / Load example / Upload .yaml** — populate the editor.
- **Validate** — Pydantic validation with errors inline.
- **Generate code** — show the LangGraph Python.
- **Run graph** — execute the compiled graph and show the result. Optionally
  provide an initial state as JSON.

> "Run graph" executes generated Python in the server process. It is a local
> dev tool for specs you author yourself — don't point it at untrusted YAML.

## Spec format

```yaml
name: support_bot
description: Optional human description.

state:                      # becomes a TypedDict
  fields:
    messages:
      type: list
      reducer: add          # add | add_messages -> typing.Annotated[...]
    category:
      type: str

nodes:                      # each becomes def name(state) -> dict
  - name: classify
    description: Optional docstring.
    code: |                 # function body; omit for a TODO stub
      return {"category": "billing"}

edges:
  - from: START             # START / END (or __start__/__end__) are reserved
    to: classify
  - from: classify          # conditional edge -> add_conditional_edges
    condition:
      code: |               # body of a router returning a routes key
        return state["category"]
      routes:
        billing: handle_billing
        general: handle_general
  - from: handle_billing
    to: END
```

## Status

Milestone 1: YAML schema, deterministic codegen, and CLI. Execution of
generated graphs works today via the `[run]` extra; a managed run/serve layer
and a web authoring UI are future milestones.
