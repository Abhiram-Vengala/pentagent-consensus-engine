from pentagent.consensus import triggers

REC = {k: "Fund" for k in ["a", "b", "c", "d", "e"]}


def ov(*xs):
    return dict(zip("abcde", xs))


def test_t1_cv_over_threshold(protocol):
    hits = triggers.stat_triggers(ov(8, 8, 7, 5, 8), REC, protocol)
    assert "T1" in {h.trigger for h in hits}


def test_no_triggers_when_tight(protocol):
    assert triggers.stat_triggers(ov(7.2, 7.4, 7.3, 7.1, 7.3), REC, protocol) == []


def test_rfc_2sigma_rule_cannot_fire_with_n5_sample_sd(protocol):
    # even an extreme single outlier has |z| = 1.789 < 2
    hits = triggers.stat_triggers(ov(5, 5, 5, 5, 10), REC, protocol)
    t2 = [h for h in hits if h.trigger == "T2"]
    assert t2 and "points from median" in t2[0].detail      # robust rule catches it
    assert "|z|=" not in t2[0].detail                         # z rule did not


def test_t3_recommendation_gap(protocol):
    recs = dict(REC, a="Fund Without Reservation", e="Reject")
    hits = triggers.stat_triggers(ov(7, 7, 7, 7, 7), recs, protocol)
    t3 = [h for h in hits if h.trigger == "T3"]
    assert t3 and set(t3[0].evaluators) == {"a", "e"}


def test_adjacent_recommendations_do_not_trigger(protocol):
    recs = dict(REC, a="Fund Without Reservation")
    assert not [h for h in triggers.stat_triggers(ov(7, 7, 7, 7, 7), recs, protocol) if h.trigger == "T3"]


def test_minority_flags(protocol):
    flags = triggers.minority_flags(ov(8, 8, 8, 8, 5), protocol)
    assert [f.evaluator_id for f in flags] == ["e"]
