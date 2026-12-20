# Commenti

An Obsidian plugin for commenting on text the way you do in Google Docs: you select a sentence, write a comment on it, and the sentence stays highlighted in yellow.

I wrote it to work with an LLM on my own texts. Instead of asking it to rewrite everything, I leave comments exactly where a sentence doesn't work, a fact is missing or something needs to change. The agent reads them all in one pass, changes only those spots and closes each comment saying what it changed.

The note stays clean, because nothing is added to the markdown. Comments live in a separate JSON file under `.commenti/` at the root of the vault, with the same path as the note plus `.json`.

## Installation

In Obsidian, open Settings → Community plugins, search for "Commenti", install it and enable it. Then, in the plugin settings, enter your name as the author.

The `commenti.py` script is only needed by the agent, and Obsidian doesn't download it with the plugin: get it from the [latest release](https://github.com/chioloenrico/obsidian-commenti/releases/latest) and copy it into `.obsidian/plugins/commenti/`. It needs Python 3 and no external libraries.

To install the plugin manually, copy `main.js`, `manifest.json` and `styles.css` from the release into the same folder, then reload the plugin list and enable "Commenti".

## Commenting in Obsidian

- Select the text, then right-click and choose "Add comment". It also works from the command palette with "Add comment on selection". There is no hotkey by default: if you want one, assign it in Settings → Hotkeys.
- Clicking highlighted text opens a popover where you can edit, resolve or delete the comment. If several comments fall on the same spot, the popover shows them all.
- The speech bubble icon in the left ribbon opens the panel with every comment in the note.

Highlighting shows in editing view, not in reading view. The panel works in both.

## Letting the agent work on the comments

The agent (Claude Code, Codex or any other that runs terminal commands) uses `commenti.py` from the root of the vault:

```sh
P=.obsidian/plugins/commenti/commenti.py
python3 $P list --note "My note" --context 2     # open comments, with the lines around them
python3 $P reply <id> "what I changed"           # records what was done
python3 $P resolve <id> [<id> ...]               # closes the comments it worked on
python3 $P orphans                               # comments whose sentence is gone
```

The agent can also leave comments, for example when you ask it to review a text without rewriting it:

```sh
python3 $P add --note "My note" --quote "exact sentence" "what doesn't work"
python3 $P add --note "My note" --file comments.json   # [{"quote": "...", "text": "..."}]
```

The quote must appear only once in the note, otherwise the script saves nothing and tells you which one it couldn't match. The agent's comments are signed `Claude` (change it with `--author`) and show up in Obsidian after a few seconds, without reopening the note.

In the agent's instruction file (`CLAUDE.md`, `AGENTS.md`) one line is enough: read the comments with `list`, work through all of them and close them with `reply` and `resolve`.

The Italian command names from earlier versions (`lista`, `rispondi`, `risolvi`, `aggiungi`, `orfani`, `--nota`, `--cita` and so on) still work.

## What happens when the text changes

A comment doesn't remember a position but three pieces of text: the quoted sentence, the 48 characters before it and the 48 after. When the note changes, the plugin finds the sentence again by looking first for the sentence together with its context, then for the sentence alone, and if it appears more than once it picks the one with the most similar context.

So rewriting the rest of the note doesn't move the comment. Rewriting the commented sentence, on the other hand, leaves it orphaned, and that's intended: if the sentence has changed, the comment has been dealt with, and `orphans` shows them all together.

## Limits

- No highlighting in reading view.
- A comment has a single reply, not a thread.
- If you rename a note, its comment file follows it. If you delete it, the file stays, and `orphans` reports it.

## License

MIT.
