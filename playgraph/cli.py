"""Command line interface for playgraph.

    playgraph validate spec.yaml
    playgraph generate spec.yaml -o graph.py
"""

from __future__ import annotations

import sys
from pathlib import Path

import click
from pydantic import ValidationError

from .generator import generate, load_spec


@click.group()
@click.version_option(package_name="playgraph")
def main() -> None:
    """Define LangGraph orchestrations in YAML, generate runnable Python."""


@main.command()
@click.argument("spec", type=click.Path(exists=True, dir_okay=False, path_type=Path))
def validate(spec: Path) -> None:
    """Validate a YAML spec without generating code."""
    try:
        graph = load_spec(spec)
    except (ValidationError, ValueError) as exc:
        click.echo(f"invalid: {exc}", err=True)
        sys.exit(1)
    click.echo(
        f"ok: {graph.name} "
        f"({len(graph.nodes)} nodes, {len(graph.edges)} edges)"
    )


@main.command()
@click.argument("spec", type=click.Path(exists=True, dir_okay=False, path_type=Path))
@click.option(
    "-o",
    "--output",
    type=click.Path(dir_okay=False, path_type=Path),
    help="Write generated code here instead of stdout.",
)
def generate_cmd(spec: Path, output: Path | None) -> None:
    """Generate LangGraph Python from a YAML spec."""
    try:
        code = generate(load_spec(spec))
    except (ValidationError, ValueError) as exc:
        click.echo(f"invalid: {exc}", err=True)
        sys.exit(1)
    if output:
        output.write_text(code)
        click.echo(f"wrote {output}", err=True)
    else:
        click.echo(code, nl=False)


# click uses the function name for the command; expose it as "generate".
main.add_command(generate_cmd, name="generate")


if __name__ == "__main__":
    main()
