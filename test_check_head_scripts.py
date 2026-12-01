"""Tests for check_head_scripts.

Run:  python -m pytest test_check_head_scripts.py -q
Needs only jinja2, which JupyterHub already depends on.
"""

from pathlib import Path

import pytest

import check_head_scripts as chs

BOOTSTRAP = "components/bootstrap/dist/js/bootstrap.bundle.min.js"
REQUIRE = "components/requirejs/require.js"
JQUERY = "components/jquery/dist/jquery.min.js"
DARKMODE = "js/darkmode.js"

THEME_PAGE = Path(__file__).parent / "theme" / "templates" / "page.html"


def script_tag(path):
    return (
        f'<script src="{{{{ static_url("{path}") }}}}" '
        'type="text/javascript" charset="utf-8"></script>'
    )


def base_page(*paths):
    """A JupyterHub-like page.html whose scripts block loads ``paths``."""
    tags = "\n".join(script_tag(path) for path in paths)
    return (
        "<html><head>\n"
        "{% block stylesheet %}"
        "<link rel=\"stylesheet\" href=\"{{ static_url('css/style.min.css') }}\">"
        "{% endblock stylesheet %}\n"
        f"{{% block scripts %}}\n{tags}\n{{% endblock scripts %}}\n"
        "<script>require.config({baseUrl: "
        "'{{static_url(\"js\", include_version=False)}}'});</script>\n"
        "</head><body>{% block main %}{% endblock main %}</body></html>\n"
    )


def theme_page(*paths, before=""):
    """A theme page.html whose scripts block holds ``before``, then ``paths``."""
    tags = "\n".join(script_tag(path) for path in paths)
    return (
        '{% extends "templates/page.html" %}\n'
        "{% block stylesheet %}<style>{% include 'style.css' %}</style>{% endblock %}\n"
        f"{{% block scripts %}}\n{before}{tags}\n{{% endblock scripts %}}\n"
        "{% block footer %}{{ super() }}{% endblock %}\n"
    )


BASE = base_page(BOOTSTRAP, REQUIRE, JQUERY, DARKMODE)
THEME = theme_page(BOOTSTRAP, REQUIRE, JQUERY)

TAG_MANAGER = """\
<script async src="https://www.googletagmanager.com/gtm.js?id=GTM-TEST"></script>
<script>
  window.dataLayer = window.dataLayer || [];
  function gtag(){dataLayer.push(arguments);}
  gtag('js', new Date());
</script>
"""


def only_problem(problems):
    assert len(problems) == 1, problems
    return problems[0]


def test_head_scripts_reads_static_url_paths_in_order():
    block = chs.find_block(BASE, "scripts", "base")
    assert chs.head_scripts(block) == [BOOTSTRAP, REQUIRE, JQUERY, DARKMODE]


def test_head_scripts_ignores_calls_without_a_string_path():
    source = (
        "{% block scripts %}"
        "{{ static_url(path) }}{{ static_url() }}{{ other_url('x.js') }}"
        "{{ static_url('kept.js') }}"
        "{% endblock %}"
    )
    block = chs.find_block(source, "scripts", "test")
    assert chs.head_scripts(block) == ["kept.js"]


def test_find_block_returns_none_when_missing():
    assert chs.find_block("<p>no blocks</p>", "scripts", "test") is None


def test_matching_copy_has_no_problems():
    assert chs.find_problems(BASE, THEME) == []


def test_tag_manager_snippet_before_the_copy_is_ignored():
    theme = theme_page(BOOTSTRAP, REQUIRE, JQUERY, before=TAG_MANAGER)
    assert chs.find_problems(BASE, theme) == []


def test_single_quoted_and_multi_line_calls_are_read():
    theme = (
        '{% extends "templates/page.html" %}\n'
        "{% block scripts %}\n"
        f"<script src=\"{{{{ static_url('{BOOTSTRAP}') }}}}\"></script>\n"
        f'<script src="{{{{static_url(\n    "{REQUIRE}"\n  ) }}}}"\n'
        '        type="text/javascript"></script>\n'
        f"<script src=\"{{{{ static_url( '{JQUERY}' ) }}}}\"></script>\n"
        "{% endblock scripts %}\n"
    )
    assert chs.find_problems(BASE, theme) == []


def test_base_without_scripts_block():
    base = "<html>{% block head %}{% endblock %}</html>"
    problem = only_problem(chs.find_problems(base, THEME))
    assert "JupyterHub's page.html has no scripts block" in problem


def test_theme_without_scripts_block_loads_left_out_script():
    theme = '{% extends "templates/page.html" %}{% block main %}{% endblock %}'
    problem = only_problem(chs.find_problems(BASE, theme))
    assert problem.startswith("The theme's page.html has no scripts block")
    assert DARKMODE in problem


def test_theme_calling_super_loads_left_out_script():
    theme = (
        '{% extends "templates/page.html" %}'
        "{% block scripts %}{{ super() }}{% endblock %}"
    )
    problem = only_problem(chs.find_problems(BASE, theme))
    assert "super()" in problem
    assert DARKMODE in problem


def test_theme_calling_super_after_its_own_copy_is_still_reported():
    theme = theme_page(BOOTSTRAP, REQUIRE, JQUERY, before="{{ super() }}\n")
    problem = only_problem(chs.find_problems(BASE, theme))
    assert "super()" in problem


def test_theme_loading_a_left_out_script():
    theme = theme_page(BOOTSTRAP, REQUIRE, JQUERY, DARKMODE)
    problem = only_problem(chs.find_problems(BASE, theme))
    assert DARKMODE in problem
    assert "leaves out on purpose" in problem


def test_script_added_by_jupyterhub_is_missing_from_theme():
    base = base_page(BOOTSTRAP, REQUIRE, JQUERY, "js/new.js", DARKMODE)
    problem = only_problem(chs.find_problems(base, THEME))
    assert "js/new.js" in problem
    assert "the theme does not" in problem


def test_script_removed_from_theme_is_missing_without_an_order_problem():
    problem = only_problem(chs.find_problems(BASE, theme_page(BOOTSTRAP, JQUERY)))
    assert REQUIRE in problem
    assert "the theme does not" in problem


def test_script_removed_by_jupyterhub_is_extra_in_theme():
    base = base_page(BOOTSTRAP, JQUERY, DARKMODE)
    problem = only_problem(chs.find_problems(base, THEME))
    assert REQUIRE in problem
    assert "JupyterHub does not" in problem


def test_script_renamed_by_jupyterhub_reports_both_names():
    renamed = "components/jquery/dist/jquery.slim.min.js"
    base = base_page(BOOTSTRAP, REQUIRE, renamed, DARKMODE)
    problems = chs.find_problems(base, THEME)
    assert len(problems) == 2, problems
    assert renamed in problems[0] and "the theme does not" in problems[0]
    assert JQUERY in problems[1] and "JupyterHub does not" in problems[1]


def test_same_scripts_in_a_different_order():
    theme = theme_page(BOOTSTRAP, JQUERY, REQUIRE)
    problem = only_problem(chs.find_problems(BASE, theme))
    assert "different order" in problem
    assert f"JupyterHub: {BOOTSTRAP}, {REQUIRE}, {JQUERY}." in problem
    assert f"Theme: {BOOTSTRAP}, {JQUERY}, {REQUIRE}." in problem


def test_script_loaded_twice_is_not_reported_as_an_order_problem():
    theme = theme_page(BOOTSTRAP, REQUIRE, JQUERY, JQUERY)
    problem = only_problem(chs.find_problems(BASE, theme))
    assert JQUERY in problem
    assert "more than once" in problem


def test_left_out_script_no_longer_in_base():
    base = base_page(BOOTSTRAP, REQUIRE, JQUERY)
    problem = only_problem(chs.find_problems(base, THEME))
    assert DARKMODE in problem
    assert "no longer loads" in problem


def test_left_out_script_gone_and_theme_inherits_reports_only_that():
    base = base_page(BOOTSTRAP, REQUIRE, JQUERY)
    theme = '{% extends "templates/page.html" %}{% block main %}{% endblock %}'
    problem = only_problem(chs.find_problems(base, theme))
    assert "no longer loads" in problem


def test_left_out_script_gone_and_theme_calls_super_reports_only_that():
    base = base_page(BOOTSTRAP, REQUIRE, JQUERY)
    theme = theme_page(BOOTSTRAP, REQUIRE, JQUERY, before="{{ super() }}\n")
    problem = only_problem(chs.find_problems(base, theme))
    assert "no longer loads" in problem


def test_syntax_error_is_raised_with_the_template_name():
    with pytest.raises(chs.jinja2.TemplateSyntaxError) as raised:
        chs.find_problems(BASE, "{% block scripts %}")
    assert raised.value.name == chs.THEME_NAME


def test_real_theme_matches_the_current_jupyterhub_block():
    assert chs.find_problems(BASE, THEME_PAGE.read_text(encoding="utf-8")) == []


def write(tmp_path, name, source):
    path = tmp_path / name
    path.write_text(source, encoding="utf-8")
    return str(path)


def test_main_is_silent_and_exits_0_when_the_copy_is_right(tmp_path, capsys):
    base = write(tmp_path, "base.html", BASE)
    theme = write(tmp_path, "theme.html", THEME)
    assert chs.main([base, theme]) == 0
    assert capsys.readouterr() == ("", "")


def test_main_reports_problems_on_stderr_and_exits_1(tmp_path, capsys):
    base = write(tmp_path, "base.html", BASE)
    wrong = theme_page(BOOTSTRAP, REQUIRE, JQUERY, DARKMODE)
    theme = write(tmp_path, "theme.html", wrong)
    assert chs.main([base, theme]) == 1
    out, err = capsys.readouterr()
    assert out == ""
    lines = err.splitlines()
    assert len(lines) == 3, lines
    assert theme in lines[0] and base in lines[0]
    assert lines[1].startswith("- ") and DARKMODE in lines[1]
    assert lines[2] == chs.FIX_HINT


def test_main_reports_a_missing_file_and_exits_1(tmp_path, capsys):
    base = write(tmp_path, "base.html", BASE)
    missing = str(tmp_path / "nowhere.html")
    assert chs.main([base, missing]) == 1
    err = capsys.readouterr().err
    assert "cannot read" in err
    assert missing in err


def test_main_reports_a_template_it_cannot_parse_and_exits_1(tmp_path, capsys):
    base = write(tmp_path, "base.html", BASE)
    theme = write(tmp_path, "theme.html", "{% block scripts %}")
    assert chs.main([base, theme]) == 1
    err = capsys.readouterr().err
    assert f"cannot parse {theme}, line 1" in err


def test_main_without_arguments_reads_the_default_paths(monkeypatch, tmp_path, capsys):
    # A wrong theme at the default path, so that the test cannot pass by
    # reading the real templates of the image it runs in.
    base = write(tmp_path, "base.html", BASE)
    theme = write(tmp_path, "theme.html", theme_page(BOOTSTRAP, REQUIRE))
    monkeypatch.setattr(chs, "BASE_TEMPLATE", Path(base))
    monkeypatch.setattr(chs, "THEME_TEMPLATE", Path(theme))
    assert chs.main([]) == 1
    first_line = capsys.readouterr().err.splitlines()[0]
    assert theme in first_line and base in first_line
