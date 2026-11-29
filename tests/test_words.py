from backend.words import join_words, keep_if_spoken, pick_opener


WORDS = [
    {"text": "Look", "start": 0.1, "end": 0.3},
    {"text": "the", "start": 0.3, "end": 0.6},
    {"text": "price", "start": 0.7, "end": 1.0},
    {"text": "is", "start": 1.0, "end": 1.2},
    {"text": "400.", "start": 1.2, "end": 1.5},
    {"text": "After", "start": 1.6, "end": 2.0},
    {"text": "that", "start": 2.0, "end": 2.2},
    {"text": "it", "start": 2.2, "end": 2.3},
    {"text": "gets", "start": 2.3, "end": 2.5},
    {"text": "dull.", "start": 2.5, "end": 2.8},
]


def test_opener_likes_number():
    assert pick_opener(WORDS) == "Look the price is 400."


def test_opener_question_if_no_digit():
    words = [
        {"text": "Hi."},
        {"text": "Why"},
        {"text": "this?"},
    ]
    assert pick_opener(words).endswith("?")


def test_empty():
    assert pick_opener([]) == ""
    assert join_words([{"text": "  "}, {"text": "a"}]) == "a"


def test_keeps_only_real_line():
    transcript = "Look the price is 400. After that it gets dull."
    assert keep_if_spoken("price is 400", transcript) == "price is 400"
    assert keep_if_spoken("«price is 400»", transcript) == "price is 400"
    assert keep_if_spoken("i made this up", transcript) == ""
    assert keep_if_spoken("", transcript) == ""
