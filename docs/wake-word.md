# The "Hey Ivaren" wake word

Ivaren uses a small model made for this app: `src/ivaren/wake_words/hey_ivaren.onnx`. It only decides whether somebody
just said "Hey Ivaren", and it does that on your PC.

[openWakeWord](https://github.com/dscripka/openWakeWord) first turns the sound into speech features: numbers that describe
how speech sounds. Our model looks at about the last 2 seconds of them and gives a score from 0 (no) to 1 (yes), about 12
times a second. At 0.85 or more, Ivaren wakes up.

In a quiet room the model rests, which saves processor time. At the first sound it hears the last 2 seconds again, so it
misses nothing.

## How it was made

- **Voices saying the name.** They are all synthetic (made by a computer), from 24
  [Piper](https://huggingface.co/rhasspy/piper-voices) voice models, some with many speakers. They cover nine languages
  and say the name in several ways, for example as a French or a Spanish speaker might. A voice changer (pitch, melody, speed)
  turned the voices with an accent into more "people".
- **Phrases that sound alike**, such as "hey Karen", "hey Aaron" or "the environment", sentences that only mention Ivaren, and
  ordinary sentences, read by the same voices. The model must stay quiet for these.
- **Real recordings**, about 450 hours: English court hearings, public meetings and local TV, YouTube videos, people
  reading aloud, speeches in the European Parliament and office meetings, in English, French, German, Spanish and Arabic,
  and also songs and other music and background noise. It must stay quiet for these too.
- **Harder versions** of all this: echo of a room, noise, other people talking, a cheap microphone.
- **Learning from mistakes.** During training, the model kept searching all these hours for moments when it was wrong, and
  practised on those.
- **Training.** A small neural network learned to tell "Hey Ivaren" from everything else. Three copies of it were trained,
  each from another random start, and the model is their average.

Every source and its license: [THIRD_PARTY_NOTICES.md](../THIRD_PARTY_NOTICES.md#the-hey-ivaren-wake-word). The songs and
videos are listed one by one in [wake-word-recordings.txt](wake-word-recordings.txt). The license of
openWakeWord's two shared models is unclear: see [Speech features](../THIRD_PARTY_NOTICES.md#speech-features).

## How well it works

All tests use voices and recordings that were not used for training, at a threshold of 0.85.

**Does it hear the name?** 973 clips of synthetic voices saying "Hey Ivaren", the model alone:

| Test | Heard |
|---|---|
| In a quiet room | 88% |
| ... with a request right after it, without a pause | 86% |
| ... with background noise (10 dB below the voice) | 83% |
| ... with loud noise (3 dB below the voice) | 76% |
| ... with other people talking, more softly (10 dB below the voice) | 53% |
| ... from far away, with a strong echo (simulated) | 84% |

Other people talking at the same time is its weak spot.

The table counts the model alone. In the app, speech recognition also checks a weak score (`candidate_threshold` below).
Run through that whole loop with 780 of these clips (three of the four groups of test voices) in a quiet room, 703 were
heard (90%): 620 at once and 83 after the check. With a request right after the name, measured only for 300 clips of
voices with a foreign accent, 253 were heard (84%): 221 at once and 32 after the check.

**Does it wake up by mistake?**

| Test | Mistakes |
|---|---|
| People reading aloud in English, French and Arabic (8 hours) | 3 in 8 hours |
| Public meetings and hearings in English: town councils, school boards, the US Congress (4 hours) | 1 in 4 hours |
| Speeches in the European Parliament (3 hours) | none in 3 hours |
| Office meetings (5 hours) | 3 in 5 hours |
| YouTube videos in English, French and Arabic (4 hours) | 1 in 4 hours |
| Songs and other music (2 hours) | none in 2 hours |
| Dinner talk, conversations and music, openWakeWord's test (4 hours) | 1 in 4 hours |
| Phrases chosen because they sound alike ("hey Varun", "I've earned") | 6% of them |

This table counts the model alone too. On speech, a weak score starts the second check about twice an hour. It shows
nothing and makes no sound unless speech recognition finds the name. In a run of this check on 9 hours of office meetings
and people reading aloud, it found the name in 1 of 23 checks, in Arabic speech where nobody had said it.

The license of openWakeWord's test is non-commercial, so it only served to count mistakes.

**What this doesn't tell you.** The voices in the test are synthetic too. They say the name in the same ways as in training,
and the phrases that sound alike are the same too (the noises are not). No real person has said the name to it yet:
real voices, and strong accents above all, may do worse than this table. Everyday conversation at home is only covered by
openWakeWord's test.

## Change the sensitivity

Put the line you want to change in your own settings, `%APPDATA%\Ivaren\config.toml`, and restart Ivaren:

```toml
[wake]
threshold = 0.7    # the default is 0.85
```

| Setting | Default | What it does |
|---|---|---|
| `threshold` | 0.85 | the score that wakes Ivaren. Lower: it hears you more easily, with more false alarms |
| `speaking_threshold` | 0.9 | the same while Ivaren is talking, because the microphone also hears its voice |
| `candidate_threshold` | 0.25 | from this score up to `threshold`, speech recognition checks the last 1.7 seconds. If they start with its name, Ivaren wakes up as usual. If not, it stays quiet |
| `refractory_seconds` | 1.5 | the pause after each hit, so that one "Hey Ivaren" counts once |

## Use another wake word

In short: make thousands of synthetic clips of your phrase and of phrases that sound alike, mix them with noise and other
speech, turn them into speech features and train a small network on them. openWakeWord's
[training guide](https://github.com/dscripka/openWakeWord#training-new-models) has notebooks that do this.

Ivaren can load the `.onnx` file you get. Write its full path with `/` and **without** `.onnx`:

```toml
[wake]
model = "C:/Users/you/Documents/hey_computer"    # the file is hey_computer.onnx
```

With another model, `threshold` starts at 0.5 and `speaking_threshold` at 0.75, because the defaults above only fit "Hey Ivaren".

Keep the file outside Ivaren's own folder, because an update clears the program files. The check with speech recognition
(`candidate_threshold`) only knows the name "Ivaren", and Ivaren's texts keep saying "Hey Ivaren".
