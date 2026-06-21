from __future__ import annotations


def render_banner(app_name: str = "LocalOps") -> str:
    """Render the interactive CLI banner.

    Kept separate from the CLI entrypoint so protocol-facing processes such as
    the MCP stdio server never accidentally print decorative output.
    """
    try:
        from pyfiglet import Figlet
    except ImportError:
        return app_name

    figlet = Figlet(font="slant", width=100)
    return f"{figlet.renderText(app_name).rstrip()}\n{app_name}"
