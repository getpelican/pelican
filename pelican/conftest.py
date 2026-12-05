"""Shared pytest fixtures for the Pelican test suite.

This file lives at the `pelican/` package level rather than inside
`pelican/tests/` on purpose: pytest imports conftest files before its
logging plugin attaches handlers to the root logger, and importing
`pelican.tests` runs its `__init__.py`, which configures the root
logger for warnings. Keeping the fixture one level up avoids importing
that package that early.
"""

import pytest

import pelican.themes
import pelican.themes._utils as theme_utils


@pytest.fixture(autouse=True)
def isolate_theme_discovery(monkeypatch):
    """Block discovery of themes installed in the test environment.

    Theme discovery walks `pelican.themes.__path__`. Without this
    fixture, a developer with theme packages or `pelican-themes`
    directories installed in their virtual environment would see
    theme-related behavior — including auto-activation of an unset
    `THEME` — change with their environment. Tests that need the
    fixture themes under `pelican/tests/dummy_themes/` point
    `__path__` at them instead; see `support.tmp_theme_path`.

    Themes installed with Setuptools' default editable mode are exposed
    through import hooks rather than `__path__`, so the ones already
    installed are hidden as well. Hooks added by a test stay visible;
    see `test_plugins.tmp_editable_finder`.
    """
    monkeypatch.setattr(pelican.themes, "__path__", [])

    find_editable = theme_utils._iter_editable_namespace_names
    installed = set(find_editable(pelican.themes))

    def find_editable_added_by_tests(ns_pkg):
        return (name for name in find_editable(ns_pkg) if name not in installed)

    monkeypatch.setattr(
        theme_utils, "_iter_editable_namespace_names", find_editable_added_by_tests
    )
