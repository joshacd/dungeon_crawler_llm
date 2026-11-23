# dungeon_crawler_llm (CS 212 - Lab 7)

A small command-line dungeon crawler in Python. The world is defined in a TOML file, NPCs follow a scripted dialogue tree, and combat uses dice you can seed for repeatable runs.

With `--llm`, Claude (Haiku) takes over two jobs:

* **NPC dialogue:** talk to characters in your own words instead of picking from numbered choices.
* **New rooms:** unexplored exits lead to rooms Claude invents as you go. They're built in the background while you look around, so they're usually ready before you walk through.

If an API call fails, the game falls back to the scripted version instead of crashing. Without `--llm`, the game needs no API key and has no dependencies outside the standard library.

## Requirements

* Python 3.12 or later
* [uv](https://docs.astral.sh/uv/)
* An Anthropic API key (only for `--llm`)

## Setup

```bash
git clone https://github.com/joshacd/dungeon_crawler_llm.git
cd dungeon_crawler_llm
```

To use Claude, add your API key:

```bash
cp .env.example .env    # then paste your key after ANTHROPIC_API_KEY=
chmod 600 .env          # only you can read it
```

`.env` is ignored by git. Never commit it or share it in a zip.

## Running

| Command | What it does |
|---|---|
| `uv run dungeon_crawler_llm` | Play the scripted version |
| `uv run dungeon_crawler_llm --seed 42` | Use the same dice rolls every run |
| `uv run --extra llm --env-file .env dungeon_crawler_llm --llm` | Play with Claude dialogue and generated rooms |
| `uv run --extra llm --env-file .env dungeon_crawler_llm --llm --seed 42` | Claude, with repeatable dice |
| `uv run dungeon_crawler_llm --help` | Show the command-line options |

`--extra llm` installs the `anthropic` package, and `--env-file .env` loads your key.

## Testing

```bash
uv run --extra llm python -m unittest discover -s tests -v
```

The tests never call the API, so they're free and work without a key. If `anthropic` isn't installed, the Claude tests are skipped and the rest still run.

## In-game commands

| Command | Shortcut | What it does |
|---|---|---|
| `look` | `l` | Describe the room |
| `go <direction>` | `n`, `s`, `e`, `w`, `u`, `d` | Move |
| `take <item>` | | Pick something up |
| `inventory` | `i` | Show your HP and what you carry |
| `talk <name>` | | Speak with someone |
| `attack <name>` | | Start a fight |
| `help` | | List the commands |
| `quit` | | Leave the game |

**In a fight:** type `a` to attack or `f` to flee.

**In a conversation:**

* Scripted NPCs: enter a number to choose a reply, or `q` to leave.
* With `--llm`: type anything to talk. Press Return on an empty line, or type `bye`, to leave.
* Start a line with `/` to run `look`, `inventory`, `take`, or `help` without leaving, for example `/i` or `/take torch`.

## Cost

Each Claude call is one small Haiku request, so a typical play session costs a few cents at most. Claude generates at most 12 rooms per run, and each NPC remembers only the last 20 messages, which keeps requests from growing without limit.

## Project layout

```
src/dungeon_crawler_llm/
    __main__.py     command-line entry point
    game.py         game loop and commands
    models.py       data classes and world loading
    dialogue.py     Dialogue protocol and scripted dialogue
    rooms.py        RoomGenerator protocol, dead ends, and prefetching
    combat.py       dice and fights
    llm.py          Claude dialogue and room generation
    world.toml      the starting world
    title.txt       title screen
tests/
    test_dungeon_crawler_llm.py
    test_llm.py
```

## More

* `TUTORIAL.md`: a walkthrough of the scripted game
* `LLM_TUTORIAL.md`: how the Claude features work
