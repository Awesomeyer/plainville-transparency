"""Tests for ``pipeline.config`` (Civic Radar Phase 1).

Behavior-neutral type-level tests:

  Test 1: live Plainville module constants are losslessly expressible as
          SourceConfig values.
  Test 2: ``dataclasses.asdict`` round-trip via per-class ``from_dict``
          recovers an equal config.
  Test 3: ``PlatformScraper`` runtime-checkable Protocol conformance —
          positive stub passes, missing-method stub fails.
  Test 4: ``PLATFORM_REGISTRY`` is wired but empty out of the box; Phase 1
          must not register any concrete scrapers as a side effect of
          importing ``pipeline.config``.

No network. No DB writes. No Gemini calls.
"""

from __future__ import annotations

import unittest
from dataclasses import asdict

from pipeline import (
    boarddocs_scraper,
    civicplus_scraper,
    kingphilip_scraper,
    scheduler,
)
from pipeline.config import (
    PLATFORM_REGISTRY,
    BoardDocsSourceConfig,
    CivicPlusSourceConfig,
    CustomWebSourceConfig,
    DocClassificationRule,
    PlatformScraper,
    PythonModuleSourceConfig,
    get_platform_scraper,
    register_platform,
)

# Capture the registry state at import time, before any test class has had a
# chance to register a stub. This proves Phase 1 ships with an empty registry.
_REGISTRY_AT_IMPORT = dict(PLATFORM_REGISTRY)


# ---------------------------------------------------------------------------
# Plainville fixtures — three SourceConfig literals covering the four
# current priority bodies. Values copied verbatim from
# civic-radar/Civic Radar/PHASE-1-SPEC.md §5.
# ---------------------------------------------------------------------------


PLAINVILLE_CIVICPLUS = CivicPlusSourceConfig(
    name="plainville-civicplus",
    base_url="https://www.plainville.ma.us/AgendaCenter",
    rate_limit_seconds=1.5,
    user_agent="PlainvilleTransparencyBot/1.0 (public-interest civic data project)",
    priority_bodies=("Select Board", "Planning Board"),
    body_name_overrides={
        "Community Preservation": "Community Preservation Committee",
        "Charter Review": "Charter Review Committee",
        "Open Space": "Open Space & Recreation Committee",
        "Taxation Aid": "Taxation Aid Committee",
    },
    shared_notice_categories=frozenset({"Bi-County Collaborative", "Select Board"}),
    title_body_patterns=(
        ("Bi-County Collaborative", "Bi-County Collaborative"),
        ("Bi-County", "Bi-County Collaborative"),
        ("Bi Country", "Bi-County Collaborative"),
        ("Bi- County", "Bi-County Collaborative"),
        ("Select Board", "Select Board"),
        ("Board of Assessors", "Board of Assessors"),
        ("Board of Health", "Board of Health"),
        ("Board of Library Trustees", "Board of Library Trustees"),
        ("Board of Registrars", "Board of Registrars"),
        ("Charter Review Committee", "Charter Review Committee"),
        ("Community Preservation", "Community Preservation Committee"),
        ("Conservation Commission", "Conservation Commission"),
        ("Council on Aging", "Council on Aging"),
        ("Finance Committee", "Finance Committee"),
        ("Plainville Historical", "Historical Commission"),
        ("Historical Commission", "Historical Commission"),
        ("Plainville Housing", "Housing Authority"),
        ("Keep Plainville Beautiful", "Keep Plainville Beautiful"),
        ("Local MA Cultural", "Local Massachusetts Cultural Council"),
        ("Master Plan Committee", "Master Plan Committee"),
        ("Metacomet", "Metacomet Emergency Communications Center Board"),
        ("MECC Board", "Metacomet Emergency Communications Center Board"),
        ("Open Space", "Open Space & Recreation Committee"),
        ("Park Commissioners", "Park Commissioners"),
        ("Permanent Building", "Permanent Building & Maintenance Committee"),
        ("Planning Board", "Planning Board"),
        ("Plainville School Committee", "School Committee"),
        ("Redevelopment Authority", "Redevelopment Authority"),
        ("Taxation Aid", "Taxation Aid Committee"),
        ("Town Clerk", "Town Clerk & Board of Registrars"),
        ("Zoning Board of Appeals", "Zoning Board of Appeals"),
        ("Annual Town", "Elections & Town Meetings"),
        ("Emergency Management", "Emergency Management Committee"),
        ("B. H. Wood School Council", "B.H. Wood School Council"),
        ("B.H. Wood School Council", "B.H. Wood School Council"),
        ("Anna Ware Jackson", "Anna Ware Jackson School Council"),
        ("Committee to Appoint", "Committee to Appoint a Tri-County School Committee Member"),
        ("School Regionalization", "School Regionalization Committee"),
        (
            "Bristol County Public Health Emergency Preparedness Executive",
            "Bristol County Public Health Emergency Preparedness Executive Committee",
        ),
        (
            "Bristol County Public Health Emergency Preparedness Coalition",
            "Bristol County Public Health Preparedness Coalition",
        ),
        (
            "Bristol Norfolk Public Health Partners",
            "Bristol County Public Health Preparedness Coalition",
        ),
        (
            "Eastern Regional Commission",
            "Eastern Regional Commission on the Status of Women & Girls",
        ),
        ("GATRA", "Greater Attleboro Taunton Regional Transit Authority"),
        ("Greater Attleboro", "Greater Attleboro Taunton HOME Consortium"),
        ("KP Regional", "KP Regional Town Administrators/Managers"),
        ("Massachusetts Gaming", "Massachusetts Gaming Commission"),
        ("Metro South", "Metro South / West Workforce Development Board"),
        ("Norfolk County Advisory Board", "Norfolk County Advisory Board"),
        ("Norfolk County Commissioners", "Norfolk County Commissioners"),
        ("Norfolk County Mosquito", "Norfolk County Mosquito Control District Commission"),
        ("Norfolk County Retirement", "Norfolk County Retirement Board"),
        ("North Attleborough", "North Attleborough Plainville Health Group"),
        ("SRPEDD", "SRPEDD Southeastern Regional Planning Economic Development District"),
    ),
)

PLAINVILLE_SCHOOL_BOARDDOCS = BoardDocsSourceConfig(
    name="plainville-school-committee-boarddocs",
    state="ma",
    org="plainville",
    committee_id="A4EP6J588C05",
    body_slug="Plainville School Committee",
    crawl_delay_seconds=10,
    user_agent=(
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/124.0 Safari/537.36"
    ),
)

KINGPHILIP_SCHOOL_CUSTOM = CustomWebSourceConfig(
    name="kingphilip-school-committee",
    listing_url="https://www.kingphilip.org/about/school-committee/",
    body_slug="King Philip School Committee",
    link_selectors=("a[href$='.pdf']",),
    doc_classification=(
        DocClassificationRule(title_contains="minutes", doc_type="Meeting Packet"),
        DocClassificationRule(title_contains="agenda", doc_type="Meeting Packet"),
    ),
    date_patterns=(
        (
            r"(?P<month>January|February|March|April|May|June|July|August|"
            r"September|October|November|December)\s+(?P<day>\d{1,2}),?\s+"
            r"(?P<year>\d{4})"
        ),
        (
            r"(?P<month>January|February|March|April|May|June|July|August|"
            r"September|October|November|December)-(?P<day>\d{1,2})-"
            r"(?P<year>\d{4})"
        ),
    ),
    rate_limit_seconds=1.5,
    user_agent="PlainvilleTransparencyBot/1.0 (public-interest civic data project)",
)


# ---------------------------------------------------------------------------
# Test 1 — Lossless expressibility against live module constants
# ---------------------------------------------------------------------------


class TestLosslessExpressibility(unittest.TestCase):
    """SourceConfig literals must match the current Plainville constants
    field-for-field. A future drift between the literal and the live
    constant fails the test, which is the contract."""

    def test_civicplus_base_url(self) -> None:
        self.assertEqual(PLAINVILLE_CIVICPLUS.base_url, civicplus_scraper.BASE_URL)

    def test_civicplus_rate_limit(self) -> None:
        self.assertEqual(
            PLAINVILLE_CIVICPLUS.rate_limit_seconds,
            civicplus_scraper.DEFAULT_RATE_LIMIT_S,
        )

    def test_civicplus_priority_bodies(self) -> None:
        self.assertEqual(
            PLAINVILLE_CIVICPLUS.priority_bodies,
            scheduler._CIVICPLUS_SCHEDULED_BODIES,
        )

    def test_civicplus_body_name_overrides(self) -> None:
        self.assertEqual(
            dict(PLAINVILLE_CIVICPLUS.body_name_overrides),
            dict(civicplus_scraper.BODY_NAME_OVERRIDES),
        )

    def test_civicplus_shared_notice_categories(self) -> None:
        self.assertEqual(
            PLAINVILLE_CIVICPLUS.shared_notice_categories,
            civicplus_scraper._SHARED_NOTICE_CATEGORIES,
        )

    def test_civicplus_title_body_patterns(self) -> None:
        self.assertEqual(
            PLAINVILLE_CIVICPLUS.title_body_patterns,
            tuple(civicplus_scraper._TITLE_BODY_PATTERNS),
        )

    def test_boarddocs_api_base_url_decomposition(self) -> None:
        """state + org compose into the live API_BASE_URL."""
        composed = (
            f"https://www.boarddocs.com/{PLAINVILLE_SCHOOL_BOARDDOCS.state}/"
            f"{PLAINVILLE_SCHOOL_BOARDDOCS.org}/Board.nsf"
        )
        self.assertEqual(composed, boarddocs_scraper.API_BASE_URL)

    def test_boarddocs_committee_id(self) -> None:
        self.assertEqual(
            PLAINVILLE_SCHOOL_BOARDDOCS.committee_id,
            boarddocs_scraper.COMMITTEE_ID,
        )

    def test_boarddocs_body_slug(self) -> None:
        self.assertEqual(
            PLAINVILLE_SCHOOL_BOARDDOCS.body_slug,
            boarddocs_scraper.BODY_SLUG,
        )

    def test_boarddocs_crawl_delay(self) -> None:
        self.assertEqual(
            PLAINVILLE_SCHOOL_BOARDDOCS.crawl_delay_seconds,
            boarddocs_scraper.CRAWL_DELAY,
        )

    def test_boarddocs_user_agent(self) -> None:
        self.assertEqual(
            PLAINVILLE_SCHOOL_BOARDDOCS.user_agent,
            boarddocs_scraper._HEADERS["User-Agent"],
        )

    def test_kingphilip_listing_url(self) -> None:
        self.assertEqual(
            KINGPHILIP_SCHOOL_CUSTOM.listing_url,
            kingphilip_scraper.LISTING_URL,
        )

    def test_kingphilip_body_slug(self) -> None:
        self.assertEqual(
            KINGPHILIP_SCHOOL_CUSTOM.body_slug,
            kingphilip_scraper.BODY_SLUG,
        )

    def test_kingphilip_combines_into_meeting_packet(self) -> None:
        """King Philip posts combined packets, so every classification
        rule maps to ``Meeting Packet``. Phase 4's custom_web implementation
        must preserve this."""
        for rule in KINGPHILIP_SCHOOL_CUSTOM.doc_classification:
            self.assertEqual(rule.doc_type, "Meeting Packet")


# ---------------------------------------------------------------------------
# Test 2 — asdict round-trip via per-class from_dict
# ---------------------------------------------------------------------------


class TestRoundTrip(unittest.TestCase):
    """``asdict`` + ``from_dict`` recovers an equal config. Proves the
    dataclasses are flat data — ready for YAML serialization in Phase 6."""

    def _assert_round_trip(self, original: object) -> None:
        serialized = asdict(original)
        recovered = type(original).from_dict(serialized)
        self.assertEqual(original, recovered)

    def test_civicplus_round_trip(self) -> None:
        self._assert_round_trip(PLAINVILLE_CIVICPLUS)

    def test_boarddocs_round_trip(self) -> None:
        self._assert_round_trip(PLAINVILLE_SCHOOL_BOARDDOCS)

    def test_kingphilip_round_trip(self) -> None:
        self._assert_round_trip(KINGPHILIP_SCHOOL_CUSTOM)

    def test_python_module_round_trip(self) -> None:
        cfg = PythonModuleSourceConfig(
            name="example-python-module",
            module="example.weirdtown",
            class_name="WeirdtownScraper",
            body_slug="Weirdtown Permit Board",
            extra={"token_env": "WEIRDTOWN_TOKEN"},
        )
        self._assert_round_trip(cfg)


# ---------------------------------------------------------------------------
# Test 3 — Runtime-checkable Protocol conformance
# ---------------------------------------------------------------------------


class _ConformingStub:
    """Implements PlatformScraper. Used for the positive isinstance check."""

    def __init__(self, config: object) -> None:
        self._config = config

    def scrape(
        self,
        *,
        db: object,
        run_id: str,
        recent_only: bool = False,
        dry_run: bool = False,
    ) -> list[object]:
        return []


class _MissingScrapeStub:
    """Lacks ``scrape`` so it must NOT satisfy PlatformScraper."""

    def __init__(self, config: object) -> None:
        self._config = config


class TestProtocolConformance(unittest.TestCase):
    """``@runtime_checkable`` makes ``isinstance(obj, PlatformScraper)`` work
    by checking for the presence of named methods. Test catches Protocol
    drift if Phase 2+ adds a method without updating the stub."""

    def test_conforming_stub_is_recognized(self) -> None:
        instance = _ConformingStub(PLAINVILLE_CIVICPLUS)
        self.assertIsInstance(instance, PlatformScraper)

    def test_stub_without_scrape_method_is_rejected(self) -> None:
        instance = _MissingScrapeStub(PLAINVILLE_CIVICPLUS)
        self.assertNotIsInstance(instance, PlatformScraper)


# ---------------------------------------------------------------------------
# Test 4 — Registry is wired but empty in Phase 1
# ---------------------------------------------------------------------------


class TestRegistry(unittest.TestCase):
    """``PLATFORM_REGISTRY`` must start empty after a clean import. Phase 1
    must not register any concrete scrapers as a side effect of importing
    ``pipeline.config``. Tests that mutate the registry restore it in
    ``tearDown``."""

    def setUp(self) -> None:
        # Snapshot whatever state exists so we can restore it after the test.
        self._snapshot = dict(PLATFORM_REGISTRY)
        PLATFORM_REGISTRY.clear()

    def tearDown(self) -> None:
        PLATFORM_REGISTRY.clear()
        PLATFORM_REGISTRY.update(self._snapshot)

    def test_registry_starts_empty_at_import(self) -> None:
        """Captured at import time (top of this module), before any test ran."""
        self.assertEqual(_REGISTRY_AT_IMPORT, {})

    def test_get_platform_scraper_raises_when_empty(self) -> None:
        with self.assertRaises(KeyError):
            get_platform_scraper(PLAINVILLE_CIVICPLUS)

    def test_register_then_get_returns_instance(self) -> None:
        register_platform("civicplus", _ConformingStub)
        instance = get_platform_scraper(PLAINVILLE_CIVICPLUS)
        self.assertIsInstance(instance, _ConformingStub)
        self.assertIs(instance._config, PLAINVILLE_CIVICPLUS)


if __name__ == "__main__":
    unittest.main()
