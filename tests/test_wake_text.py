import pytest

from ivaren.wake_text import is_noise_transcript, strip_wake_prefix


@pytest.mark.parametrize("text,rest", [
    ("Hey, Ivaren. What time is it?", "What time is it?"),
    ("ivaren open notepad", "open notepad"),
    ("Ivaren, play music", "play music"),
    ("OK Ivaren turn it up", "turn it up"),
    ("Hi Ivarens what's up", "what's up"),
    ("Ivarin, lock the screen.", "lock the screen."),
    ("Ivaren.", ""),
])
def test_strip_wake_prefix_matches(text, rest):
    assert strip_wake_prefix(text) == (True, rest)


@pytest.mark.parametrize("text", [
    "what time is it", "I told Ivaren yesterday", "service is down", "",
    # first words that sound like the name
    "Even if it rains, book a table", "Every one of these files", "Everyone is here", "Ever since yesterday",
    "Very good, close it", "Evening news please", "Vary the colours", "Varnish the table", "Vanish", "Van rental in Rabat",
    "A variant of this photo", "The variant is new", "A foreign friend", "Foreign news", "Iron the shirt",
    "Iran is in the news", "Environment variables", "Warren Buffett", "Aaron, wait", "Ivan sent me a message",
    "Ivana is here", "Evan, come here", "Verona in summer", "Varanasi", "Varun sent me a file", "Avarice is a sin",
    "I've earned a break", "They haven't", "Heaven is a place on Earth",
    # someone else is called
    "Hey Ivan, open the file", "Hey Evan", "Hey Aaron, wait", "Hey Karen, sit down", "Hey Warren", "Hey Varun",
    "Hey Lauren", "Hey Sharon", "Hey Avon", "Hey Byron", "Hey Evelyn", "Hey everyone, listen", "Hey a van",
    "Okay, very good", "Hi Veronica", "He very often calls", "He varies",
])
def test_strip_wake_prefix_no_match(text):
    assert strip_wake_prefix(text) == (False, text)


@pytest.mark.parametrize("text", ["", "  ", ".", "you", "You", "Thank you.", "thanks for watching!", "Bye.", "a"])
def test_noise_transcripts(text):
    assert is_noise_transcript(text)


@pytest.mark.parametrize("text", ["what time is it", "thank you ivaren that was great", "yes"])
def test_real_transcripts(text):
    assert not is_noise_transcript(text)


@pytest.mark.parametrize("name", [
    "Hey, Evarin!", "Hey, Avarin.", "Hey Yavarren", "Hey, Yvarin.", "Hey, Iverin.", "Hey, Avaron,", "Hey Ivarand",
    "Heya Varan", "Heya Vahren", "Hey, Varren!", "Hey, Varens.", "Hey, Veron!", "Hey, a Vahrend.", "Hey of Varen,",
    "Hi Ivarens", "He Ivaren", "Okay, Avarin,", "Avarin,", "Varen,", "Uh, hey Ivaren,", "So Ivaren", "Hey, hey Ivaren,",
])
def test_the_name_as_the_recogniser_writes_it(name):
    assert strip_wake_prefix(f"{name} open Chrome") == (True, "open Chrome")


@pytest.mark.parametrize("text", ["Hey Ivan, open Chrome", "Ivan. Open Chrome", "Hi, Yvan! open Chrome", "Hey, hey Ivan, open Chrome"])
def test_ivan_counts_only_when_it_already_sounded_like_the_name(text):
    """With an accent, "Hey Ivaren" often comes out as "Hey Ivan"."""
    ok, rest = strip_wake_prefix(text, sounded_like_it=True)
    assert ok and rest.lower() == "open chrome"
    assert strip_wake_prefix(text) == (False, text)


@pytest.mark.parametrize("text", [
    "Hey.", "Ivana is here", "Hey Evan, wait", "Hey Aaron, wait", "I met Ivan", "what a nice day",
    "Ivan quit.", "Ivan sent me a message", "Ivan's birthday is on Friday", "Ivan\u2019s birthday is on Friday"])
def test_other_words_never_count(text):
    assert strip_wake_prefix(text, sounded_like_it=True) == (False, text)
