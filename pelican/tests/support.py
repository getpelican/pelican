import locale
import logging
import os
import re
import subprocess
import sys
import unittest
from contextlib import contextmanager
from functools import wraps
from io import StringIO
from logging.handlers import BufferingHandler
from shutil import rmtree
from tempfile import mkdtemp

from pelican.contents import Article
from pelican.readers import default_metadata
from pelican.settings import DEFAULT_CONFIG

__all__ = [
    "get_article",
    "unittest",
]


@contextmanager
def tmp_theme_path(path):
    """Context manager for temporarily exposing theme packages.

    path: a directory whose entries are theme packages and theme
    directories, i.e. the contents of a `pelican/themes` directory.

    This replaces `pelican.themes.__path__` for the duration of the
    `with` block. The autouse fixture in `conftest.py` blocks
    discovery of themes installed in the environment, so tests see only
    the path given here.
    """
    import pelican.themes  # noqa: PLC0415

    old_path = pelican.themes.__path__
    try:
        pelican.themes.__path__ = [path]
        yield
    finally:
        pelican.themes.__path__ = old_path


@contextmanager
def tmp_distribution(name, version, files):
    """Context manager for temporarily installing distribution metadata.

    Writes a `.dist-info` directory for the distribution `name` at
    `version` whose RECORD lists `files`, and puts it on `sys.path`
    so :mod:`importlib.metadata` finds it. The listed files are created
    empty, because `Distribution.files` skips files that do not exist.
    """
    with temporary_folder() as folder:
        dist_info = os.path.join(
            folder, f"{name.replace('-', '_')}-{version}.dist-info"
        )
        os.mkdir(dist_info)
        with open(os.path.join(dist_info, "METADATA"), "w") as f:
            f.write(f"Metadata-Version: 2.1\nName: {name}\nVersion: {version}\n")
        with open(os.path.join(dist_info, "RECORD"), "w") as f:
            f.writelines(f"{file},,\n" for file in files)
        for file in files:
            path = os.path.join(folder, *file.split("/"))
            os.makedirs(os.path.dirname(path), exist_ok=True)
            open(path, "w").close()
        sys.path.insert(0, folder)
        try:
            yield
        finally:
            sys.path.remove(folder)


@contextmanager
def temporary_folder():
    """creates a temporary folder, return it and delete it afterwards.

    This allows to do something like this in tests:

        >>> with temporary_folder() as d:
            # do whatever you want
    """
    tempdir = mkdtemp()
    try:
        yield tempdir
    finally:
        rmtree(tempdir)


def isplit(s, sep=None):
    """Behaves like str.split but returns a generator instead of a list.

    >>> list(isplit('\tUse the force\n')) == '\tUse the force\n'.split()
    True
    >>> list(isplit('\tUse the force\n')) == ['Use', 'the', 'force']
    True
    >>> (list(isplit('\tUse the force\n', "e"))
         == '\tUse the force\n'.split("e"))
    True
    >>> list(isplit('Use the force', "e")) == 'Use the force'.split("e")
    True
    >>> list(isplit('Use the force', "e")) == ['Us', ' th', ' forc', '']
    True

    """
    sep, hardsep = r"\s+" if sep is None else re.escape(sep), sep is not None
    exp, pos, length = re.compile(sep), 0, len(s)
    while True:
        m = exp.search(s, pos)
        if not m:
            if pos < length or hardsep:
                #      ^ mimic "split()": ''.split() returns []
                yield s[pos:]
            break
        start = m.start()
        if pos < start or hardsep:
            #           ^ mimic "split()": includes trailing empty string
            yield s[pos:start]
        pos = m.end()


def mute(returns_output=False):
    """Decorate a function that prints to stdout, intercepting the output.
    If "returns_output" is True, the function will return a generator
    yielding the printed lines instead of the return values.

    The decorator literally hijack sys.stdout during each function
    execution, so be careful with what you apply it to.

    >>> def numbers():
        print "42"
        print "1984"
    ...
    >>> numbers()
    42
    1984
    >>> mute()(numbers)()
    >>> list(mute(True)(numbers)())
    ['42', '1984']

    """

    def decorator(func):
        @wraps(func)
        def wrapper(*args, **kwargs):
            saved_stdout = sys.stdout
            sys.stdout = StringIO()

            try:
                out = func(*args, **kwargs)
                if returns_output:
                    out = isplit(sys.stdout.getvalue().strip())
            finally:
                sys.stdout = saved_stdout

            return out

        return wrapper

    return decorator


def get_article(title, content, **extra_metadata):
    metadata = default_metadata(settings=DEFAULT_CONFIG)
    metadata["title"] = title
    if extra_metadata:
        metadata.update(extra_metadata)
    return Article(content, metadata=metadata)


def skipIfNoExecutable(executable):
    """Skip test if `executable` is not found

    Tries to run `executable` with subprocess to make sure it's in the path,
    and skips the tests if not found (if subprocess raises a `OSError`).
    """

    with open(os.devnull, "w") as fnull:
        try:
            res = subprocess.call(executable, stdout=fnull, stderr=fnull)
        except OSError:
            res = None

    if res is None:
        return unittest.skip(f"{executable} executable not found")

    return lambda func: func


def module_exists(module_name):
    """Test if a module is importable."""

    try:
        __import__(module_name)
    except ImportError:
        return False
    else:
        return True


def locale_available(locale_):
    old_locale = locale.setlocale(locale.LC_TIME)

    try:
        locale.setlocale(locale.LC_TIME, str(locale_))
    except locale.Error:
        return False
    else:
        locale.setlocale(locale.LC_TIME, old_locale)
        return True


def can_symlink():
    res = True
    try:
        with temporary_folder() as f:
            os.symlink(f, os.path.join(f, "symlink"))
    except OSError:
        res = False
    return res


def get_settings(**kwargs):
    """Provide tweaked setting dictionaries for testing

    Set keyword arguments to override specific settings.
    """
    settings = DEFAULT_CONFIG.copy()
    for key, value in kwargs.items():
        settings[key] = value
    return settings


def get_context(settings=None, **kwargs):
    context = settings.copy() if settings else {}
    context["generated_content"] = {}
    context["static_links"] = set()
    context["static_content"] = {}
    context.update(kwargs)
    return context


class LogCountHandler(BufferingHandler):
    """Capturing and counting logged messages."""

    def __init__(self, capacity=1000):
        super().__init__(capacity)

    def count_logs(self, msg=None, level=None):
        return len(
            [
                rec
                for rec in self.buffer
                if (msg is None or re.match(msg, rec.getMessage()))
                and (level is None or rec.levelno == level)
            ]
        )

    def count_formatted_logs(self, msg=None, level=None):
        return len(
            [
                rec
                for rec in self.buffer
                if (msg is None or re.search(msg, self.format(rec)))
                and (level is None or rec.levelno == level)
            ]
        )


def diff_subproc(first, second):
    """
    Return a subprocess that runs a diff on the two paths.

    Check results with::

        >>> out_stream, err_stream = proc.communicate()
        >>> didCheckFail = proc.returnCode != 0
    """
    return subprocess.Popen(
        [
            "git",
            "--no-pager",
            "diff",
            "--no-ext-diff",
            "--exit-code",
            "-w",
            first,
            second,
        ],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        encoding="utf-8",
    )


class LoggedTestCase(unittest.TestCase):
    """A test case that captures log messages."""

    def setUp(self):
        super().setUp()
        self._logcount_handler = LogCountHandler()
        logging.getLogger().addHandler(self._logcount_handler)

    def tearDown(self):
        logging.getLogger().removeHandler(self._logcount_handler)
        super().tearDown()

    def assertLogCountEqual(self, count=None, msg=None, **kwargs):
        actual = self._logcount_handler.count_logs(msg=msg, **kwargs)
        self.assertEqual(
            actual,
            count,
            msg=f"expected {count} occurrences of {msg!r}, but found {actual}",
        )


class TestCaseWithCLocale(unittest.TestCase):
    """Set locale to C for each test case, then restore afterward.

    Use utils.temporary_locale if you want a context manager ("with" statement).
    """

    def setUp(self):
        self.old_locale = locale.setlocale(locale.LC_ALL)
        locale.setlocale(locale.LC_ALL, "C")

    def tearDown(self):
        locale.setlocale(locale.LC_ALL, self.old_locale)
