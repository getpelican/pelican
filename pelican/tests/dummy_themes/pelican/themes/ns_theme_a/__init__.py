"""A theme package exercising the full theme interface."""

__version__ = "1.2.0"

# Records initialize() calls, so tests can verify the hook ran.
INITIALIZED = []


def _ns_theme_a_filter(value):
    return f"filtered-by-ns-theme-a:{value}"


def _ns_theme_a_test(value):
    return isinstance(value, str)


DEFAULT_SETTINGS = {
    # Overrides a Pelican default; the user's settings still win.
    "DIRECT_TEMPLATES": ["index"],
    "THEME_STATIC_PATHS": ["static"],
    # A setting only this theme defines.
    "NS_THEME_A_ONLY": True,
    "JINJA_FILTERS": {"ns_theme_a_filter": _ns_theme_a_filter},
    "JINJA_GLOBALS": {"ns_theme_a_global": "global-from-ns-theme-a"},
    "JINJA_TESTS": {"ns_theme_a_test": _ns_theme_a_test},
}


def initialize(settings):
    INITIALIZED.append(settings)
