"""Car Market Watch: pipeline de scraping pentru anunțuri auto cu alerte de preț.

Fluxul unei rulări (vezi cli.py):

    config.toml -> fetcher (politicos) -> parser (JSON din pagină)
                -> storage (SQLite) -> alerts (reguli) -> report (Markdown)
"""

__version__ = "1.0.0"
