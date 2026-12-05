.. _theming-pelican:

Themes
######

There is a community-managed repository of `Pelican Themes`_ for people to share
and use.

Please note that while we do our best to review and merge theme contributions,
they are submitted by the Pelican community and thus may have varying levels of
support and interoperability.

Community themes can also be found on PyPI tagged with "`Framework ::
Pelican :: Themes`_".

.. _Framework :: Pelican :: Themes: https://pypi.org/search/?q=&o=-created&c=Framework+%3A%3A+Pelican+%3A%3A+Themes


Creating Themes
~~~~~~~~~~~~~~~

To generate its HTML output, Pelican uses the `Jinja
<https://palletsprojects.com/p/jinja/>`_ templating engine due to its flexibility and
straightforward syntax. If you want to create your own theme, feel free to take
inspiration from the `"simple" theme
<https://github.com/getpelican/pelican/tree/main/pelican/themes/simple/templates>`_.

To generate your site using a theme you have created (or downloaded manually
and then modified), you can specify that theme via the ``-t`` flag::

    pelican content -s pelicanconf.py -t /projects/your-site/themes/your-theme

If you'd rather not specify the theme on every invocation, you can define
``THEME`` in your settings to point to the location of your preferred theme.


Structure
=========

To make your own theme, you must follow the following structure::

    ├── static
    │   ├── css
    │   └── images
    └── templates
        ├── archives.html         // to display archives
        ├── article.html          // processed for each article
        ├── author.html           // processed for each author
        ├── authors.html          // must list all the authors
        ├── categories.html       // must list all the categories
        ├── category.html         // processed for each category
        ├── index.html            // the index (list all the articles)
        ├── page.html             // processed for each page
        ├── period_archives.html  // to display time-period archives
        ├── tag.html              // processed for each tag
        └── tags.html             // must list all the tags. Can be a tag cloud.

* `static` contains all the static assets, which will be copied to the output
  `theme` folder. The above filesystem layout includes CSS and image folders,
  but those are just examples. Put what you need here.

* `templates` contains all the templates that will be used to generate the
  content. The template files listed above are mandatory; you can add your own
  templates if it helps you keep things organized while creating your theme.


.. _theme-packages:

Theme Packages
==============

Themes can also be installed as Python packages under the ``pelican.themes``
namespace package, in the same way as :ref:`namespace plugins <plugins>`.
Package themes are installed via Pip or similar package management tools,
can declare dependencies such as the plugins a theme needs, and are
managed with the same tools as the rest of your Python environment.

.. note::

   Package themes are managed by your package manager, not by
   :doc:`pelican-themes`: ``pelican-themes -l`` lists them, but ``-r``,
   ``-i``, ``-U``, and ``-s`` will refuse to act on them. Uninstall a packaged
   theme with your package manager instead, such as via:
   ``pip uninstall pelican-theme-foo``

Package layout
--------------

A theme package will be installed under ``pelican/themes/<name>/`` and follows
the same directory conventions as any other theme (``templates/``, and by default
``static/``)::

    pelican-theme-foo/                 # distribution name: pelican-theme-<name>
    ├── pyproject.toml
    └── pelican/                       # no __init__.py
        └── themes/                    # no __init__.py
            └── foo/                   # import name: pelican.themes.foo
                ├── __init__.py        # required; may be empty
                ├── templates/         # required (convention)
                └── static/            # default THEME_STATIC_PATHS

.. warning::

   The ``pelican`` and ``pelican/themes`` folders must **not** contain an
   ``__init__.py`` file — shipping one would overwrite Pelican's own files.
   Keep those folders empty besides the theme folder itself, and contain all
   of your theme's files under ``pelican/themes/<name>/``.

A minimal ``pyproject.toml`` using the Hatchling build backend::

    [build-system]
    requires = ["hatchling"]
    build-backend = "hatchling.build"

    [tool.hatch.build.targets.wheel]
    packages = ["pelican"]

    [project]
    name = "pelican-theme-foo"
    version = "1.0.0"
    classifiers = ["Framework :: Pelican :: Themes"]

The ``uv_build`` backend works with ``module-name = "pelican.themes.foo"`` and
``module-root = ""``. With Setuptools, enable ``namespaces = true``.

Pelican detects theme packages installed in editable/development mode
(``pip install -e .``), including Setuptools' default editable mode. If a theme
installed with another build backend is not detected, select it explicitly
with ``THEME``. For Setuptools, another option is to reinstall with
``pip install -e . --config-settings editable_mode=compat``.

Selecting a package theme
-------------------------

Install the package (for example, ``pip install pelican-theme-foo``), then
reference it by name — the short name or the full
import name — in ``THEME`` or via ``-t``/``--theme``::

    THEME = "foo"
    # or: pelican content -t foo

If ``THEME`` is not set at all, Pelican auto-detects: with no theme packages
installed it uses the built-in ``notmyidea`` theme; with exactly one theme
package installed it uses that package and logs it; with several installed it
stops and asks you to set ``THEME`` or pass ``-t``/``--theme``. Directory
themes and built-in themes never count toward auto-detection.

The theme module interface
--------------------------

Everything in ``pelican/themes/<name>/__init__.py`` is optional; an empty
``__init__.py`` is a valid theme. A theme may provide:

``__version__``
    A version string, exposed to templates as ``THEME_VERSION``. Without it,
    Pelican uses the version of the distribution that installed the theme,
    if it can find one.

``DEFAULT_SETTINGS``
    A dictionary of settings the theme would like to provide defaults for.
    Theme defaults rank below the user's settings but above Pelican's own::

        Pelican defaults < theme defaults < settings file < -e overrides

    This is the only way for a theme to change Pelican's defaults — such as
    ``DIRECT_TEMPLATES`` or ``THEME_STATIC_PATHS`` — without overriding the
    user. ``JINJA_FILTERS``, ``JINJA_GLOBALS``, and ``JINJA_TESTS`` are
    merged key by key with the user's entries, and the user's entry wins on
    duplicates, so a theme can add Jinja customizations without a plugin. A
    ``THEME`` entry in ``DEFAULT_SETTINGS`` is ignored with a warning.

``initialize(settings)``
    Called once per Pelican instance, after the plugins are registered — so
    ``plugin_enabled`` works — and before any signal fires, with the final
    settings dictionary. Use it for housekeeping, injecting variables, and
    connecting to signals. It must be safe to call more than once: autoreload
    builds a new ``Pelican`` on every change, and blinker skips duplicate
    signal connections.

Unlike a plugin, a theme failure is fatal: if the chosen theme package cannot
be imported, or its ``initialize()`` raises, Pelican stops with an error
naming the theme. A site cannot render without its single theme, whereas a
plugin ``register()`` failure is logged and skipped.

.. note::

   Tools that call ``configure_settings()`` directly — such as the
   i18n_subsites plugin, which sets ``THEME`` per language — get the theme's
   path but not its ``DEFAULT_SETTINGS``. ``THEME_PACKAGE`` and
   ``THEME_VERSION`` are updated to match the new ``THEME``, so a ``Pelican``
   instance built from those settings calls that theme's ``initialize()``.

Migrating an existing theme
---------------------------

Themes published as regular Python packages that expose a ``get_path()``
function — Seafoam, Plumage, and Alchemy, for example — keep working:
``THEME`` still accepts paths. To move to the namespace layout, add the
``pelican/themes/<name>/`` structure above and keep a top-level shim for a
release or two. The distribution can keep its existing name; ``pelican-themes``
finds the distribution that installed the theme either way.


.. _templates-variables:

Templates and Variables
=======================

The idea is to use a simple syntax that you can embed into your HTML pages.
This document describes which templates should exist in a theme, and which
variables will be passed to each template at generation time.

All templates will receive the variables defined in your settings file, as long
as they are in all-caps. You can access them directly.


.. _common_variables:

Common Variables
----------------

All of these settings will be available to all templates.

=============== ===================================================
Variable        Description
=============== ===================================================
output_file     The name of the file currently being generated. For
                instance, when Pelican is rendering the home page,
                output_file will be "index.html".
articles        The list of articles, ordered descending by date.
                All the elements are `Article` objects, so you can
                access their attributes (e.g. title, summary, author
                etc.). Sometimes this is shadowed (for instance, in
                the tags page). You will then find info about it
                in the `all_articles` variable.
dates           The same list of articles, but ordered by date,
                ascending.
hidden_articles The list of hidden articles
drafts          The list of draft articles
period_archives A dictionary containing elements related to
                time-period archives (if enabled). See the section
                :ref:`Listing and Linking to Period Archives
                <period_archives_variable>` for details.
authors         A list of (author, articles) tuples, containing all
                the authors and corresponding articles (values)
categories      A list of (category, articles) tuples, containing
                all the categories and corresponding articles (values)
tags            A list of (tag, articles) tuples, containing all
                the tags and corresponding articles (values)
pages           The list of pages
hidden_pages    The list of hidden pages
draft_pages     The list of draft pages
=============== ===================================================


Sorting
-------

URL wrappers (currently categories, tags, and authors), have comparison methods
that allow them to be easily sorted by name::

    {% for tag, articles in tags|sort %}

If you want to sort based on different criteria, `Jinja's sort command`__ has a
number of options.

__ https://jinja.palletsprojects.com/en/latest/templates/#sort


Date Formatting
---------------

Pelican formats the date according to your settings and locale
(``DATE_FORMATS``/``DEFAULT_DATE_FORMAT``) and provides a ``locale_date``
attribute. On the other hand, the ``date`` attribute will be a `datetime`_
object. If you need custom formatting for a date different than your settings,
use the Jinja filter ``strftime`` that comes with Pelican. Usage is same as
Python `strftime`_ format, but the filter will do the right thing and format
your date according to the locale given in your settings::

    {{ article.date|strftime('%d %B %Y') }}

.. _datetime: https://docs.python.org/3/library/datetime.html#datetime-objects
.. _strftime: https://docs.python.org/3/library/datetime.html#strftime-strptime-behavior

Checking Loaded Plugins
-----------------------

Pelican provides a ``plugin_enabled`` Jinja test for checking if a certain plugin
is enabled. This test accepts a plugin name as a string and will return a Boolean.
Namespace plugins can be specified by full name (``pelican.plugins.plugin_name``)
or short name (``plugin_name``). The following example uses the ``webassets`` plugin
to minify CSS if the plugin is enabled and otherwise falls back to regular CSS::

    {% if "webassets" is plugin_enabled %}
        {% assets filters="cssmin", output="css/style.min.css", "css/style.scss" %}
            <link rel="stylesheet" href="{{SITEURL}}/{{ASSET_URL}}">
        {% endassets %}
    {% else %}
        <link rel="stylesheet" href="{{SITEURL}}/css/style.css}">
    {% endif %}


index.html
----------

This is the home page or index of your blog, generated at ``index.html``.

If pagination is active, subsequent pages will reside in
``index{number}.html``.

======================  ===================================================
Variable                Description
======================  ===================================================
articles_paginator      A paginator object for the list of articles
articles_page           The current page of articles
articles_previous_page  The previous page of articles (``None`` if page does
                        not exist)
articles_next_page      The next page of articles (``None`` if page does
                        not exist)
dates_paginator         A paginator object for the article list, ordered by
                        date, ascending.
dates_page              The current page of articles, ordered by date,
                        ascending.
dates_previous_page     The previous page of articles, ordered by date,
                        ascending (``None`` if page does not exist)
dates_next_page         The next page of articles, ordered by date,
                        ascending (``None`` if page does not exist)
page_name               'index' -- useful for pagination links
======================  ===================================================


author.html
-------------

This template will be processed for each of the existing authors, with output
generated according to the ``AUTHOR_SAVE_AS`` setting (`Default:`
``author/{slug}.html``). If pagination is active, subsequent pages will by
default reside at ``author/{slug}{number}.html``.

======================  ===================================================
Variable                Description
======================  ===================================================
author                  The name of the author being processed
articles                Articles by this author
dates                   Articles by this author, but ordered by date,
                        ascending
articles_paginator      A paginator object for the list of articles
articles_page           The current page of articles
articles_previous_page  The previous page of articles (``None`` if page does
                        not exist)
articles_next_page      The next page of articles (``None`` if page does
                        not exist)
dates_paginator         A paginator object for the article list, ordered by
                        date, ascending.
dates_page              The current page of articles, ordered by date,
                        ascending.
dates_previous_page     The previous page of articles, ordered by date,
                        ascending (``None`` if page does not exist)
dates_next_page         The next page of articles, ordered by date,
                        ascending (``None`` if page does not exist)
page_name               AUTHOR_URL where everything after `{slug}` is
                        removed -- useful for pagination links
======================  ===================================================


category.html
-------------

This template will be processed for each of the existing categories, with
output generated according to the ``CATEGORY_SAVE_AS`` setting (`Default:`
``category/{slug}.html``). If pagination is active, subsequent pages will by
default reside at ``category/{slug}{number}.html``.

======================  ===================================================
Variable                Description
======================  ===================================================
category                The name of the category being processed
articles                Articles for this category
dates                   Articles for this category, but ordered by date,
                        ascending
articles_paginator      A paginator object for the list of articles
articles_page           The current page of articles
articles_previous_page  The previous page of articles (``None`` if page does
                        not exist)
articles_next_page      The next page of articles (``None`` if page does
                        not exist)
dates_paginator         A paginator object for the list of articles,
                        ordered by date, ascending
dates_page              The current page of articles, ordered by date,
                        ascending
dates_previous_page     The previous page of articles, ordered by date,
                        ascending (``None`` if page does not exist)
dates_next_page         The next page of articles, ordered by date,
                        ascending (``None`` if page does not exist)
page_name               CATEGORY_URL where everything after `{slug}` is
                        removed -- useful for pagination links
======================  ===================================================


article.html
-------------

This template will be processed for each article, with output generated
according to the ``ARTICLE_SAVE_AS`` setting (`Default:` ``{slug}.html``). The
following variables are available when rendering.

=============   ===================================================
Variable        Description
=============   ===================================================
article         The article object to be displayed
category        The name of the category for the current article
=============   ===================================================

Any metadata that you put in the header of the article source file will be
available as fields on the ``article`` object. The field name will be the same
as the name of the metadata field, except in all-lowercase characters.

For example, you could add a field called `FacebookImage` to your article
metadata, as shown below:

.. code-block:: md

    Title: I love Python more than music
    Date: 2013-11-06 10:06
    Tags: personal, python
    Category: Tech
    Slug: python-je-l-aime-a-mourir
    Author: Francis Cabrel
    FacebookImage: http://franciscabrel.com/images/pythonlove.png

This new metadata will be made available as `article.facebookimage` in your
`article.html` template. This would allow you, for example, to specify an image
for the Facebook open graph tags that will change for each article:

.. code-block:: html+jinja

    <meta property="og:image" content="{{ article.facebookimage }}"/>


page.html
---------

This template will be processed for each page, with output generated according
to the ``PAGE_SAVE_AS`` setting (`Default:` ``pages/{slug}.html``). The
following variables are available when rendering.

=============   ===================================================
Variable        Description
=============   ===================================================
page            The page object to be displayed. You can access its
                title, slug, and content.
=============   ===================================================


tag.html
--------

This template will be processed for each tag, with output generated according
to the ``TAG_SAVE_AS`` setting (`Default:` ``tag/{slug}.html``). If pagination
is active, subsequent pages will by default reside at
``tag/{slug}{number}.html``.

======================  ===================================================
Variable                Description
======================  ===================================================
tag                     The name of the tag being processed
articles                Articles related to this tag
dates                   Articles related to this tag, but ordered by date,
                        ascending
articles_paginator      A paginator object for the list of articles
articles_page           The current page of articles
articles_previous_page  The previous page of articles (``None`` if page does
                        not exist)
articles_next_page      The next page of articles (``None`` if page does
                        not exist)
dates_paginator         A paginator object for the list of articles,
                        ordered by date, ascending
dates_page              The current page of articles, ordered by date,
                        ascending
dates_previous_page     The previous page of articles, ordered by date,
                        ascending (``None`` if page does not exist)
dates_next_page         The next page of articles, ordered by date,
                        ascending (``None`` if page does not exist)
page_name               TAG_URL where everything after `{slug}` is removed
                        -- useful for pagination links
======================  ===================================================


period_archives.html
--------------------

This template will be processed for each year of your posts if a path for
``YEAR_ARCHIVE_SAVE_AS`` is defined, each month if ``MONTH_ARCHIVE_SAVE_AS`` is
defined, and each day if ``DAY_ARCHIVE_SAVE_AS`` is defined.

===================     ===================================================
Variable                Description
===================     ===================================================
period                  A tuple of the form (`year`, `month`, `day`) that
                        indicates the current time period. `year` and `day`
                        are numbers while `month` is a string. This tuple
                        only contains `year` if the time period is a
                        given year. It contains both `year` and `month`
                        if the time period is over years and months and
                        so on.
period_num              A tuple of the form (``year``, ``month``, ``day``),
                        as in ``period``, except all values are numbers.

===================     ===================================================

You can see an example of how to use `period` in the `"simple" theme
period_archives.html template
<https://github.com/getpelican/pelican/blob/main/pelican/themes/simple/templates/period_archives.html>`_.


.. _period_archives_variable:

Listing and Linking to Period Archives
""""""""""""""""""""""""""""""""""""""

The ``period_archives`` variable can be used to generate a list of links to
the set of period archives that Pelican generates. As a :ref:`common variable
<common_variables>`, it is available for use in any template, so you
can implement such an index in a custom direct template, or in a sidebar
visible across different site pages.

``period_archives`` is a dict that may contain ``year``, ``month``, and/or
``day`` keys, depending on which ``*_ARCHIVE_SAVE_AS`` settings are enabled.
The corresponding value is a list of dicts, where each dict in turn represents
a time period (ordered according to the ``NEWEST_FIRST_ARCHIVES`` setting)
with the following keys and values:

===================     ===================================================
Key                     Value
===================     ===================================================
period                  The same tuple as described in
                        ``period_archives.html``, e.g.
                        ``(2023, 'June', 18)``.
period_num              The same tuple as described in
                        ``period_archives.html``, e.g. ``(2023, 6, 18)``.
url                     The URL to the period archive page, e.g.
                        ``posts/2023/06/18/``. This is controlled by the
                        corresponding ``*_ARCHIVE_URL`` setting.
save_as                 The path to the save location of the period archive
                        page file, e.g. ``posts/2023/06/18/index.html``.
                        This is used internally by Pelican and is usually
                        not relevant to themes.
articles                A list of :ref:`Article <object-article>` objects
                        that fall under the time period.
dates                   Same list as ``articles``, but ordered according
                        to the ``NEWEST_FIRST_ARCHIVES`` setting.
===================     ===================================================

Here is an example of how ``period_archives`` can be used in a template:

.. code-block:: html+jinja

    <ul>
    {% for archive in period_archives.month %}
        <li>
            <a href="{{ SITEURL }}/{{ archive.url }}">
                {{ archive.period | reverse | join(' ') }} ({{ archive.articles|count }})
            </a>
        </li>
    {% endfor %}
    </ul>

You can change ``period_archives.month`` in the ``for`` statement to
``period_archives.year`` or ``period_archives.day`` as appropriate, depending
on the time period granularity desired.


Objects
=======

Detail objects attributes that are available and useful in templates. Not all
attributes are listed here, this is a selection of attributes considered useful
in a template.

.. _object-article:

Article
-------

The string representation of an Article is the `source_path` attribute.

======================  ===================================================
Attribute               Description
======================  ===================================================
author                  The :ref:`Author <object-author_cat_tag>` of
                        this article.
authors                 A list of :ref:`Authors <object-author_cat_tag>`
                        of this article.
category                The :ref:`Category <object-author_cat_tag>`
                        of this article.
content                 The rendered content of the article.
date                    Datetime object representing the article date.
date_format             Either default date format or locale date format.
default_template        Default template name.
in_default_lang         Boolean representing if the article is written
                        in the default language.
lang                    Language of the article.
locale_date             Date formatted by the `date_format`.
metadata                Article header metadata `dict`.
save_as                 Location to save the article page.
slug                    Page slug.
source_path             Full system path of the article source file.
relative_source_path    Relative path from PATH_ to the article source file.
status                  The article status, can be any of 'published' or
                        'draft'.
summary                 Rendered summary content.
tags                    List of :ref:`Tag <object-author_cat_tag>`
                        objects.
template                Template name to use for rendering.
title                   Title of the article.
translations            List of translations
                        :ref:`Article <object-article>` objects.
url                     URL to the article page.
======================  ===================================================

.. _PATH: settings.html#PATH


.. _object-author_cat_tag:

Author / Category / Tag
-----------------------

The string representation of those objects is the `name` attribute.

===================     ===================================================
Attribute               Description
===================     ===================================================
name                    Name of this object [1]_.
page_name               Author page name.
save_as                 Location to save the author page.
slug                    Page slug.
url                     URL to the author page.
===================     ===================================================

.. [1] for Author object, coming from `:authors:` or `AUTHOR`.

.. _object-page:

Page
----

The string representation of a Page is the `source_path` attribute.

=====================  ===================================================
Attribute              Description
=====================  ===================================================
author                 The :ref:`Author <object-author_cat_tag>` of
                       this page.
content                The rendered content of the page.
date                   Datetime object representing the page date.
date_format            Either default date format or locale date format.
default_template       Default template name.
in_default_lang        Boolean representing if the article is written
                       in the default language.
lang                   Language of the article.
locale_date            Date formatted by the `date_format`.
metadata               Page header metadata `dict`.
save_as                Location to save the page.
slug                   Page slug.
source_path            Full system path of the page source file.
relative_source_path   Relative path from PATH_ to the page source file.
status                 The page status, can be any of 'published', 'hidden' or
                       'draft'.
summary                Rendered summary content.
tags                   List of :ref:`Tag <object-author_cat_tag>`
                       objects.
template               Template name to use for rendering.
title                  Title of the page.
translations           List of translations
                       :ref:`Article <object-article>` objects.
url                    URL to the page.
=====================  ===================================================

.. _PATH: settings.html#PATH


Feeds
=====

The feed variables changed in 3.0. Each variable now explicitly lists ATOM or
RSS in the name. ATOM is still the default. Old themes will need to be updated.
Here is a complete list of the feed variables::

    AUTHOR_FEED_ATOM
    AUTHOR_FEED_RSS
    CATEGORY_FEED_ATOM
    CATEGORY_FEED_RSS
    FEED_ALL_ATOM
    FEED_ALL_RSS
    FEED_ATOM
    FEED_RSS
    TAG_FEED_ATOM
    TAG_FEED_RSS
    TRANSLATION_FEED_ATOM
    TRANSLATION_FEED_RSS


Inheritance
===========

Since version 3.0, Pelican supports inheritance from the ``simple`` theme, so
you can re-use the ``simple`` theme templates in your own themes.

If one of the mandatory files in the ``templates/`` directory of your theme is
missing, it will be replaced by the matching template from the ``simple``
theme. So if the HTML structure of a template in the ``simple`` theme is right
for you, you don't have to write a new template from scratch.

You can also extend templates from the ``simple`` theme in your own themes by
using the ``{% extends %}`` directive as in the following example:

.. code-block:: html+jinja

    {% extends "!simple/index.html" %}   <!-- extends the ``index.html`` template from the ``simple`` theme -->

    {% extends "index.html" %}   <!-- "regular" extending -->


Example
-------

With this system, it is possible to create a theme with just one file.

main.css
""""""""

The file is ``static/css/main.css`` (the default ``CSS_FILE``):

.. code-block:: css

    body {
        font-family : monospace ;
        font-size : 100% ;
        background-color : white ;
        color : #111 ;
        width : 80% ;
        min-width : 400px ;
        min-height : 200px ;
        padding : 1em ;
        margin : 5% 10% ;
        border : thin solid gray ;
        border-radius : 5px ;
        display : block ;
    }

    a:link    { color : blue ; text-decoration : none ;      }
    a:hover   { color : blue ; text-decoration : underline ; }
    a:visited { color : blue ;                               }

    h1 a { color : inherit !important }
    h2 a { color : inherit !important }
    h3 a { color : inherit !important }
    h4 a { color : inherit !important }
    h5 a { color : inherit !important }
    h6 a { color : inherit !important }

    pre {
        margin : 2em 1em 2em 4em ;
    }

    #menu li {
        display : inline ;
    }

    #post-list {
        margin-bottom : 1em ;
        margin-top : 1em ;
    }

Custom templates
""""""""""""""""

If you want to customise the templates as well, you can extend them. For
example, to add a custom footer, create a ``templates/base.html``:

.. code-block:: html+jinja

    {% extends "!simple/base.html" %}

    {% block footer %}
        <p>Custom footer</p>
    {{ super() }}
    {% endblock %}

1. On the first line, we extend the ``base.html`` template from the ``simple``
   theme, so we don't have to rewrite the entire file.
2. On the third line, we open the ``footer`` block which has already been
   defined in the ``simple`` theme.
3. On the fourth line, we insert the extra footer content.
4. On the fifth line, the function ``super()`` keeps the content previously
   inserted in the ``head`` block.
5. On the last line, we close the ``footer`` block.

This file will be extended by all the other templates, so the custom footer
will appear on all pages.


.. Links

.. _`Pelican Themes`: https://github.com/getpelican/pelican-themes
