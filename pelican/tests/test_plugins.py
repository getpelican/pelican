import importlib
import importlib.machinery
import os
import sys
import types
from contextlib import contextmanager

from pelican.plugins._utils import (
    _iter_editable_namespace_names,
    get_namespace_plugins,
    get_plugin_name,
    load_plugins,
    plugin_enabled,
)
from pelican.plugins.signals import signal
from pelican.tests.dummy_plugins.normal_plugin import normal_plugin
from pelican.tests.support import unittest


@contextmanager
def tmp_namespace_path(path):
    """Context manager for temporarily appending namespace plugin packages

    path: path containing the `pelican` folder

    This modifies the `pelican.__path__` and lets the `pelican.plugins`
    namespace package resolve it from that.
    """
    # This avoids calls to internal `pelican.plugins.__path__._recalculate()`
    # as it should not be necessary
    import pelican  # noqa: PLC0415

    old_path = pelican.__path__[:]
    try:
        pelican.__path__.append(os.path.join(path, "pelican"))
        yield
    finally:
        pelican.__path__ = old_path


@contextmanager
def tmp_editable_finder(
    mapping,
    module_name="__editable___pelican_fake_0_1_finder",
    with_mapping=True,
):
    """Context manager simulating setuptools' editable-install import hook

    mapping: dict of module name to source directory, as written by
    setuptools to the module-level `MAPPING` of the
    `__editable___*_finder` module it installs for a PEP 660 editable
    install. The packages it points to are importable, but not listed on any
    namespace package's `__path__`.

    The finder is appended to `sys.meta_path` for the duration of the `with`
    block. Afterwards, the finder, its module, and any module it made
    importable are removed again.
    """

    class EditableFinder:
        @classmethod
        def find_spec(cls, fullname, _path=None, _target=None):
            if not isinstance(mapping, dict) or fullname not in mapping:
                return None
            source_dir = os.path.dirname(mapping[fullname])
            return importlib.machinery.PathFinder.find_spec(fullname, [source_dir])

    EditableFinder.__module__ = module_name
    module = types.ModuleType(module_name)
    if with_mapping:
        # set through the dict to avoid a constant-attribute `setattr()` call
        module.__dict__["MAPPING"] = mapping
    sys.modules[module_name] = module
    sys.meta_path.append(EditableFinder)
    try:
        importlib.invalidate_caches()
        yield EditableFinder
    finally:
        sys.meta_path.remove(EditableFinder)
        sys.modules.pop(module_name, None)
        if isinstance(mapping, dict):
            for name in mapping:
                sys.modules.pop(name, None)
        importlib.invalidate_caches()


class PluginTest(unittest.TestCase):
    _PLUGIN_FOLDER = os.path.join(
        os.path.abspath(os.path.dirname(__file__)), "dummy_plugins"
    )
    _NS_PLUGIN_FOLDER = os.path.join(_PLUGIN_FOLDER, "namespace_plugin")
    _NORMAL_PLUGIN_FOLDER = os.path.join(_PLUGIN_FOLDER, "normal_plugin")
    _EDITABLE_PLUGIN_FOLDER = os.path.join(_PLUGIN_FOLDER, "editable_plugin")
    _EDITABLE_PLUGIN_PATH = os.path.join(
        _EDITABLE_PLUGIN_FOLDER, "pelican", "plugins", "editable_ns_plugin"
    )

    def test_namespace_path_modification(self):
        import pelican  # noqa: PLC0415
        import pelican.plugins  # noqa: PLC0415

        old_path = pelican.__path__[:]

        # not existing path
        path = os.path.join(self._PLUGIN_FOLDER, "foo")
        with tmp_namespace_path(path):
            self.assertIn(os.path.join(path, "pelican"), pelican.__path__)
            # foo/pelican does not exist, so it won't propagate
            self.assertNotIn(
                os.path.join(path, "pelican", "plugins"), pelican.plugins.__path__
            )
        # verify that we restored path back
        self.assertEqual(pelican.__path__, old_path)

        # existing path
        with tmp_namespace_path(self._NS_PLUGIN_FOLDER):
            self.assertIn(
                os.path.join(self._NS_PLUGIN_FOLDER, "pelican"), pelican.__path__
            )
            # /namespace_plugin/pelican exists, so it should be in
            self.assertIn(
                os.path.join(self._NS_PLUGIN_FOLDER, "pelican", "plugins"),
                pelican.plugins.__path__,
            )
        self.assertEqual(pelican.__path__, old_path)

    def test_get_namespace_plugins(self):
        # existing namespace plugins
        existing_ns_plugins = get_namespace_plugins()

        # with plugin
        with tmp_namespace_path(self._NS_PLUGIN_FOLDER):
            ns_plugins = get_namespace_plugins()
            self.assertEqual(len(ns_plugins), len(existing_ns_plugins) + 1)
            self.assertIn("pelican.plugins.ns_plugin", ns_plugins)
            self.assertEqual(
                ns_plugins["pelican.plugins.ns_plugin"].NAME, "namespace plugin"
            )

        # should be back to existing namespace plugins outside `with`
        ns_plugins = get_namespace_plugins()
        self.assertEqual(ns_plugins, existing_ns_plugins)

    def test_get_namespace_plugins_editable_install(self):
        existing_ns_plugins = get_namespace_plugins()
        mapping = {"pelican.plugins.editable_ns_plugin": self._EDITABLE_PLUGIN_PATH}

        with tmp_editable_finder(mapping):
            ns_plugins = get_namespace_plugins()
            self.assertEqual(len(ns_plugins), len(existing_ns_plugins) + 1)
            self.assertIn("pelican.plugins.editable_ns_plugin", ns_plugins)
            self.assertEqual(
                ns_plugins["pelican.plugins.editable_ns_plugin"].NAME,
                "editable namespace plugin",
            )

        # should be back to existing namespace plugins outside `with`
        self.assertEqual(get_namespace_plugins(), existing_ns_plugins)

    def test_get_namespace_plugins_editable_install_dedupes(self):
        existing_ns_plugins = get_namespace_plugins()
        mapping = {
            "pelican.plugins.ns_plugin": os.path.join(
                self._NS_PLUGIN_FOLDER, "pelican", "plugins", "ns_plugin"
            )
        }

        # the same plugin is reachable both through `__path__` and through the
        # editable-install mapping, and must still be listed only once
        with tmp_namespace_path(self._NS_PLUGIN_FOLDER), tmp_editable_finder(mapping):
            ns_plugins = get_namespace_plugins()
            self.assertEqual(len(ns_plugins), len(existing_ns_plugins) + 1)
            self.assertEqual(list(ns_plugins).count("pelican.plugins.ns_plugin"), 1)

    def test_load_plugins(self):
        def get_plugin_names(plugins):
            return {get_plugin_name(p) for p in plugins}

        # existing namespace plugins
        existing_ns_plugins = load_plugins({})

        with tmp_namespace_path(self._NS_PLUGIN_FOLDER):
            # with no `PLUGINS` setting, load namespace plugins
            plugins = load_plugins({})
            self.assertEqual(len(plugins), len(existing_ns_plugins) + 1, plugins)
            self.assertEqual(
                {"pelican.plugins.ns_plugin"} | get_plugin_names(existing_ns_plugins),
                get_plugin_names(plugins),
            )

            # disable namespace plugins with `PLUGINS = []`
            SETTINGS = {"PLUGINS": []}
            plugins = load_plugins(SETTINGS)
            self.assertEqual(len(plugins), 0, plugins)

            # with `PLUGINS`, load only specified plugins

            # normal plugin
            SETTINGS = {
                "PLUGINS": ["normal_plugin"],
                "PLUGIN_PATHS": [self._NORMAL_PLUGIN_FOLDER],
            }
            plugins = load_plugins(SETTINGS)
            self.assertEqual(len(plugins), 1, plugins)
            self.assertEqual({"normal_plugin"}, get_plugin_names(plugins))

            # normal submodule/subpackage plugins
            SETTINGS = {
                "PLUGINS": [
                    "normal_submodule_plugin.subplugin",
                    "normal_submodule_plugin.subpackage.subpackage",
                ],
                "PLUGIN_PATHS": [self._NORMAL_PLUGIN_FOLDER],
            }
            plugins = load_plugins(SETTINGS)
            self.assertEqual(len(plugins), 2, plugins)
            self.assertEqual(
                {
                    "normal_submodule_plugin.subplugin",
                    "normal_submodule_plugin.subpackage.subpackage",
                },
                get_plugin_names(plugins),
            )

            # ensure normal plugins are loaded only once
            SETTINGS = {
                "PLUGINS": ["normal_plugin"],
                "PLUGIN_PATHS": [self._NORMAL_PLUGIN_FOLDER],
            }
            plugins = load_plugins(SETTINGS)
            for plugin in load_plugins(SETTINGS):
                # The second load_plugins() should return the same plugin
                # objects as the first one
                self.assertIn(plugin, plugins)

            # namespace plugin short
            SETTINGS = {"PLUGINS": ["ns_plugin"]}
            plugins = load_plugins(SETTINGS)
            self.assertEqual(len(plugins), 1, plugins)
            self.assertEqual({"pelican.plugins.ns_plugin"}, get_plugin_names(plugins))

            # namespace plugin long
            SETTINGS = {"PLUGINS": ["pelican.plugins.ns_plugin"]}
            plugins = load_plugins(SETTINGS)
            self.assertEqual(len(plugins), 1, plugins)
            self.assertEqual({"pelican.plugins.ns_plugin"}, get_plugin_names(plugins))

            # normal and namespace plugin
            SETTINGS = {
                "PLUGINS": ["normal_plugin", "ns_plugin"],
                "PLUGIN_PATHS": [self._NORMAL_PLUGIN_FOLDER],
            }
            plugins = load_plugins(SETTINGS)
            self.assertEqual(len(plugins), 2, plugins)
            self.assertEqual(
                {"normal_plugin", "pelican.plugins.ns_plugin"},
                get_plugin_names(plugins),
            )

    def test_load_plugins_editable_install(self):
        def get_plugin_names(plugins):
            return {get_plugin_name(p) for p in plugins}

        mapping = {"pelican.plugins.editable_ns_plugin": self._EDITABLE_PLUGIN_PATH}

        with tmp_editable_finder(mapping):
            # with no `PLUGINS` setting, load namespace plugins
            plugins = get_plugin_names(load_plugins({}))
            self.assertIn("pelican.plugins.editable_ns_plugin", plugins)

            # namespace plugin short
            plugins = get_plugin_names(
                load_plugins({"PLUGINS": ["editable_ns_plugin"]})
            )
            self.assertEqual({"pelican.plugins.editable_ns_plugin"}, plugins)
            self.assertTrue(plugin_enabled("editable_ns_plugin", plugins))
            self.assertTrue(
                plugin_enabled("pelican.plugins.editable_ns_plugin", plugins)
            )

            # namespace plugin long
            plugins = get_plugin_names(
                load_plugins({"PLUGINS": ["pelican.plugins.editable_ns_plugin"]})
            )
            self.assertEqual({"pelican.plugins.editable_ns_plugin"}, plugins)

    def test_load_plugins_import_hook_without_mapping(self):
        def get_plugin_names(plugins):
            return {get_plugin_name(p) for p in plugins}

        mapping = {"pelican.plugins.editable_ns_plugin": self._EDITABLE_PLUGIN_PATH}

        # without `MAPPING`, the package can be imported but not discovered
        with tmp_editable_finder(mapping, with_mapping=False):
            plugins = get_plugin_names(load_plugins({}))
            self.assertNotIn("pelican.plugins.editable_ns_plugin", plugins)

            plugins = get_plugin_names(
                load_plugins({"PLUGINS": ["editable_ns_plugin"]})
            )
            self.assertEqual({"pelican.plugins.editable_ns_plugin"}, plugins)

            # the full name resolves through the import hook as well; drop the
            # cached module so the import is actually performed again
            sys.modules.pop("pelican.plugins.editable_ns_plugin", None)
            plugins = get_plugin_names(
                load_plugins({"PLUGINS": ["pelican.plugins.editable_ns_plugin"]})
            )
            self.assertEqual({"pelican.plugins.editable_ns_plugin"}, plugins)

    def test_editable_finder_mapping_filtering(self):
        # a synthetic namespace package, so the test does not depend on which
        # editable installs happen to exist in the test environment
        ns_pkg = types.SimpleNamespace(__name__="fake_namespace")
        plugin_path = self._EDITABLE_PLUGIN_PATH
        mapping = {
            "fake_namespace.plugin": plugin_path,
            # too deep: only direct subpackages of the namespace count
            "fake_namespace.plugin.sub": plugin_path,
            # outside the namespace package
            "pelican.plugins.editable_ns_plugin": plugin_path,
            "otherpkg": plugin_path,
            # not a string
            42: plugin_path,
        }

        with (
            tmp_editable_finder(mapping),
            # a finder module without a usable `MAPPING`
            tmp_editable_finder(
                None,
                module_name="__editable___pelican_none_0_1_finder",
                with_mapping=True,
            ),
            # a finder module that does not match setuptools' naming scheme
            tmp_editable_finder(
                mapping, module_name="pelican_fake_editable_finder", with_mapping=True
            ),
        ):
            names = list(_iter_editable_namespace_names(ns_pkg))
            self.assertEqual(names, ["fake_namespace.plugin"])

    def test_load_plugins_short_name_does_not_match_plain_modules(self):
        # `pelican.plugins.signals` is a module, not a package, so a short name
        # must not resolve to it
        with self.assertLogs("pelican.plugins._utils", level="ERROR"):
            plugins = load_plugins({"PLUGINS": ["signals"]})
        self.assertEqual(plugins, [])

    def test_get_plugin_name(self):
        self.assertEqual(
            get_plugin_name(normal_plugin),
            "pelican.tests.dummy_plugins.normal_plugin.normal_plugin",
        )

        class NoopPlugin:
            def register(self):
                pass

        self.assertEqual(
            get_plugin_name(NoopPlugin),
            "PluginTest.test_get_plugin_name.<locals>.NoopPlugin",
        )
        self.assertEqual(
            get_plugin_name(NoopPlugin()),
            "PluginTest.test_get_plugin_name.<locals>.NoopPlugin",
        )

    def test_plugin_enabled(self):
        def get_plugin_names(plugins):
            return [get_plugin_name(p) for p in plugins]

        with tmp_namespace_path(self._NS_PLUGIN_FOLDER):
            # with no `PLUGINS` setting, load namespace plugins
            SETTINGS = {}
            plugins = get_plugin_names(load_plugins(SETTINGS))
            self.assertTrue(plugin_enabled("ns_plugin", plugins))
            self.assertTrue(plugin_enabled("pelican.plugins.ns_plugin", plugins))
            self.assertFalse(plugin_enabled("normal_plugin", plugins))
            self.assertFalse(plugin_enabled("unknown", plugins))

            # disable namespace plugins with `PLUGINS = []`
            SETTINGS = {"PLUGINS": []}
            plugins = get_plugin_names(load_plugins(SETTINGS))
            self.assertFalse(plugin_enabled("ns_plugin", plugins))
            self.assertFalse(plugin_enabled("pelican.plugins.ns_plugin", plugins))
            self.assertFalse(plugin_enabled("normal_plugin", plugins))
            self.assertFalse(plugin_enabled("unknown", plugins))

            # with `PLUGINS`, load only specified plugins

            # normal plugin
            SETTINGS = {
                "PLUGINS": ["normal_plugin"],
                "PLUGIN_PATHS": [self._NORMAL_PLUGIN_FOLDER],
            }
            plugins = get_plugin_names(load_plugins(SETTINGS))
            self.assertFalse(plugin_enabled("ns_plugin", plugins))
            self.assertFalse(plugin_enabled("pelican.plugins.ns_plugin", plugins))
            self.assertTrue(plugin_enabled("normal_plugin", plugins))
            self.assertFalse(plugin_enabled("unknown", plugins))

            # normal submodule/subpackage plugins
            SETTINGS = {
                "PLUGINS": [
                    "normal_submodule_plugin.subplugin",
                    "normal_submodule_plugin.subpackage.subpackage",
                ],
                "PLUGIN_PATHS": [self._NORMAL_PLUGIN_FOLDER],
            }
            plugins = get_plugin_names(load_plugins(SETTINGS))
            self.assertFalse(plugin_enabled("ns_plugin", plugins))
            self.assertFalse(plugin_enabled("pelican.plugins.ns_plugin", plugins))
            self.assertFalse(plugin_enabled("normal_plugin", plugins))
            self.assertFalse(plugin_enabled("unknown", plugins))

            # namespace plugin short
            SETTINGS = {"PLUGINS": ["ns_plugin"]}
            plugins = get_plugin_names(load_plugins(SETTINGS))
            self.assertTrue(plugin_enabled("ns_plugin", plugins))
            self.assertTrue(plugin_enabled("pelican.plugins.ns_plugin", plugins))
            self.assertFalse(plugin_enabled("normal_plugin", plugins))
            self.assertFalse(plugin_enabled("unknown", plugins))

            # namespace plugin long
            SETTINGS = {"PLUGINS": ["pelican.plugins.ns_plugin"]}
            plugins = get_plugin_names(load_plugins(SETTINGS))
            self.assertTrue(plugin_enabled("ns_plugin", plugins))
            self.assertTrue(plugin_enabled("pelican.plugins.ns_plugin", plugins))
            self.assertFalse(plugin_enabled("normal_plugin", plugins))
            self.assertFalse(plugin_enabled("unknown", plugins))

            # normal and namespace plugin
            SETTINGS = {
                "PLUGINS": ["normal_plugin", "ns_plugin"],
                "PLUGIN_PATHS": [self._NORMAL_PLUGIN_FOLDER],
            }
            plugins = get_plugin_names(load_plugins(SETTINGS))
            self.assertTrue(plugin_enabled("ns_plugin", plugins))
            self.assertTrue(plugin_enabled("pelican.plugins.ns_plugin", plugins))
            self.assertTrue(plugin_enabled("normal_plugin", plugins))
            self.assertFalse(plugin_enabled("unknown", plugins))

    def test_blinker_is_ordered(self):
        """ensure that call order is connection order"""
        dummy_signal = signal("dummpy_signal")

        functions = []
        expected = []
        for i in range(50):
            # function appends value of i to a list
            def func(dummy_input, i=i):
                dummy_input.append(i)

            functions.append(func)
            # we expect functions to be run in the connection order
            dummy_signal.connect(func)
            expected.append(i)

        dummy_input = []
        dummy_signal.send(dummy_input)
        self.assertEqual(dummy_input, expected)
