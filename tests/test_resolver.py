"""Input parsing for the resolver. No network."""
import pytest

from api.opportunities.identifiers import match_key, parse_input

TOPIC = "HORIZON-CL3-2026-02-CS-ECCC-01"
CALL = "HORIZON-CL3-2026-02-CS-ECCC"
BASE = "https://ec.europa.eu/info/funding-tenders/opportunities/portal/screen/opportunities"


@pytest.mark.parametrize("text", [
    TOPIC,
    TOPIC.lower(),
    f"  {TOPIC}\n",
    f'"{TOPIC}".',
    "HORIZON–CL3–2026–02–CS–ECCC–01",  # en dashes
    "HORIZON-CL3-2026-02-CS-\nECCC-01",                             # wrapped in a PDF
])
def test_topic_id_spellings(text):
    parsed = parse_input(text)
    assert parsed.identifier == TOPIC
    assert parsed.kind_hint is None


@pytest.mark.parametrize("identifier", [CALL, "HORIZON-CL3-2026-01", "HORIZON-MSCA-2026-PF-01", "ERC-2026-STG"])
def test_shape_alone_never_decides_the_kind(identifier):
    parsed = parse_input(identifier)
    assert parsed.identifier == identifier and parsed.kind_hint is None


@pytest.mark.parametrize("url", [
    f"{BASE}/topic-details/{TOPIC}",
    f"{BASE}/topic-details/{TOPIC.lower()}",
    f"{BASE}/topic-details/{TOPIC}?order=DESC&pageNumber=1&callIdentifier={CALL}&isExactMatch=true",
    f"{BASE}/topic-details/{TOPIC}/".replace("https://", ""),
])
def test_topic_page_links(url):
    parsed = parse_input(url)
    assert (parsed.identifier, parsed.kind_hint) == (TOPIC, "topic")


def test_call_search_link_with_long_query():
    url = (f"{BASE}/calls-for-proposals?callIdentifier={CALL}&isExactMatch=true"
           "&status=31094501,31094502,31094503&order=DESC&pageNumber=1&pageSize=50&sortBy=startDate")
    parsed = parse_input(url)
    assert (parsed.identifier, parsed.kind_hint) == (CALL, "call")


def test_missing_last_hyphen_gives_a_variant():
    parsed = parse_input("HORIZON-CL3-2026-02-CS-ECCC01")
    assert parsed.variants == ("HORIZON-CL3-2026-02-CS-ECCC01", TOPIC)
    assert match_key(parsed.identifier) == match_key(TOPIC)


@pytest.mark.parametrize("text", [
    "", "   ", "hello", "security of software", "HORIZON", "HORIZON-CL3",
    "https://example.com/topic-details/HORIZON-CL3-2026-02-CS-ECCC-01",
    "https://ec.europa.eu.evil.example/topic-details/HORIZON-CL3-2026-02-CS-ECCC-01",
    f"{BASE}/calls-for-proposals?order=DESC",
    "x" * 5000, None,
])
def test_unknown_input(text):
    assert parse_input(text) is None
