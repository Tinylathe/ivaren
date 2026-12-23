import pytest

from ivaren.confirm_text import parse_yes_no


@pytest.mark.parametrize("text", ["Yes", "yes, go ahead", "Yeah.", "yep", "sure", "do it", "Confirm",
                                  "affirmative", "please do", "Go ahead.", "Yes, please.", "Yes, delete it.",
                                  "Okay, do it.", "Um, yes, Ivaren.", "Yes, Avarin.", "Hey, Evarin, yes.", "Yes, please delete it.", "Yes, yes!", "I’m sure.", "Sure, send it, thanks."])
def test_yes(text):
    assert parse_yes_no(text) is True


@pytest.mark.parametrize("text", ["no", "no don't", "Nope.", "cancel", "stop", "abort", "negative",
                                  "don't do that", "No, thank you.", "No, Avarin."])
def test_no(text):
    assert parse_yes_no(text) is False


@pytest.mark.parametrize("text", ["maybe later", "", "no, do it", "yes no", "what?", "I don't know", "okay", "Avarin."])
def test_unclear(text):
    assert parse_yes_no(text) is None


@pytest.mark.parametrize("text", [
    "I didn't say yes", "I did not say yes.", "Are you sure?", "Are you sure", "I said not to do it", "Yes?",
    "I never said go ahead", "Who said yes to that", "Absolutely not", "Sure, if you ask mom first",
    "Yes, but not that one", "Wait, before you do it", "You can do it tomorrow", "Yes, delete the other one",
    "He said yes", "Delete it", "Yes, stop it", "I can't confirm", "Do it and you're fired", "Make sure it is saved"])
def test_a_yes_word_inside_another_sentence_is_not_a_yes(text):
    assert parse_yes_no(text) is not True
