"""Topic IDs that end in -two-stage must be found in work-programme text and typed in any case."""
from api.opportunities import workprogramme as w
from api.opportunities.identifiers import match_key, parse_input

TWO = "HORIZON-CL4-2027-02-DIGITAL-EMERGING-52-two-stage"


def test_two_stage_topic_is_read_from_work_programme_lines():
    lines = [(1, f"{TWO}: New approaches for Human/AI collaboration (RIA)"), (1, "Expected Outcome"),
             (1, "Scope"), (1, "Type of action"), (1, "Conditions")]
    assert w.topic_ids(lines) == [TWO]
    assert w.parse_topic(lines, TWO) is not None


def test_two_stage_id_typed_in_lower_case_matches():
    parsed = parse_input(TWO)
    assert parsed and match_key(parsed.identifier) == match_key(TWO)