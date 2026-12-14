"""Sphinx configuration; build through uv with the docs dependency group."""

from importlib.metadata import version as package_version

project = "fibo-table"
release = package_version("fibo-table")
version = release

extensions = [
    "sphinx.ext.autodoc",
    "sphinx.ext.doctest",
    "sphinx.ext.viewcode",
]
language = "en"
exclude_patterns = ["_build", ".DS_Store", "Thumbs.db"]

autodoc_member_order = "bysource"
autodoc_typehints = "description"

html_theme = "alabaster"
html_title = f"{project} {release} documentation"
