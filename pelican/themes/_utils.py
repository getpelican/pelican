"""Discovery and resolution helpers for theme packages.

Themes can be installed as Python packages under the `pelican.themes`
namespace package, the same way namespace plugins live under
`pelican.plugins`. This module mirrors `pelican.plugins._utils`, with
one important difference: listing installed themes never imports them,
so a single broken theme cannot break unrelated builds. Only the theme
in use is imported, and only when it is resolved.
"""

import importlib
import importlib.metadata
import importlib.util
import logging
import os
import pkgutil
import sys
from dataclasses import dataclass

import pelican.themes
from pelican.plugins._utils import _iter_editable_namespace_names

logger = logging.getLogger(__name__)

# Built-in themes are those shipped with Pelican itself. These names are reserved,
# so an installed theme package can never shadow them.
BUILTIN_THEMES = ("notmyidea", "simple")

# The theme used when nothing else is selected.
DEFAULT_THEME_NAME = "notmyidea"

# Directory of this module: the `pelican.themes` namespace directory,
# which holds the built-in themes and any theme directories installed
# by `pelican-themes`.
_THEMES_DIR = os.path.dirname(os.path.abspath(__file__))

_NAMESPACE = "pelican.themes"
_PREFIX = _NAMESPACE + "."


@dataclass(frozen=True)
class ResolvedTheme:
    """The outcome of resolving a `THEME` setting.

    Only values that can be pickled are stored here: the settings dictionary is
    cached along with the content, so it must not hold module objects.
    """

    # Short name of the theme, e.g. `"foo"` or `"notmyidea"`.
    name: str
    # Filesystem path to the theme directory.
    path: str
    # Import name of the theme package, or `None` for directory themes.
    package: str | None = None
    # Version of the theme package, or `None` when unknown.
    version: str | None = None


def iter_theme_packages():
    """Yield `(short_name, module_name)` for installed theme packages.

    Packages are discovered with :func:`pkgutil.iter_modules` on the
    `pelican.themes` namespace path; nothing is imported. Only real
    packages (those with an `__init__.py`) are listed, so the built-in
    themes and plain theme directories do not show up here.

    Pelican's own themes directory holds both Pip-installed packages
    and the themes that `pelican-themes` copies or links there, and the
    latter may have an `__init__.py` too (older themes that expose a
    `get_path()` function, for example). In that directory, a package
    is listed only if an installed distribution owns it, so themes
    managed by `pelican-themes` remain manageable by it and are never
    auto-detected.

    A theme installed with Setuptools' default editable mode is not on
    the namespace path, but is exposed through an import hook instead;
    such themes are listed too, after those found on the namespace path.
    """
    themes_dir = os.path.realpath(_THEMES_DIR)
    seen = set()
    for finder, name, ispkg in pkgutil.iter_modules(pelican.themes.__path__, _PREFIX):
        if not ispkg or name in seen:
            continue
        short_name = name[len(_PREFIX) :]
        finder_path = getattr(finder, "path", None)
        if (
            isinstance(finder_path, str)
            and os.path.realpath(finder_path) == themes_dir
            and not _is_owned_by_distribution(short_name)
        ):
            continue
        seen.add(name)
        yield short_name, name

    # Themes exposed only through an editable-install import hook. Sorted to
    # keep discovery deterministic; find_spec() confirms each is a package.
    for name in sorted(_iter_editable_namespace_names(pelican.themes)):
        if name in seen or _find_package_spec(name) is None:
            continue
        seen.add(name)
        yield name[len(_PREFIX) :], name


def resolve_theme(value, base_path=None):
    """Resolve a `THEME` setting value to a :class:`ResolvedTheme`.

    `value` may be `None`, a path to a theme directory, the name of a
    built-in theme, the name of an installed theme package (`foo`,
    `foo-bar`, or `pelican.themes.foo`), or the name of a theme
    directory installed by `pelican-themes`. `base_path` is the
    directory that relative paths resolve against — the settings file's
    directory — and defaults to the current directory.

    A `value` is `None` means the user never defined `THEME`, at which point
    resolution depends on the presence (or absence) of installed theme packages:
    none installed yields the built-in default theme, exactly one installed gets
    used automatically, and more than one installed is an error.

    Raises :exc:`ValueError` when the theme cannot be found or loaded.
    """
    if value is None:
        return _auto_activate_theme()

    if isinstance(value, os.PathLike):
        value = os.fspath(value)

    if not isinstance(value, str) or not value:
        raise ValueError(f"Could not find the theme {value!r}")

    # 1. An existing directory: a theme directory, absolute or relative
    #    to the settings file. This is the pre-Pelican-5.x behavior.
    candidate = (
        value if os.path.isabs(value) else os.path.join(base_path or os.curdir, value)
    )
    if os.path.isdir(candidate):
        return ResolvedTheme(
            name=os.path.basename(os.path.normpath(candidate)),
            path=os.path.abspath(candidate),
        )

    # 2. Built-in theme names are reserved; a theme package cannot shadow them.
    if value in BUILTIN_THEMES:
        path = os.path.join(_THEMES_DIR, value)
        if os.path.isdir(path):
            return ResolvedTheme(name=value, path=path)
        # A missing built-in means a broken installation; fall through to
        # the not-found error below rather than return a dead path.

    # 3. An installed theme package. `find_spec()` also covers editable
    #    installs that expose the package through an import hook instead
    #    of the namespace path.
    module_name = _package_module_name(value)
    if module_name is not None:
        spec = _find_package_spec(module_name)
        if spec is not None:
            return _import_theme_package(value, module_name, spec)

    # 4. A theme directory installed by `pelican-themes`, under any of
    #    the `pelican.themes` namespace paths.
    for entry in pelican.themes.__path__:
        legacy = os.path.join(entry, value)
        if os.path.isdir(legacy):
            return ResolvedTheme(name=value, path=os.path.abspath(legacy))

    # 5. Nothing matched.
    raise ValueError(_theme_not_found_message(value))


def get_theme_defaults(theme):
    """Return the `DEFAULT_SETTINGS` of a resolved theme package.

    The mapping and the dicts and lists nested in it are copied, so callers
    may mutate them; other values are shared with the theme. If a theme's
    `DEFAULT_SETTINGS` defines `THEME`, it is ignored with a warning:
    themes are not allowed to choose themselves as the default theme.
    Directory themes have no defaults.
    """
    if theme.package is None:
        return {}
    module = sys.modules.get(theme.package)
    if module is None:
        # resolve_theme() imported the package; nothing to pick up here.
        return {}
    defaults = getattr(module, "DEFAULT_SETTINGS", None)
    if defaults is None:
        return {}
    if not isinstance(defaults, dict):
        raise ValueError(
            f'Theme "{theme.package}" defines DEFAULT_SETTINGS as '
            f"{type(defaults).__name__}, expected a dict"
        )
    defaults = _copy_containers(defaults)
    if "THEME" in defaults:
        logger.warning(
            'Ignoring THEME in the DEFAULT_SETTINGS of theme "%s"; '
            "select the theme in your settings file or with -t/--theme.",
            theme.name,
        )
        defaults.pop("THEME")
    return defaults


def _copy_containers(value):
    """Copy nested dicts and lists, sharing every other value.

    Unlike :func:`copy.deepcopy`, this never fails on values that cannot
    be copied, such as the modules themes commonly put in
    `JINJA_GLOBALS` (e.g. `{"datetime": datetime}`).
    """
    if isinstance(value, dict):
        return {key: _copy_containers(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_copy_containers(item) for item in value]
    return value


def get_theme_package_info(name):
    """Return `(version, distribution)` for the theme package `name`.

    Best-effort metadata lookup that does not import the package. The
    distribution named by the packaging convention, `pelican-theme-<name>`,
    is tried first. A theme published under another name — such as an existing
    theme that moved to the namespace layout but kept its distribution name —
    is found by looking for the distribution whose files include the theme
    package. Both values are `None` when no owning distribution is found, which
    is also the case for editable installs.
    """
    distribution = _distribution_name(name)
    try:
        return importlib.metadata.version(distribution), distribution
    except importlib.metadata.PackageNotFoundError:
        pass
    dist = _find_owning_distribution(name)
    if dist is None:
        return None, None
    return dist.version, dist.metadata["Name"]


def get_theme_package_path(module_name):
    """Return the directory of the theme package `module_name`.

    Returns `None` when `module_name` is not an importable theme
    package.
    """
    spec = _find_package_spec(module_name)
    if spec is None:
        return None
    return os.path.dirname(spec.origin)


def _find_owning_distribution(name):
    """Return the installed distribution that ships the theme `name`."""
    target = f"pelican/themes/{name}/__init__.py"
    for dist in importlib.metadata.distributions():
        if any(file.as_posix() == target for file in dist.files or ()):
            return dist
    return None


def _is_owned_by_distribution(name):
    """Return True if an installed distribution ships the theme `name`.

    The distribution named by the packaging convention is checked first,
    so the full scan of installed distributions only happens for themes
    published under another name and for directories that no
    distribution owns. A conventional distribution that does not list
    its files is trusted to own the theme rather than treated as absent.
    """
    try:
        files = importlib.metadata.distribution(_distribution_name(name)).files
    except importlib.metadata.PackageNotFoundError:
        pass
    else:
        target = f"pelican/themes/{name}/__init__.py"
        if files is None or any(file.as_posix() == target for file in files):
            return True
    return _find_owning_distribution(name) is not None


def _distribution_name(name):
    """Return the distribution name implied by the packaging convention."""
    return f"pelican-theme-{name.replace('_', '-')}"


def _package_module_name(value):
    """Return the import name of the theme package `value` refers to.

    Accepts `foo`, `foo-bar` (hyphens become underscores), and
    `pelican.themes.foo`. Returns `None` for anything that cannot
    name a theme package, such as a dotted name outside the theme
    namespace or a value containing path separators.
    """
    if value.startswith(_PREFIX):
        suffix = value[len(_PREFIX) :]
        return value if suffix and "." not in suffix else None
    if "." in value or "/" in value or os.sep in value:
        return None
    return _PREFIX + value.replace("-", "_")


def _find_package_spec(name):
    """Return the spec for `name` if it is an importable theme package.

    Mirrors the plugin helper, but additionally requires a real
    `__init__.py`: `pelican.themes` is a namespace package, so a
    successful `find_spec()` for a plain directory — a built-in theme
    or a `pelican-themes` installation — yields a namespace spec
    without an origin, which is not a theme package.
    """
    try:
        spec = importlib.util.find_spec(name)
    except (ImportError, ValueError):
        return None
    if spec is None or spec.submodule_search_locations is None:
        return None
    origin = spec.origin
    if not (isinstance(origin, str) and os.path.basename(origin) == "__init__.py"):
        return None
    return spec


def _import_theme_package(value, module_name, spec):
    """Import a resolved theme package and build its :class:`ResolvedTheme`."""
    locations = spec.submodule_search_locations
    path = next(iter(locations)) if locations else os.path.dirname(spec.origin)
    try:
        importlib.import_module(module_name)
    except Exception as e:
        raise ValueError(f'Cannot load theme "{value}": {e}') from e
    module = sys.modules[module_name]
    short_name = module_name.rpartition(".")[2]
    return ResolvedTheme(
        name=short_name,
        path=path,
        package=module_name,
        version=_get_theme_version(module, short_name),
    )


def _get_theme_version(module, name):
    """Best-effort version for a theme package.

    Uses the module's `__version__` when present, then falls back to
    the owning distribution's metadata.
    """
    version = getattr(module, "__version__", None)
    if isinstance(version, str):
        return version
    dist_version, _ = get_theme_package_info(name)
    return dist_version


def _auto_activate_theme():
    """Pick the theme when the user never defined `THEME`.

    No installed theme package yields the built-in default. If exactly one is
    installed, it is used automatically. More than one installed is an error,
    because there is no way to tell which one the user wants. Directory themes
    and built-in themes do not count, because they are not packages.
    """
    packages = sorted(iter_theme_packages())

    # A discovered package that cannot be resolved is treated as not
    # installed, rather than failing the build over auto-detection.
    resolvable = []
    for short_name, module_name in packages:
        spec = _find_package_spec(module_name)
        if spec is not None:
            resolvable.append((short_name, module_name, spec))

    if not resolvable:
        return ResolvedTheme(
            name=DEFAULT_THEME_NAME,
            path=os.path.join(_THEMES_DIR, DEFAULT_THEME_NAME),
        )

    if len(resolvable) > 1:
        names = ", ".join(short_name for short_name, _, _ in resolvable)
        raise ValueError(
            f"Multiple theme packages are installed ({names}) and THEME "
            "is not set. Set THEME in pelicanconf.py or pass -t/--theme."
        )

    short_name, module_name, spec = resolvable[0]
    theme = _import_theme_package(short_name, module_name, spec)
    version = f" {theme.version}" if theme.version else ""
    logger.info('Using theme "%s"%s (auto-detected)', theme.name, version)
    return theme


def _theme_not_found_message(value):
    """Compose the error message for a theme that cannot be resolved."""
    lines = [f"Could not find the theme {value!r}."]
    packages = sorted(short_name for short_name, _ in iter_theme_packages())
    if packages:
        lines.append("Installed theme packages: " + ", ".join(packages) + ".")
    lines.append("Built-in themes: " + ", ".join(BUILTIN_THEMES) + ".")
    lines.append(
        "Theme directories are looked up relative to the settings file; "
        "use an absolute path for themes located elsewhere."
    )
    return "\n".join(lines)
