"""
pipeline/config.py — Civic Radar Phase 1 type vocabulary.

Behavior-neutral introduction of:
  * ``SourceConfig`` — discriminated union of four frozen dataclasses
    describing Plainville (and future) source instances.
  * ``PlatformScraper`` — runtime-checkable ``Protocol`` that concrete
    scrapers will implement in Phase 2+.
  * ``PLATFORM_REGISTRY`` / ``register_platform`` / ``get_platform_scraper``
    — dispatch trio. Wired but intentionally empty in Phase 1.

Phase 1 is type-level work only. This module does no I/O, registers no
scrapers at import time, and is not yet imported by ``scheduler``,
``status``, ``source_check``, ``source_import``, ``digest``, or
``summarize``. Phase 2+ refactors will begin consuming it.

Source spec: ``C:\\Users\\wehme\\Dev\\civic-radar\\Civic Radar\\PHASE-1-SPEC.md``.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any, Literal, Protocol, runtime_checkable

from pipeline.db import DB
from pipeline.source_checks import SourceCheckResult

# ---------------------------------------------------------------------------
# Discriminator type
# ---------------------------------------------------------------------------


type PlatformName = Literal["civicplus", "boarddocs", "custom_web", "python_module"]


# ---------------------------------------------------------------------------
# Configuration dataclasses
#
# All configs use ``kw_only=True`` because (a) the base has non-default
# fields followed by a default field, and (b) every worked example in the
# spec constructs configs by keyword. ``slots=True`` keeps memory tight
# and makes typos at construction time raise immediately.
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True, kw_only=True)
class SourceConfigBase:
    """Common identity fields for a source. Not instantiated directly."""

    platform: PlatformName
    name: str
    enabled: bool = True


@dataclass(frozen=True, slots=True, kw_only=True)
class CivicPlusSourceConfig(SourceConfigBase):
    """CivicPlus AgendaCenter source. Multi-body: one instance covers
    every body the AgendaCenter publishes, with ``priority_bodies``
    filtering which ones get summarized and surfaced."""

    platform: Literal["civicplus"] = "civicplus"
    base_url: str = ""
    rate_limit_seconds: float = 1.5
    user_agent: str = ""
    priority_bodies: tuple[str, ...] = ()
    body_name_overrides: Mapping[str, str] = field(default_factory=dict)
    shared_notice_categories: frozenset[str] = field(default_factory=frozenset)
    title_body_patterns: tuple[tuple[str, str], ...] = ()

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> CivicPlusSourceConfig:
        """Reconstruct a config from ``dataclasses.asdict`` output.

        Handles the frozenset/tuple conversions that ``asdict`` flattens
        into lists, so round-trip equality holds. Phase 6 YAML loading
        will use this same entry point.
        """
        return cls(
            name=data["name"],
            enabled=data.get("enabled", True),
            base_url=data.get("base_url", ""),
            rate_limit_seconds=data.get("rate_limit_seconds", 1.5),
            user_agent=data.get("user_agent", ""),
            priority_bodies=tuple(data.get("priority_bodies", ())),
            body_name_overrides=dict(data.get("body_name_overrides", {})),
            shared_notice_categories=frozenset(data.get("shared_notice_categories", ())),
            title_body_patterns=tuple(tuple(pair) for pair in data.get("title_body_patterns", ())),
        )


@dataclass(frozen=True, slots=True, kw_only=True)
class BoardDocsSourceConfig(SourceConfigBase):
    """BoardDocs source. Single-body: one instance maps to one committee."""

    platform: Literal["boarddocs"] = "boarddocs"
    state: str = ""
    org: str = ""
    committee_id: str = ""
    body_slug: str = ""
    crawl_delay_seconds: int = 10
    user_agent: str = ""

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> BoardDocsSourceConfig:
        return cls(
            name=data["name"],
            enabled=data.get("enabled", True),
            state=data.get("state", ""),
            org=data.get("org", ""),
            committee_id=data.get("committee_id", ""),
            body_slug=data.get("body_slug", ""),
            crawl_delay_seconds=data.get("crawl_delay_seconds", 10),
            user_agent=data.get("user_agent", ""),
        )


@dataclass(frozen=True, slots=True, kw_only=True)
class DocClassificationRule:
    """One 'if title contains X, classify as Y' rule for custom_web sources."""

    title_contains: str
    doc_type: str

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> DocClassificationRule:
        return cls(
            title_contains=data["title_contains"],
            doc_type=data["doc_type"],
        )


@dataclass(frozen=True, slots=True, kw_only=True)
class CustomWebSourceConfig(SourceConfigBase):
    """Generic CSS-selector + classification-rules source. Single-body.

    Date patterns must contain named groups ``month``, ``day``, ``year``.
    The scraper (Phase 4) compiles them at construction time; bad regexes
    will raise then, not at scrape time.
    """

    platform: Literal["custom_web"] = "custom_web"
    listing_url: str = ""
    body_slug: str = ""
    link_selectors: tuple[str, ...] = ()
    doc_classification: tuple[DocClassificationRule, ...] = ()
    date_patterns: tuple[str, ...] = ()
    rate_limit_seconds: float = 1.5
    user_agent: str = ""

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> CustomWebSourceConfig:
        return cls(
            name=data["name"],
            enabled=data.get("enabled", True),
            listing_url=data.get("listing_url", ""),
            body_slug=data.get("body_slug", ""),
            link_selectors=tuple(data.get("link_selectors", ())),
            doc_classification=tuple(
                DocClassificationRule.from_dict(rule) for rule in data.get("doc_classification", ())
            ),
            date_patterns=tuple(data.get("date_patterns", ())),
            rate_limit_seconds=data.get("rate_limit_seconds", 1.5),
            user_agent=data.get("user_agent", ""),
        )


@dataclass(frozen=True, slots=True, kw_only=True)
class PythonModuleSourceConfig(SourceConfigBase):
    """Escape hatch: a per-site Python class implementing PlatformScraper.

    Used when CivicPlus / BoardDocs / custom_web can't express a site.
    Phase 1 limits this to single-body sources; multi-body custom Python
    is a Phase 8+ concern.
    """

    platform: Literal["python_module"] = "python_module"
    module: str = ""
    class_name: str = ""
    body_slug: str = ""
    extra: Mapping[str, object] = field(default_factory=dict)

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> PythonModuleSourceConfig:
        return cls(
            name=data["name"],
            enabled=data.get("enabled", True),
            module=data.get("module", ""),
            class_name=data.get("class_name", ""),
            body_slug=data.get("body_slug", ""),
            extra=dict(data.get("extra", {})),
        )


type SourceConfig = (
    CivicPlusSourceConfig | BoardDocsSourceConfig | CustomWebSourceConfig | PythonModuleSourceConfig
)


# ---------------------------------------------------------------------------
# Scraper protocol
# ---------------------------------------------------------------------------


@runtime_checkable
class PlatformScraper(Protocol):
    """A platform-specific scraper. One instance per source per scheduler run.

    Concrete implementations are constructed by the scheduler from a
    ``SourceConfig`` and invoked via ``scrape()``. The Protocol is
    runtime-checkable so the registry can validate platform class
    registrations at startup (Phase 2+ scraper refactors will use it).
    """

    def __init__(self, config: SourceConfig) -> None:
        """Construct the scraper from its source config.

        Implementations should validate config fields here (raising
        ``ValueError`` on bad input) so misconfiguration fails at startup
        rather than during a scheduled run.
        """

    def scrape(
        self,
        *,
        db: DB,
        run_id: str,
        recent_only: bool = False,
        dry_run: bool = False,
    ) -> list[SourceCheckResult]:
        """Execute the scrape and return one SourceCheckResult per body.

        Single-body platforms (BoardDocs, custom_web, python_module) return
        a one-element list. Multi-body platforms (CivicPlus) return one
        element per body actually scraped. The caller (scheduler /
        source_check / source_import) records the results into
        ``source_check_runs``.

        When ``dry_run`` is True, the scraper must not insert documents or
        write to any persistent storage other than source_check_runs
        evidence. When ``recent_only`` is True, the scraper limits its
        work to the most recent meetings as defined by the platform.
        """


# ---------------------------------------------------------------------------
# Registry — wired but empty in Phase 1
# ---------------------------------------------------------------------------


PLATFORM_REGISTRY: dict[str, type[PlatformScraper]] = {}


def register_platform(
    platform: PlatformName,
    scraper_cls: type[PlatformScraper],
) -> None:
    """Register a concrete scraper class for a platform discriminator.

    Called by each platform module at import time. The Phase 1 module
    ships with an empty registry; Phase 2+ populates it as scrapers are
    refactored to consume ``SourceConfig`` instead of module-level
    constants.
    """
    PLATFORM_REGISTRY[platform] = scraper_cls


def get_platform_scraper(config: SourceConfig) -> PlatformScraper:
    """Look up the scraper class for a config and instantiate it.

    Raises ``KeyError`` if no scraper is registered for the config's
    platform. Phase 1's empty registry means this raises for every input;
    that's expected. Phase 2 (BoardDocs), Phase 3 (CivicPlus), and Phase 4
    (custom_web) will populate it.
    """
    scraper_cls = PLATFORM_REGISTRY[config.platform]
    return scraper_cls(config)


__all__ = [
    "PLATFORM_REGISTRY",
    "BoardDocsSourceConfig",
    "CivicPlusSourceConfig",
    "CustomWebSourceConfig",
    "DocClassificationRule",
    "PlatformName",
    "PlatformScraper",
    "PythonModuleSourceConfig",
    "SourceConfig",
    "SourceConfigBase",
    "get_platform_scraper",
    "register_platform",
]
