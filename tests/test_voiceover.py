from football_analytics.voiceover import _group_word_boundaries


def _events(words: list[str]) -> list[tuple[float, float, str]]:
    return [(i * 0.5, i * 0.5 + 0.4, w) for i, w in enumerate(words)]


def test_cues_never_straddle_a_sentence_break() -> None:
    text = "Kroos dropped outside the press. Over a third of his passes started here."
    words = text.replace(".", "").split()
    cues = _group_word_boundaries(_events(words), 3, text)
    texts = [c.text for c in cues]
    assert "the press" in texts
    assert not any("press Over" in t for t in texts)
    assert all(len(t.split()) <= 3 for t in texts)


def test_em_dash_and_question_mark_break_cues() -> None:
    text = "Madrid games—nearly double. Can any midfielder make this pass? Drop one name below."
    words = ["Madrid", "games", "nearly", "double", "Can", "any", "midfielder", "make", "this", "pass", "Drop", "one", "name", "below"]
    texts = [c.text for c in _group_word_boundaries(_events(words), 3, text)]
    assert texts[0] == "Madrid games"
    assert texts[-2:] == ["Drop one", "name below"]
    assert not any("pass Drop" in t for t in texts)


def test_display_map_restores_accents_in_captions() -> None:
    text = "Nearly double Luka Modric."
    cues = _group_word_boundaries(_events(["Nearly", "double", "Luka", "Modric"]), 3, text, {"Modric": "Modrić"})
    assert cues[-1].text == "Luka Modrić"


def test_timing_spans_first_to_last_word() -> None:
    cues = _group_word_boundaries(_events(["one", "two", "three"]), 3, "one two three")
    assert (cues[0].start_s, cues[0].end_s) == (0.0, 1.4)
