# dungeon_crawler_llm (CS 212)

A small command-line dungeon crawler in Python. Choose a class, explore a dungeon defined in a TOML file, talk to NPCs, and fight your way through random encounters with weapons, spells and status effects. Combat uses dice you can seed for repeatable runs.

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
| `uv run dungeon_crawler_llm --class rogue` | Skip the class menu (`warrior`, `rogue` or `mage`) |
| `uv run dungeon_crawler_llm --seed 42` | Use the same dice rolls every run |
| `uv run --extra llm --env-file .env dungeon_crawler_llm --llm` | Play with Claude dialogue and generated rooms |
| `uv run --extra llm --env-file .env dungeon_crawler_llm --llm --class mage --seed 42` | Claude, a fixed class and repeatable dice |
| `uv run dungeon_crawler_llm --help` | Show the command-line options |

`--extra llm` installs the `anthropic` package, and `--env-file .env` loads your key.

## Classes

You choose a class at the start, or pass `--class` to skip the menu.

| Class | HP | Attack | Armor | MP | Weapon | Notes |
|---|---|---|---|---|---|---|
| Warrior | 40 | 5 | 2 | 0 | iron sword (+3) | Hard to kill, no magic |
| Rogue | 30 | 4 | 1 | 0 | venom dagger (+2) | 40% chance to poison on each hit |
| Mage | 24 | 2 | 0 | 14 | oak staff (+1) | Firebolt, Frost Lance and Mend; spells ignore armor |

Classes, weapons, spells, status effects and monsters are all defined in `world.toml`, so they can be changed without touching the Python code.

## Combat

* **Attacks:** damage is your attack plus your weapon's bonus, plus or minus 2, minus the defender's armor. A hit always does at least 1 damage.
* **Spells:** cost MP and ignore armor. MP comes back after you win a fight.

  | Spell | Cost | Effect |
  |---|---|---|
  | Firebolt | 4 MP | 6 damage, 50% chance to burn |
  | Frost Lance | 3 MP | 4 damage, 40% chance to stun |
  | Mend | 4 MP | Heal 10 HP and cure all status effects |

* **Status effects:** they tick at the start of each turn. Being hit with a status you already have resets its timer instead of stacking it.

  | Status | Lasts | Effect |
  |---|---|---|
  | Poisoned | 4 turns | 2 damage per turn, and keeps ticking while you walk |
  | Burning | 2 turns | 3 damage per turn |
  | Stunned | 1 turn | Skip your next action |

* **Random encounters:** generated rooms have a 35% chance of a wandering monster (Giant Rat, Cave Spider, Ghoul or Ember Imp). Some monsters inflict statuses, and some drop weapons.
* **Healing:** HP doesn't come back between fights, so watch your health as you go deeper. Only the Mage can heal.
* **Fleeing:** has a 50% chance to work. If it fails, the enemy gets its turn.

## Testing

```bash
uv run --extra llm python -m unittest discover -s tests -v
```

The tests never call the API, so they're free and work without a key. If `anthropic` isn't installed, the Claude tests are skipped and the rest still run.

## In-game commands

| Command | Shortcut | What it does |
|---|---|---|
| `look` | `l` | Describe the room |
| `go <direction>` | `n`, `s`, `e`, `w`, `u`, `d` | Move (full words like `north` also work) |
| `take <item>` | | Pick something up |
| `equip <weapon>` | | Wield a weapon you're carrying |
| `inventory` | `i` | Show your class, HP, armor, MP, weapon, spells, status effects and what you carry |
| `talk <name>` | | Speak with someone |
| `attack <name>` | | Start a fight |
| `help` | | List the commands |
| `quit` | | Leave the game |

**In a fight:** type `a` to attack, `c` to cast a spell (if you know any), or `f` to flee. When casting, pick a spell by number, or press Return to go back.

**In a conversation:**

* Scripted NPCs: enter a number to choose a reply, or `q` to leave.
* With `--llm`: type anything to talk. Press Return on an empty line, or type `bye`, to leave.
* Start a line with `/` to run `look`, `inventory`, `take`, `equip` or `help` without leaving, for example `/i` or `/take torch`.

Ctrl-C or Ctrl-D quits at any prompt.

## Cost

Each Claude call is one small Haiku request, so a typical play session costs a few cents at most. Claude generates at most 12 rooms per run, and each NPC remembers only the last 20 messages, which keeps requests from growing without limit.

## Project layout

```
src/dungeon_crawler_llm/
    __main__.py     command-line entry point and class menu
    game.py         game loop, commands and random encounters
    models.py       data classes, the rules catalog and world loading
    dialogue.py     Dialogue protocol and scripted dialogue
    rooms.py        RoomGenerator protocol, dead ends, and prefetching
    combat.py       dice, weapons, spells, status effects and fights
    llm.py          Claude dialogue and room generation
    world.toml      the starting world, classes, weapons, spells, statuses and monsters
    title.txt       title screen
tests/
    test_dungeon_crawler_llm.py
    test_combat.py
    test_llm.py
```

## More

* `TUTORIAL.md`: a walkthrough of the scripted game (written before classes and the combat system were added)
* `LLM_TUTORIAL.md`: how the Claude features work (written before room prefetching was added)
