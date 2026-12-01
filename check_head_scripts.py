"""Check the theme's copy of JupyterHub's head scripts against the base image.

The theme's templates/page.html defines its own ``scripts`` block so that it
can leave out scripts it must not load (see LEFT_OUT). The rest of that block
is a copy of the ``scripts`` block in JupyterHub's own templates/page.html,
so it goes out of date when a new k8s-hub base image changes JupyterHub's
list. This check compares the two lists and explains every difference.

It runs during the image build (see the Dockerfile), against the template in
the base image, and fails the build when the copy is wrong. To run it by hand:

    python check_head_scripts.py <base page.html> <theme page.html>

Both templates are only parsed with Jinja's own parser: never rendered, and
their includes are never loaded.
"""

import argparse
import sys
from pathlib import Path

import jinja2
from jinja2 import nodes

BASE_TEMPLATE = Path("/usr/local/share/jupyterhub/templates/page.html")
THEME_TEMPLATE = Path("/usr/local/etc/jupyterhub/theme/templates/page.html")

SCRIPTS_BLOCK = "scripts"
STATIC_URL = "static_url"

# js/darkmode.js turns the page dark for visitors whose system is in dark
# mode, and then fails, because it looks for the toggle button in
# JupyterHub's navbar, which the theme replaces. The theme is light only.
LEFT_OUT = ("js/darkmode.js",)

BASE_NAME = "JupyterHub's page.html"
THEME_NAME = "the theme's page.html"

FIX_HINT = (
    "Update the scripts block in theme/templates/page.html to match, "
    "or LEFT_OUT in check_head_scripts.py, then build again."
)


def find_block(source, name, template_name):
    """Return the ``{% block %}`` node called ``name`` in ``source``, or None.

    ``template_name`` only labels a TemplateSyntaxError, so that the error
    says which template could not be parsed.
    """
    template = jinja2.Environment().parse(source, name=template_name)
    for block in template.find_all(nodes.Block):
        if block.name == name:
            return block
    return None


def _calls_to(block, function_name):
    """Yield every call to the plain function ``function_name`` in ``block``."""
    for call in block.find_all(nodes.Call):
        if isinstance(call.node, nodes.Name) and call.node.name == function_name:
            yield call


def head_scripts(block):
    """Return the script paths that ``block`` loads with ``static_url``, in order.

    Only calls whose first argument is a string constant count. Other
    scripts in the block, such as an external tag or an inline script, are
    not JupyterHub's and are ignored.
    """
    paths = []
    for call in _calls_to(block, STATIC_URL):
        first = call.args[0] if call.args else None
        if isinstance(first, nodes.Const) and isinstance(first.value, str):
            paths.append(first.value)
    return paths


def calls_super(block):
    """Return True when ``block`` calls ``super()``, which loads the base block."""
    return any(_calls_to(block, "super"))


def _joined(paths):
    return ", ".join(paths)


def _unique(paths):
    """Return ``paths`` without repeats, keeping the first position of each."""
    return list(dict.fromkeys(paths))


def compare_scripts(base_scripts, theme_scripts):
    """Return the problems between the base list and the theme's own list.

    The theme must load the base list without the LEFT_OUT scripts, in the
    same order, because later scripts depend on earlier ones (RequireJS and
    jQuery). A wrong order is only reported when the two lists hold the same
    scripts, so that one missing or extra script is not reported twice.
    """
    expected = [path for path in base_scripts if path not in LEFT_OUT]
    kept = [path for path in theme_scripts if path not in LEFT_OUT]

    loaded_left_out = _unique(path for path in theme_scripts if path in LEFT_OUT)
    missing = [path for path in expected if path not in kept]
    extra = _unique(path for path in kept if path not in base_scripts)
    repeated = _unique(path for path in kept if kept.count(path) > 1)

    problems = [
        f"The theme loads {path}, which it leaves out on purpose (see LEFT_OUT)."
        for path in loaded_left_out
    ]
    problems += [
        f"JupyterHub loads {path}, but the theme does not; "
        "JupyterHub may have added or renamed it."
        for path in missing
    ]
    problems += [
        f"The theme loads {path}, but JupyterHub does not; "
        "JupyterHub may have removed or renamed it."
        for path in extra
    ]
    problems += [f"The theme loads {path} more than once." for path in repeated]
    if not (missing or extra or repeated) and kept != expected:
        problems.append(
            "The theme loads the same scripts in a different order, and the "
            f"order matters. JupyterHub: {_joined(expected)}. "
            f"Theme: {_joined(kept)}."
        )
    return problems


def find_problems(base_source, theme_source):
    """Return what is wrong with the theme's copy of the head scripts.

    ``base_source`` is JupyterHub's templates/page.html and ``theme_source``
    the theme's. Each problem is one plain sentence; an empty list means the
    copy is right. Raises jinja2.TemplateSyntaxError when a template cannot
    be parsed.
    """
    base_block = find_block(base_source, SCRIPTS_BLOCK, BASE_NAME)
    theme_block = find_block(theme_source, SCRIPTS_BLOCK, THEME_NAME)
    if base_block is None:
        return [
            f"{BASE_NAME} has no scripts block, so JupyterHub has changed its "
            "page layout. A person needs to look at how it loads its head "
            "scripts now."
        ]

    base_scripts = head_scripts(base_block)
    problems = [
        f"JupyterHub no longer loads {path}, which the theme leaves out on "
        "purpose, so the theme may no longer need its own scripts block. "
        "A person needs to decide."
        for path in LEFT_OUT
        if path not in base_scripts
    ]
    left_out_in_base = [path for path in LEFT_OUT if path in base_scripts]

    # Without its own block, or with super(), the theme loads the whole base
    # list. That is only wrong while the base list holds a LEFT_OUT script.
    if theme_block is None:
        if left_out_in_base:
            problems.append(
                "The theme's page.html has no scripts block, so it loads all of "
                f"JupyterHub's head scripts, including {_joined(left_out_in_base)}."
            )
        return problems
    if calls_super(theme_block):
        if left_out_in_base:
            problems.append(
                "The theme's scripts block calls super(), so it loads all of "
                f"JupyterHub's head scripts, including {_joined(left_out_in_base)}."
            )
        return problems

    return problems + compare_scripts(base_scripts, head_scripts(theme_block))


def main(argv=None):
    """Run the check on two template files; return the exit status.

    Prints nothing and returns 0 when the copy is right. Otherwise prints
    the problems to stderr and returns 1.
    """
    parser = argparse.ArgumentParser(
        description="Check the theme's copy of JupyterHub's head scripts."
    )
    parser.add_argument(
        "base",
        nargs="?",
        type=Path,
        default=BASE_TEMPLATE,
        help=f"JupyterHub's templates/page.html (default: {BASE_TEMPLATE})",
    )
    parser.add_argument(
        "theme",
        nargs="?",
        type=Path,
        default=THEME_TEMPLATE,
        help=f"the theme's templates/page.html (default: {THEME_TEMPLATE})",
    )
    args = parser.parse_args(argv)

    try:
        base_source = args.base.read_text(encoding="utf-8")
        theme_source = args.theme.read_text(encoding="utf-8")
    except OSError as error:
        print(
            f"Head scripts check: cannot read {error.filename}: {error.strerror}.",
            file=sys.stderr,
        )
        return 1

    try:
        problems = find_problems(base_source, theme_source)
    except jinja2.TemplateSyntaxError as error:
        path = {BASE_NAME: args.base, THEME_NAME: args.theme}[error.name]
        print(
            f"Head scripts check: cannot parse {path}, line {error.lineno}: "
            f"{error.message}",
            file=sys.stderr,
        )
        return 1

    if not problems:
        return 0
    print(
        f"Head scripts check: the scripts block in {args.theme} no longer "
        f"matches the one in {args.base}.",
        file=sys.stderr,
    )
    for problem in problems:
        print(f"- {problem}", file=sys.stderr)
    print(FIX_HINT, file=sys.stderr)
    return 1


if __name__ == "__main__":
    sys.exit(main())
