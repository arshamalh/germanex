# Germanex

A personal Chrome extension for reading German pages.

- Nouns in the **accusative** get a yellow line, nouns in the **dative** a violet one.
- Resting the pointer on any word opens a card with its article, level, case, meaning and a speaker button.
- **Meaning in this sentence** asks Claude Code on this Mac about the word in its context.

![Germanex on a German website, with the card for "der Arbeitsmarkt" open](docs/real-page.png)

![Germanex on a test page, with the card for "die Tasche" open](docs/test-page.png)

## Install

1. In Terminal, from this folder: `./install.sh`. It downloads the grammar model once (about 240 MB on disk).
2. Open `chrome://extensions`, turn on **Developer mode**, click **Load unpacked** and choose the `extension` folder.
3. Reload any German page that was already open.

Run `./install.sh` again after moving this folder or after installing Claude Code.

## Use

It turns itself on when the page's language tag says German, or when the text itself is mostly German.
The toolbar button switches it on or off for a site, and shows whether the helper and Claude are connected.

For a better voice, download a Premium or Enhanced German voice under
System Settings › Accessibility › Spoken Content › System voice › Manage Voices. Germanex picks it up by itself.

## How it works

| Part | Job |
| --- | --- |
| `extension/` | Reads the page, draws the lines (CSS highlights, the page itself is not changed), shows the card, speaks |
| `host/grammar.py` | Finds each noun's case with spaCy plus a few fixed grammar rules |
| `host/dictionary.py` | Looks words up in `dictionary.db`, offline |
| `host/claude_bridge.py` | Runs `claude -p` with no tools; answers are kept in `cache.db` |

Chrome starts `host/` when a German page needs it and stops it after 10 minutes without use. It uses about 425 MB of memory while running.

Page text stays on this Mac. The one exception is Claude: when it is asked, the word and its sentence go to Anthropic.
That happens when you press the button, and by itself when you rest on a word the dictionary does not know.

## Change things

- Line colours: `extension/highlights.css` (and the same two values in `card.js` and `popup.html`)
- Hover delay: `HOVER_MS` in `extension/content.js`
- Claude model and prompt: `host/claude_bridge.py`

After an edit in `extension/`, press the reload arrow on `chrome://extensions`. For `host/`, do the same; it restarts the helper.

Problems are logged in `host/host.log`.

## Accuracy

On the test part of the UD German-GSD corpus, 92% of yellow lines and 96% of violet lines match the annotation.
`tests/accuracy.py` repeats the measurement.

## Sources

Meanings: Wiktionary, via Vuizur/Wiktionary-Dictionaries (CC BY-SA 3.0). Genders: German Wiktionary, via gambolputty/german-nouns (CC BY-SA 4.0).
Levels: Goethe A1, A2 and B1 word lists, via ilkermeliksitki/goethe-institute-wordlist. `tools/build_dictionary.py` rebuilds the database.
