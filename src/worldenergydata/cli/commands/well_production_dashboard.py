"""``worldenergydata well-dashboard``: the Click group of that package.

``worldenergydata.well_production_dashboard.cli`` is a plain Click group. The
installed Typer carries its own Click, so the group cannot be mounted as a
Typer sub-command; this command passes every argument, ``--help`` included,
to the group's own parser (#2492).
"""

import typer


def well_production_dashboard(ctx: typer.Context) -> None:
    """Run the well production dashboard command line with these arguments."""
    from worldenergydata.well_production_dashboard.cli import cli

    cli.main(
        args=list(ctx.args) or ["--help"],
        prog_name="worldenergydata well-dashboard",
    )


# Read by LazyFamilyProxy: every argument reaches the Click group unparsed.
well_production_dashboard.context_settings = {
    "allow_extra_args": True,
    "ignore_unknown_options": True,
    "help_option_names": [],
}
