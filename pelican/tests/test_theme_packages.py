import importlib
import os
import sys
import types
from shutil import rmtree
from tempfile import mkdtemp
from unittest import mock

import pelican.themes
from pelican import Pelican
from pelican.settings import DEFAULT_THEME, configure_settings, read_settings
from pelican.tests.support import (
    LoggedTestCase,
    mute,
    temporary_folder,
    tmp_distribution,
    tmp_theme_path,
    unittest,
)
from pelican.tests.test_plugins import tmp_editable_finder
from pelican.themes._utils import (
    BUILTIN_THEMES,
    ResolvedTheme,
    get_theme_defaults,
    get_theme_package_info,
    iter_theme_packages,
    resolve_theme,
)

CURRENT_DIR = os.path.dirname(os.path.abspath(__file__))
DUMMY_THEMES = os.path.join(CURRENT_DIR, "dummy_themes", "pelican", "themes")
DUMMY_PLUGINS = os.path.join(CURRENT_DIR, "dummy_plugins")
CONTENT_DIR = os.path.join(CURRENT_DIR, "simple_content")


class TestThemeDiscovery(unittest.TestCase):
    """iter_theme_packages() lists installed theme packages."""

    def test_lists_packages_and_skips_plain_directories(self):
        with tmp_theme_path(DUMMY_THEMES):
            names = {name for name, _module in iter_theme_packages()}
        self.assertEqual(
            names,
            {"ns_theme_a", "ns_theme_b", "ns_theme_broken", "ns_theme_bad_init"},
        )
        # legacy_dir has no __init__.py, so it is not a package, and the
        # built-in themes are plain directories too.
        self.assertNotIn("legacy_dir", names)

    def test_does_not_import_anything(self):
        with tmp_theme_path(DUMMY_THEMES):
            before = set(sys.modules)
            list(iter_theme_packages())
            self.assertEqual(set(sys.modules), before)

    def test_skips_unowned_packages_in_the_themes_directory(self):
        # Pelican's themes directory holds Pip-installed packages beside
        # the themes `pelican-themes` copies there. A copied theme with an
        # `__init__.py` is not a package unless a distribution owns it.
        with temporary_folder() as themes_dir:
            for name in ("copied", "conventional", "unconventional"):
                os.makedirs(os.path.join(themes_dir, name))
                with open(os.path.join(themes_dir, name, "__init__.py"), "w"):
                    pass
            with (
                mock.patch("pelican.themes._utils._THEMES_DIR", themes_dir),
                tmp_theme_path(themes_dir),
                tmp_distribution(
                    "pelican-theme-conventional",
                    "1.0",
                    ["pelican/themes/conventional/__init__.py"],
                ),
                tmp_distribution(
                    "unconventional-theme",
                    "1.0",
                    ["pelican/themes/unconventional/__init__.py"],
                ),
            ):
                names = {name for name, _module in iter_theme_packages()}
        self.assertEqual(names, {"conventional", "unconventional"})

    def test_unowned_packages_elsewhere_are_listed(self):
        # `pelican-themes` never writes anything outside Pelican's themes directory,
        # so distribution ownership is not required.
        with tmp_theme_path(DUMMY_THEMES):
            names = {name for name, _module in iter_theme_packages()}
        self.assertIn("ns_theme_a", names)


class TestThemeResolution(unittest.TestCase):
    """resolve_theme() checks directories, built-ins, packages, and
    legacy directories, in that order."""

    def test_existing_directory(self):
        theme = resolve_theme(DEFAULT_THEME)
        self.assertEqual(theme.name, "notmyidea")
        self.assertEqual(theme.path, DEFAULT_THEME)
        self.assertIsNone(theme.package)
        self.assertIsNone(theme.version)

        # Relative paths resolve against the settings file's directory.
        with temporary_folder() as tmp:
            theme_dir = os.path.join(tmp, "mytheme")
            os.makedirs(theme_dir)
            theme = resolve_theme("mytheme", base_path=tmp)
            self.assertEqual(theme.path, theme_dir)
            self.assertIsNone(theme.package)

    def test_builtin_theme(self):
        for name in BUILTIN_THEMES:
            theme = resolve_theme(name)
            self.assertEqual(theme.name, name)
            self.assertIsNone(theme.package)
            self.assertTrue(os.path.isdir(os.path.join(theme.path, "templates")))

    def test_builtin_names_are_reserved(self):
        # A package cannot shadow a built-in theme name.
        with temporary_folder() as tmp:
            themes_dir = os.path.join(tmp, "pelican", "themes")
            package_dir = os.path.join(themes_dir, "simple")
            os.makedirs(package_dir)
            with open(os.path.join(package_dir, "__init__.py"), "w") as f:
                f.write('"""A package trying to shadow a built-in theme."""\n')
            with tmp_theme_path(themes_dir):
                theme = resolve_theme("simple", base_path=tmp)
            self.assertIsNone(theme.package)
            self.assertNotEqual(theme.path, package_dir)

    def test_package_theme(self):
        with tmp_theme_path(DUMMY_THEMES):
            # Short name
            theme = resolve_theme("ns_theme_a")
            self.assertEqual(theme.name, "ns_theme_a")
            self.assertEqual(theme.package, "pelican.themes.ns_theme_a")
            self.assertEqual(theme.version, "1.2.0")
            self.assertEqual(theme.path, os.path.join(DUMMY_THEMES, "ns_theme_a"))

            # Fully qualified name
            theme = resolve_theme("pelican.themes.ns_theme_b")
            self.assertEqual(theme.package, "pelican.themes.ns_theme_b")
            self.assertIsNone(theme.version)

            # Hyphens become underscores
            theme = resolve_theme("ns-theme-b")
            self.assertEqual(theme.package, "pelican.themes.ns_theme_b")

            # Module objects are not accepted; the package name is.
            module = importlib.import_module("pelican.themes.ns_theme_b")
            with self.assertRaises(ValueError):
                resolve_theme(module)

    def test_module_in_settings_file_is_rejected_clearly(self):
        # A module assigned to THEME in a settings file produces an error in
        # resolve_theme() instead of a TypeError from the relative-path handling
        # in read_settings().
        with temporary_folder() as tmp:
            path = os.path.join(tmp, "pelicanconf.py")
            with open(path, "w") as f:
                f.write("import os\nTHEME = os\n")
            with self.assertRaises(ValueError) as ctx:
                read_settings(path)
        self.assertIn("Could not find the theme <module 'os'", str(ctx.exception))

    def test_legacy_directory_theme(self):
        with tmp_theme_path(DUMMY_THEMES):
            theme = resolve_theme("legacy_dir")
        self.assertEqual(theme.name, "legacy_dir")
        self.assertEqual(theme.path, os.path.join(DUMMY_THEMES, "legacy_dir"))
        self.assertIsNone(theme.package)

    def test_editable_install(self):
        # Simulate Setuptools' default editable install: the package is
        # importable through an import hook, but not on the namespace
        # path. Discovery reads the hook's mapping, and resolving the
        # explicit name uses find_spec, which consults the hook.
        with temporary_folder() as tmp:
            themes_dir = os.path.join(tmp, "pelican", "themes")
            package_dir = os.path.join(themes_dir, "editable_theme")
            os.makedirs(package_dir)
            with open(os.path.join(package_dir, "__init__.py"), "w") as f:
                f.write('__version__ = "0.0.1"\n')

            mapping = {"pelican.themes.editable_theme": package_dir}
            with tmp_editable_finder(mapping):
                self.assertEqual(
                    list(iter_theme_packages()),
                    [("editable_theme", "pelican.themes.editable_theme")],
                )
                theme = resolve_theme("editable_theme")
                self.assertEqual(theme.package, "pelican.themes.editable_theme")
                self.assertEqual(theme.path, package_dir)
                self.assertEqual(theme.version, "0.0.1")

    def test_package_beats_legacy_directory(self):
        # If a plain directory under one namespace path and a real package have
        # the same name, the package wins.
        with (
            temporary_folder() as legacy_root,
            temporary_folder() as package_root,
        ):
            legacy_dir = os.path.join(legacy_root, "dual")
            os.makedirs(legacy_dir)
            package_dir = os.path.join(package_root, "dual")
            os.makedirs(package_dir)
            with open(os.path.join(package_dir, "__init__.py"), "w") as f:
                f.write('"""A package that also exists as a plain directory."""\n')

            old_path = pelican.themes.__path__
            pelican.themes.__path__ = [legacy_root, package_root]
            try:
                theme = resolve_theme("dual")
            finally:
                pelican.themes.__path__ = old_path

            self.assertEqual(theme.package, "pelican.themes.dual")
            self.assertEqual(theme.path, package_dir)

    def test_missing_theme_error(self):
        with tmp_theme_path(DUMMY_THEMES):
            with self.assertRaises(ValueError) as ctx:
                resolve_theme("no_such_theme")
        message = str(ctx.exception)
        self.assertIn("no_such_theme", message)
        # The error names the installed theme packages and the built-ins…
        self.assertIn("ns_theme_a", message)
        self.assertIn("notmyidea", message)
        # …and explains how relative paths are resolved.
        self.assertIn("relative to the settings file", message)


class TestThemeAutoActivation(unittest.TestCase):
    """An unset THEME is auto-detected from installed theme packages."""

    def test_no_packages_uses_the_default(self):
        # The autouse fixture blocks discovery, so no packages are seen.
        settings = read_settings(None)
        self.assertEqual(settings["THEME"], DEFAULT_THEME)
        self.assertIsNone(settings["THEME_PACKAGE"])
        self.assertIsNone(settings["THEME_VERSION"])

    def test_single_package_is_used(self):
        with temporary_folder() as tmp:
            themes_dir = os.path.join(tmp, "pelican", "themes")
            package_dir = os.path.join(themes_dir, "auto_theme")
            os.makedirs(package_dir)
            with open(os.path.join(package_dir, "__init__.py"), "w") as f:
                f.write('__version__ = "9.9"\n')
            with tmp_theme_path(themes_dir):
                with self.assertLogs("pelican.themes._utils", level="INFO") as logs:
                    settings = read_settings(None)
            self.assertEqual(settings["THEME_PACKAGE"], "pelican.themes.auto_theme")
            self.assertEqual(settings["THEME_VERSION"], "9.9")
            self.assertEqual(settings["THEME"], package_dir)
            self.assertIn(
                'Using theme "auto_theme" 9.9 (auto-detected)',
                "\n".join(logs.output),
            )

    def test_unowned_theme_in_themes_directory_is_not_used(self):
        # A theme copied by `pelican-themes` that has an `__init__.py`
        # must not become the site's theme when THEME is unset.
        with temporary_folder() as themes_dir:
            package_dir = os.path.join(themes_dir, "copied_theme")
            os.makedirs(package_dir)
            with open(os.path.join(package_dir, "__init__.py"), "w") as f:
                f.write("def get_path():\n    pass\n")
            with (
                mock.patch("pelican.themes._utils._THEMES_DIR", themes_dir),
                tmp_theme_path(themes_dir),
            ):
                theme = resolve_theme(None)
        # Patching the themes directory also moves the built-in default,
        # so check the resolved theme rather than building settings.
        self.assertEqual(theme.name, "notmyidea")
        self.assertIsNone(theme.package)

    def test_single_editable_package_is_used(self):
        # A theme developer working on an editable install with THEME unset
        # gets their theme rather than the built-in default.
        with temporary_folder() as tmp:
            package_dir = os.path.join(tmp, "pelican", "themes", "editable_auto")
            os.makedirs(package_dir)
            with open(os.path.join(package_dir, "__init__.py"), "w"):
                pass
            mapping = {"pelican.themes.editable_auto": package_dir}
            with tmp_editable_finder(mapping):
                settings = read_settings(None)
        self.assertEqual(settings["THEME_PACKAGE"], "pelican.themes.editable_auto")
        self.assertEqual(settings["THEME"], package_dir)

    def test_editable_and_regular_packages_count_together(self):
        with temporary_folder() as tmp:
            themes_dir = os.path.join(tmp, "regular", "pelican", "themes")
            os.makedirs(os.path.join(themes_dir, "regular_theme"))
            with open(os.path.join(themes_dir, "regular_theme", "__init__.py"), "w"):
                pass
            package_dir = os.path.join(tmp, "editable", "pelican", "themes", "ed")
            os.makedirs(package_dir)
            with open(os.path.join(package_dir, "__init__.py"), "w"):
                pass
            mapping = {
                "pelican.themes.ed": package_dir,
                # Only direct subpackages of the namespace are themes.
                "pelican.themes.ed.sub": package_dir,
                # A mapped directory without __init__.py is not a package.
                "pelican.themes.missing": os.path.join(tmp, "missing"),
            }
            with tmp_theme_path(themes_dir), tmp_editable_finder(mapping):
                names = [name for name, _module in iter_theme_packages()]
                with self.assertRaises(ValueError) as ctx:
                    read_settings(None)
        self.assertEqual(names, ["regular_theme", "ed"])
        self.assertIn("(ed, regular_theme)", str(ctx.exception))

    def test_multiple_packages_is_an_error(self):
        with tmp_theme_path(DUMMY_THEMES):
            with self.assertRaises(ValueError) as ctx:
                read_settings(None)
        message = str(ctx.exception)
        self.assertIn("Multiple theme packages are installed", message)
        self.assertIn("ns_theme_a", message)
        self.assertIn("-t/--theme", message)

    def test_explicit_theme_wins(self):
        with tmp_theme_path(DUMMY_THEMES):
            settings = read_settings(None, override={"THEME": "ns_theme_b"})
        self.assertEqual(settings["THEME_PACKAGE"], "pelican.themes.ns_theme_b")


class TestThemeSettingsPrecedence(unittest.TestCase):
    """Pelican defaults < theme defaults < settings file < -e overrides."""

    def test_theme_defaults_beat_pelican_defaults(self):
        with tmp_theme_path(DUMMY_THEMES):
            settings = read_settings(None, override={"THEME": "ns_theme_a"})
        # The theme's DIRECT_TEMPLATES replaces Pelican's default list…
        self.assertEqual(settings["DIRECT_TEMPLATES"], ["index"])
        # …and a setting that only the theme defines appears in settings.
        self.assertTrue(settings["NS_THEME_A_ONLY"])

    def test_settings_file_and_overrides_beat_theme_defaults(self):
        with tmp_theme_path(DUMMY_THEMES), temporary_folder() as tmp:
            conf = os.path.join(tmp, "pelicanconf.py")
            with open(conf, "w") as f:
                f.write(
                    'THEME = "ns_theme_a"\nDIRECT_TEMPLATES = ["index", "archives"]\n'
                )
            # The settings file takes precedence over the theme default…
            settings = read_settings(conf)
            self.assertEqual(settings["DIRECT_TEMPLATES"], ["index", "archives"])
            # …and -e / override takes precedence over the settings file.
            settings = read_settings(conf, override={"DIRECT_TEMPLATES": ["index"]})
            self.assertEqual(settings["DIRECT_TEMPLATES"], ["index"])

    def test_jinja_dicts_are_merged_key_by_key(self):
        with tmp_theme_path(DUMMY_THEMES):
            settings = read_settings(
                None,
                override={
                    "THEME": "ns_theme_a",
                    "JINJA_FILTERS": {
                        "ns_theme_a_filter": str.upper,  # same key: user wins
                        "user_filter": str.lower,
                    },
                    "JINJA_GLOBALS": {"user_global": "from-user"},
                    "JINJA_TESTS": {"user_test": str.isupper},
                },
            )
        filters = settings["JINJA_FILTERS"]
        self.assertIs(filters["ns_theme_a_filter"], str.upper)
        self.assertIs(filters["user_filter"], str.lower)
        merged_globals = settings["JINJA_GLOBALS"]
        self.assertEqual(merged_globals["ns_theme_a_global"], "global-from-ns-theme-a")
        self.assertEqual(merged_globals["user_global"], "from-user")
        tests = settings["JINJA_TESTS"]
        self.assertIn("ns_theme_a_test", tests)
        self.assertIs(tests["user_test"], str.isupper)

    def test_theme_jinja_entries_work_without_user_settings(self):
        with tmp_theme_path(DUMMY_THEMES):
            settings = read_settings(None, override={"THEME": "ns_theme_a"})
        self.assertEqual(
            settings["JINJA_FILTERS"]["ns_theme_a_filter"]("x"),
            "filtered-by-ns-theme-a:x",
        )
        self.assertEqual(
            settings["JINJA_GLOBALS"]["ns_theme_a_global"], "global-from-ns-theme-a"
        )
        self.assertTrue(settings["JINJA_TESTS"]["ns_theme_a_test"]("x"))


class TestThemeSettingsKeys(unittest.TestCase):
    """THEME stays a path; the package details live in new keys."""

    def test_package_theme_keys(self):
        with tmp_theme_path(DUMMY_THEMES):
            settings = read_settings(None, override={"THEME": "ns_theme_a"})
            self.assertEqual(
                settings["THEME"], os.path.join(DUMMY_THEMES, "ns_theme_a")
            )
            self.assertEqual(settings["THEME_PACKAGE"], "pelican.themes.ns_theme_a")
            self.assertEqual(settings["THEME_VERSION"], "1.2.0")

            # A theme without __version__ and without a convention-named
            # distribution has no version.
            settings = read_settings(None, override={"THEME": "ns_theme_b"})
            self.assertEqual(settings["THEME_PACKAGE"], "pelican.themes.ns_theme_b")
            self.assertIsNone(settings["THEME_VERSION"])

    def test_directory_theme_keys(self):
        settings = read_settings(None)
        self.assertEqual(settings["THEME"], DEFAULT_THEME)
        self.assertIsNone(settings["THEME_PACKAGE"])
        self.assertIsNone(settings["THEME_VERSION"])

    def test_get_theme_defaults_ignores_THEME(self):
        # Users select themes via THEME, so a theme is not allowed to define
        # that setting and thus name itself as the default: such definitions
        # are dropped with a warning, and the module's own mapping is left untouched.
        module = types.ModuleType("pelican.themes.synthetic")
        # Set through the dict to avoid a constant-attribute assignment
        module.__dict__["DEFAULT_SETTINGS"] = {"THEME": "/somewhere", "OTHER": 1}
        sys.modules["pelican.themes.synthetic"] = module
        try:
            theme = ResolvedTheme(
                name="synthetic",
                path="/somewhere",
                package="pelican.themes.synthetic",
            )
            with self.assertLogs("pelican.themes._utils", level="WARNING") as logs:
                defaults = get_theme_defaults(theme)
            self.assertEqual(defaults, {"OTHER": 1})
            self.assertIn("Ignoring THEME", "\n".join(logs.output))
            self.assertIn("THEME", module.__dict__["DEFAULT_SETTINGS"])
        finally:
            del sys.modules["pelican.themes.synthetic"]

    def test_get_theme_defaults_accepts_modules(self):
        # Themes commonly expose modules to templates through JINJA_GLOBALS.
        # Those cannot be deep-copied, so only dicts and lists are copied.
        import datetime  # noqa: PLC0415

        module = types.ModuleType("pelican.themes.synthetic")
        module.__dict__["DEFAULT_SETTINGS"] = {
            "JINJA_GLOBALS": {"datetime": datetime},
            "MENUITEMS": [("Home", "/")],
        }
        sys.modules["pelican.themes.synthetic"] = module
        try:
            theme = ResolvedTheme(
                name="synthetic",
                path="/somewhere",
                package="pelican.themes.synthetic",
            )
            defaults = get_theme_defaults(theme)
            self.assertIs(defaults["JINJA_GLOBALS"]["datetime"], datetime)
            # Nested containers are still copies, so mutating them leaves
            # the theme's own mapping untouched.
            defaults["JINJA_GLOBALS"]["extra"] = 1
            defaults["MENUITEMS"].append(("About", "/about/"))
            original = module.__dict__["DEFAULT_SETTINGS"]
            self.assertNotIn("extra", original["JINJA_GLOBALS"])
            self.assertEqual(original["MENUITEMS"], [("Home", "/")])
        finally:
            del sys.modules["pelican.themes.synthetic"]


class TestThemePackageInfo(unittest.TestCase):
    """get_theme_package_info() finds the distribution owning a theme."""

    def test_conventional_distribution_name(self):
        with tmp_distribution(
            "pelican-theme-foo", "1.0", ["pelican/themes/foo/__init__.py"]
        ):
            info = get_theme_package_info("foo")
        self.assertEqual(info, ("1.0", "pelican-theme-foo"))

    def test_unconventional_distribution_name(self):
        # An existing theme that moved to the namespace layout but kept
        # its distribution name.
        with tmp_distribution("seafoam", "3.1", ["pelican/themes/seafoam/__init__.py"]):
            info = get_theme_package_info("seafoam")
        self.assertEqual(info, ("3.1", "seafoam"))

    def test_no_owning_distribution(self):
        with tmp_distribution("unrelated", "1.0", ["unrelated/__init__.py"]):
            info = get_theme_package_info("nope")
        self.assertEqual(info, (None, None))


class TestThemeInitialize(LoggedTestCase):
    """The theme's initialize() hook runs once per Pelican instance."""

    def _build(self):
        """Return `(settings, theme_module)` with the fixture theme."""
        with tmp_theme_path(DUMMY_THEMES):
            settings = read_settings(
                None,
                override={"THEME": "ns_theme_a", "PATH": CONTENT_DIR},
            )
            # Import while the fixture theme is on the namespace path;
            # theme resolution has already imported it, and the module
            # stays cached for the Pelican instances built below.
            theme_module = importlib.import_module("pelican.themes.ns_theme_a")
        return settings, theme_module

    def test_called_once_with_final_settings(self):
        settings, theme_module = self._build()
        theme_module.INITIALIZED.clear()

        Pelican(settings=settings)

        self.assertEqual(len(theme_module.INITIALIZED), 1)
        self.assertIs(theme_module.INITIALIZED[0], settings)
        # The hook sees the final settings…
        self.assertEqual(
            theme_module.INITIALIZED[0]["THEME_PACKAGE"], "pelican.themes.ns_theme_a"
        )
        self.assertTrue(os.path.isdir(theme_module.INITIALIZED[0]["THEME"]))

    def test_called_again_for_each_instance(self):
        # Autoreload builds a new Pelican object instance on every change, so
        # initialize() must be safe to call more than once.
        settings, theme_module = self._build()
        theme_module.INITIALIZED.clear()

        Pelican(settings=settings)
        Pelican(settings=self._build()[0])

        self.assertEqual(len(theme_module.INITIALIZED), 2)


class TestThemeFailures(LoggedTestCase):
    """A broken theme stops generation; a broken plugin does not."""

    def test_import_failure_stops_the_build(self):
        with tmp_theme_path(DUMMY_THEMES):
            with self.assertRaises(ValueError) as ctx:
                read_settings(
                    None,
                    override={"THEME": "ns_theme_broken", "PATH": CONTENT_DIR},
                )
        message = str(ctx.exception)
        self.assertIn("ns_theme_broken", message)
        self.assertIsInstance(ctx.exception.__cause__, RuntimeError)

    def test_initialize_failure_stops_the_build(self):
        with tmp_theme_path(DUMMY_THEMES):
            settings = read_settings(
                None,
                override={"THEME": "ns_theme_bad_init", "PATH": CONTENT_DIR},
            )
            with self.assertRaises(ValueError) as ctx:
                Pelican(settings=settings)
        message = str(ctx.exception)
        self.assertIn("ns_theme_bad_init", message)
        self.assertIsInstance(ctx.exception.__cause__, RuntimeError)

    def test_plugin_failure_is_logged_and_skipped(self):
        # A plugin that fails to register is logged and skipped, even in
        # a run where the theme fails too: the theme error still comes
        # out on top.
        with tmp_theme_path(DUMMY_THEMES):
            settings = read_settings(
                None,
                override={
                    "THEME": "ns_theme_bad_init",
                    "PATH": CONTENT_DIR,
                    "PLUGINS": ["failing_plugin"],
                    "PLUGIN_PATHS": [DUMMY_PLUGINS],
                },
            )
            with self.assertRaises(ValueError) as ctx:
                Pelican(settings=settings)
        self.assertIn("ns_theme_bad_init", str(ctx.exception))
        self.assertLogCountEqual(count=1, msg="Cannot register plugin")


class TestPackageThemeEndToEnd(LoggedTestCase):
    """Build sample content with a package theme."""

    def setUp(self):
        super().setUp()
        self.temp_output = mkdtemp(prefix="pelican_test_output.")
        self.temp_cache = mkdtemp(prefix="pelican_test_cache.")

    def tearDown(self):
        for path in [self.temp_output, self.temp_cache]:
            if os.path.exists(path):
                rmtree(path)
        super().tearDown()

    def test_build(self):
        with tmp_theme_path(DUMMY_THEMES):
            settings = read_settings(
                None,
                override={
                    "THEME": "ns_theme_a",
                    "PATH": CONTENT_DIR,
                    "OUTPUT_PATH": self.temp_output,
                    "CACHE_PATH": self.temp_cache,
                    "SITEURL": "http://example.com",
                    "TIMEZONE": "UTC",
                    # Disable unnecessary output that might cause failures
                    "ARCHIVES_SAVE_AS": "",
                    "CATEGORIES_SAVE_AS": "",
                    "TAGS_SAVE_AS": "",
                    "AUTHOR_SAVE_AS": "",
                    "AUTHORS_SAVE_AS": "",
                },
            )
            self.assertEqual(settings["THEME_PACKAGE"], "pelican.themes.ns_theme_a")
            pelican = Pelican(settings=settings)
            mute(True)(pelican.run)()

        # The theme's index.html rendered, and its `extends "!theme/base.html"`
        # resolved to the theme's own base template.
        index = os.path.join(self.temp_output, "index.html")
        self.assertTrue(os.path.exists(index))
        with open(index) as f:
            content = f.read()
        self.assertIn("Footer from ns_theme_a 1.2.0", content)
        self.assertIn("Test md File", content)

        # Article pages fall back to the Simple theme's templates, which
        # still inherit the theme's base template.
        article = os.path.join(self.temp_output, "test-md-file.html")
        self.assertTrue(os.path.exists(article))
        with open(article) as f:
            content = f.read()
        self.assertIn("Test md File", content)
        self.assertIn("Footer from ns_theme_a 1.2.0", content)

        # Static files were copied to output/theme/
        css = os.path.join(self.temp_output, "theme", "css", "main.css")
        self.assertTrue(os.path.exists(css))


class TestConfigureSettingsThemeResolution(unittest.TestCase):
    """configure_settings() alone resolves names to paths.

    This is the i18n_subsites case: subsites set THEME per language and
    call configure_settings() directly.
    """

    def test_package_theme_name_resolves_to_path(self):
        with tmp_theme_path(DUMMY_THEMES):
            settings = {
                "PATH": os.curdir,
                "THEME": "ns_theme_a",
                "SITEURL": "http://example.com",
                "LOCALE": "",
            }
            configure_settings(settings)
        self.assertEqual(settings["THEME"], os.path.join(DUMMY_THEMES, "ns_theme_a"))
        # No layering: the theme's defaults are not applied…
        self.assertNotIn("NS_THEME_A_ONLY", settings)
        # …but the package details describe the resolved theme.
        self.assertEqual(settings["THEME_PACKAGE"], "pelican.themes.ns_theme_a")
        self.assertEqual(settings["THEME_VERSION"], "1.2.0")

    def test_subsite_theme_replaces_package_details(self):
        # i18n_subsites copies the main site's settings, swaps THEME, and
        # calls configure_settings(); the package details must follow.
        with tmp_theme_path(DUMMY_THEMES):
            main = read_settings(None, override={"THEME": "ns_theme_a"})
            self.assertEqual(main["THEME_PACKAGE"], "pelican.themes.ns_theme_a")

            # Unchanged THEME: the package details are kept.
            settings = configure_settings(dict(main))
            self.assertEqual(settings["THEME_PACKAGE"], "pelican.themes.ns_theme_a")
            self.assertEqual(settings["THEME_VERSION"], "1.2.0")

            # A built-in theme name: no package.
            settings = configure_settings(dict(main, THEME="simple"))
            self.assertIsNone(settings["THEME_PACKAGE"])
            self.assertIsNone(settings["THEME_VERSION"])

            # Another theme package's name: that package.
            settings = configure_settings(dict(main, THEME="ns_theme_b"))
            self.assertEqual(
                settings["THEME"], os.path.join(DUMMY_THEMES, "ns_theme_b")
            )
            self.assertEqual(settings["THEME_PACKAGE"], "pelican.themes.ns_theme_b")
            self.assertIsNone(settings["THEME_VERSION"])

            # A path to some other theme directory: no package.
            other = os.path.join(DUMMY_THEMES, "legacy_dir")
            settings = configure_settings(dict(main, THEME=other))
            self.assertEqual(settings["THEME"], other)
            self.assertIsNone(settings["THEME_PACKAGE"])
            self.assertIsNone(settings["THEME_VERSION"])

    def test_missing_theme_still_raises(self):
        settings = {
            "PATH": os.curdir,
            "THEME": "no_such_theme",
            "SITEURL": "http://example.com",
            "LOCALE": "",
        }
        with self.assertRaises(ValueError):
            configure_settings(settings)
