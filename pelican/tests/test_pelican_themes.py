import io
import os
from contextlib import redirect_stderr, redirect_stdout
from shutil import rmtree
from tempfile import mkdtemp
from unittest import mock

from pelican.tests.support import (
    temporary_folder,
    tmp_distribution,
    tmp_theme_path,
    unittest,
)
from pelican.tools import pelican_themes

CURRENT_DIR = os.path.dirname(os.path.abspath(__file__))
DUMMY_THEMES = os.path.join(CURRENT_DIR, "dummy_themes", "pelican", "themes")

PACKAGE_THEMES = {
    "ns_theme_a",
    "ns_theme_b",
    "ns_theme_broken",
    "ns_theme_bad_init",
}


class TestPelicanThemesTool(unittest.TestCase):
    def setUp(self):
        self.temp_themes_path = mkdtemp(prefix="pelican_test_themes.")
        self.old_themes_path = pelican_themes._THEMES_PATH
        pelican_themes._THEMES_PATH = self.temp_themes_path

    def tearDown(self):
        pelican_themes._THEMES_PATH = self.old_themes_path
        rmtree(self.temp_themes_path, ignore_errors=True)

    def test_list_orders_packages_directory_themes_and_builtins(self):
        for name in ("two-column", "notmyidea", "__pycache__"):
            os.makedirs(os.path.join(self.temp_themes_path, name))

        with tmp_theme_path(DUMMY_THEMES):
            buf = io.StringIO()
            with redirect_stdout(buf):
                pelican_themes.list_themes()
        lines = buf.getvalue().splitlines()

        # Package themes come first…
        self.assertEqual(set(lines[:4]), PACKAGE_THEMES)
        # …__pycache__ is skipped…
        self.assertNotIn("__pycache__", lines)
        # …then directory themes…
        self.assertIn("two-column", lines)
        # …then built-ins last.
        self.assertEqual(lines[-1], "notmyidea")
        self.assertLess(lines.index("two-column"), lines.index("notmyidea"))

    def test_list_does_not_duplicate_package_themes(self):
        # A Pip-installed package theme lives in the themes path too, and
        # must only be listed once.
        os.makedirs(os.path.join(self.temp_themes_path, "ns_theme_a"))

        with tmp_theme_path(DUMMY_THEMES):
            buf = io.StringIO()
            with redirect_stdout(buf):
                pelican_themes.list_themes()
        self.assertEqual(buf.getvalue().splitlines().count("ns_theme_a"), 1)

    def test_remove_refuses_package_theme(self):
        with tmp_theme_path(DUMMY_THEMES):
            buf = io.StringIO()
            with redirect_stderr(buf):
                pelican_themes.remove("ns_theme_a")
            message = buf.getvalue()
        self.assertIn("Python package", message)
        self.assertIn("pip uninstall pelican-theme-ns-theme-a", message)
        self.assertFalse(
            os.path.exists(os.path.join(self.temp_themes_path, "ns_theme_a"))
        )

    def test_remove_suggests_owning_distribution(self):
        # A theme published under a name that does not follow the
        # pelican-theme-<name> convention.
        with (
            tmp_theme_path(DUMMY_THEMES),
            tmp_distribution(
                "theme-a-for-pelican",
                "2.0",
                ["pelican/themes/ns_theme_a/__init__.py"],
            ),
        ):
            buf = io.StringIO()
            with redirect_stderr(buf):
                pelican_themes.remove("ns_theme_a")
            message = buf.getvalue()
        self.assertIn("pip uninstall theme-a-for-pelican", message)

    def test_remove_still_refuses_builtin_theme(self):
        buf = io.StringIO()
        with redirect_stderr(buf):
            pelican_themes.remove("notmyidea")
        self.assertIn("builtin theme", buf.getvalue())

    def test_install_refuses_package_theme_collision(self):
        source = os.path.join(self.temp_themes_path, "ns_theme_b")
        os.makedirs(source)

        with tmp_theme_path(DUMMY_THEMES):
            buf = io.StringIO()
            with redirect_stderr(buf):
                pelican_themes.install(source)
            message = buf.getvalue()
        self.assertIn("pelican.themes.ns_theme_b", message)
        self.assertIn("pip uninstall pelican-theme-ns-theme-b", message)
        # Nothing was copied beside the source directory.
        self.assertEqual(os.listdir(self.temp_themes_path), ["ns_theme_b"])

    def test_symlink_refuses_package_theme_collision(self):
        with temporary_folder() as tmp:
            source = os.path.join(tmp, "ns_theme_b")
            os.makedirs(source)

            with tmp_theme_path(DUMMY_THEMES):
                buf = io.StringIO()
                with redirect_stderr(buf):
                    pelican_themes.symlink(source)
                message = buf.getvalue()
            self.assertIn("pelican.themes.ns_theme_b", message)
            self.assertFalse(
                os.path.islink(os.path.join(self.temp_themes_path, "ns_theme_b"))
            )

    def test_install_directory_theme_still_works(self):
        with temporary_folder() as tmp:
            source = os.path.join(tmp, "nice_theme")
            os.makedirs(os.path.join(source, "templates"))

            pelican_themes.install(source)

            self.assertTrue(
                os.path.isdir(
                    os.path.join(self.temp_themes_path, "nice_theme", "templates")
                )
            )

    def _make_theme(self, parent, name):
        """Create a theme directory with an `__init__.py`, which are present in
        some older themes that expose a `get_path()` function."""
        path = os.path.join(parent, name)
        os.makedirs(os.path.join(path, "templates"))
        with open(os.path.join(path, "__init__.py"), "w") as f:
            f.write("def get_path():\n    pass\n")
        return path

    def _as_pelican_themes_dir(self):
        """Make the temporary themes path act as Pelican's own themes
        directory: on the namespace path, and where `pelican-themes`
        writes."""
        return mock.patch(
            "pelican.themes._utils._THEMES_DIR", self.temp_themes_path
        ), tmp_theme_path(self.temp_themes_path)

    def test_remove_theme_with_init_not_owned_by_a_distribution(self):
        target = self._make_theme(self.temp_themes_path, "copied")
        patch_dir, theme_path = self._as_pelican_themes_dir()
        with patch_dir, theme_path:
            pelican_themes.remove("copied")
        self.assertFalse(os.path.exists(target))

    def test_update_theme_with_init_not_owned_by_a_distribution(self):
        self._make_theme(self.temp_themes_path, "copied")
        with temporary_folder() as tmp:
            source = self._make_theme(tmp, "copied")
            with open(os.path.join(source, "templates", "new.html"), "w"):
                pass
            patch_dir, theme_path = self._as_pelican_themes_dir()
            with patch_dir, theme_path:
                pelican_themes.install(source, u=True)
        self.assertTrue(
            os.path.exists(
                os.path.join(self.temp_themes_path, "copied", "templates", "new.html")
            )
        )

    def test_list_shows_unowned_theme_with_init_as_directory_theme(self):
        self._make_theme(self.temp_themes_path, "copied")
        patch_dir, theme_path = self._as_pelican_themes_dir()
        with patch_dir, theme_path:
            buf = io.StringIO()
            with redirect_stdout(buf):
                pelican_themes.list_themes(v=True)
        line = next(line for line in buf.getvalue().splitlines() if "copied" in line)
        self.assertEqual(line, os.path.join(self.temp_themes_path, "copied"))

    def test_remove_still_refuses_owned_package_in_themes_dir(self):
        target = self._make_theme(self.temp_themes_path, "owned")
        patch_dir, theme_path = self._as_pelican_themes_dir()
        with (
            patch_dir,
            theme_path,
            tmp_distribution(
                "pelican-theme-owned", "1.0", ["pelican/themes/owned/__init__.py"]
            ),
        ):
            buf = io.StringIO()
            with redirect_stderr(buf):
                pelican_themes.remove("owned")
        self.assertIn("pip uninstall pelican-theme-owned", buf.getvalue())
        self.assertTrue(os.path.isdir(target))
