import pytest

from ivaren.wake_text import is_noise_transcript, strip_wake_prefix


@pytest.mark.parametrize("text,rest", [
    ("Hey, Ivaren. What time is it?", "What time is it?"),
    ("ivaren open notepad", "open notepad"),
    ("Ivaren, play music", "play music"),
    ("Ivaren, play music", "play music"),
    ("OK Ivaren turn it up", "turn it up"),
    ("hi jervis what's up", "what's up"),
    ("Javis, lock the screen.", "lock the screen."),
    ("Ivaren.", ""),
])
def test_strip_wake_prefix_matches(text, rest):
    assert strip_wake_prefix(text) == (True, rest)


@pytest.mark.parametrize("text", ["what time is it", "I told Ivaren yesterday", "service is down", ""])
def test_strip_wake_prefix_no_match(text):
    assert strip_wake_prefix(text) == (False, text)


@pytest.mark.parametrize("text", ["", "  ", ".", "you", "You", "Thank you.", "thanks for watching!", "Bye.", "a"])
def test_noise_transcripts(text):
    assert is_noise_transcript(text)


@pytest.mark.parametrize("text", ["what time is it", "thank you ivaren that was great", "yes"])
def test_real_transcripts(text):
    assert not is_noise_transcript(text)


def test_more_accented_wake_variants_and_leading_filler():
    from ivaren.wake_text import strip_wake_prefix
    for t in ("Hey Jervis, open Chrome", "Hey Travis, open Chrome", "Hey Charvis, open Chrome", "Hey, Ivaren. open Chrome",
              "Uh, hey Ivaren, open Chrome", "So Ivaren open Chrome", "Hay Ivarenh open Chrome", "Ey Ivaren, open Chrome"):
        ok, rest = strip_wake_prefix(t)
        assert ok and rest.lower().startswith("open chrome"), t
    assert strip_wake_prefix("Can you hear me?") == (False, "Can you hear me?")
    assert strip_wake_prefix("I told my friend about Ivaren yesterday")[0] is False
