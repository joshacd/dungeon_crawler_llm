# dungeon_crawler_llm: Project Tutorial

A walkthrough of the whole project: what each file does, why it's built this way, and how the pieces connect. By the end, you'll understand every line well enough to add rooms, NPCs, and new kinds of dialogue, including an LLM-backed one later.

---

## Contents

1. [What you're building](#1-what-youre-building)
2. [Project setup and layout](#2-project-setup-and-layout)
3. [The world file: `world.toml`](#3-the-world-file-worldtoml)
4. [Data and loading: `models.py`](#4-data-and-loading-modelspy)
5. [Dialogue: `dialogue.py`](#5-dialogue-dialoguepy)
6. [Combat: `combat.py`](#6-combat-combatpy)
7. [The game loop: `game.py`](#7-the-game-loop-gamepy)
8. [The entry point: `__main__.py`](#8-the-entry-point-__main__py)
9. [Tests](#9-tests)
10. [Extending the game](#10-extending-the-game)
11. [Getting ready for an LLM](#11-getting-ready-for-an-llm)
12. [Further reading](#12-further-reading)

---

## 1. What you're building

A small single-player text dungeon you play in the terminal:

```
You descend into the dark. Type 'help' for commands.

== Collapsed Gate ==
Rubble chokes the stair you came down. A passage leads east; a heavy iron door
stands to the north.
You see: torch
Exits: east, north

> e

== Hermit's Alcove ==
Candle stubs, a bedroll, and the smell of boiled roots. Someone lives here.
Here: Old Wenna
Exits: west

> talk wenna

Old Wenna: "Eh? Another one tumbling down the stairs. What do you want?"
  1. Who are you?
  2. I need to get through the north door.
  3. Hand over whatever you've got, old woman.
  4. Nothing. Goodbye.
Choose a number (q to leave):
```

The game has three rooms, two NPCs, a locked door, a dialogue tree with consequences, and turn-based combat. Ask Wenna politely and she gives you the key. Insult her and she fights you. Behind the north door, the Crypt Warden attacks on sight.

### Design goals

The project is small, but it's organized around four ideas you'll use in bigger programs:

* **Content is data, not code.** Rooms, NPCs, and dialogue live in `world.toml`. You can write a whole new dungeon without touching Python.
* **Each module has one job.** Loading, dialogue, combat, and the command loop are separate files, and the dependencies between them only go one way.
* **The game depends on an interface, not an implementation.** `Game` talks to a `Dialogue` protocol, not to the scripted dialogue class directly. That's the seam where an LLM can plug in later without changes to the game.
* **Randomness is injected.** Combat takes a `random.Random` object as a parameter, so a seed makes a run repeatable, and the tests can be deterministic.

### How the modules depend on each other

```
__main__.py ──► game.py ──► combat.py ──► models.py
                   │                         ▲
                   └──────► dialogue.py ─────┘
                                     world.toml (read by models.py)
```

`models.py` depends on nothing in the project. Everything else builds on it, and `__main__.py` is the only file that wires concrete pieces together.

---

## 2. Project setup and layout

```
dungeon_crawler_llm/
├── .env.example            # template for an API key (used later, for the LLM)
├── .gitignore
├── .python-version         # 3.13, read by uv
├── README.md
├── TUTORIAL.md             # this file
├── pyproject.toml          # project metadata, dependencies, CLI command
├── uv.lock                 # exact resolved versions (commit this)
├── src/
│   └── dungeon_crawler_llm/
│       ├── __init__.py
│       ├── __main__.py     # argument parsing, wiring, startup
│       ├── combat.py       # dice and fights
│       ├── dialogue.py     # Reply, the Dialogue protocol, ScriptedDialogue
│       ├── game.py         # command loop and game rules
│       ├── models.py       # dataclasses, world loading and validation
│       └── world.toml      # rooms, NPCs, dialogue trees
└── tests/
    └── test_dungeon_crawler_llm.py
```

### The `src` layout

The package lives in `src/dungeon_crawler_llm/` rather than at the project root. That's deliberate: with a `src` layout, Python can only import `dungeon_crawler_llm` through the installed project, not by accident because you happened to run a command from the project folder. If a file is missing from the package or an import is wrong, you find out right away instead of after you share the project.

`uv` installs the project into `.venv` in **editable** mode, so edits to `src/` take effect immediately without reinstalling.

### `pyproject.toml`

```toml
[project]
name = "dungeon_crawler_llm"
version = "0.1.0"
description = "A tiny CLI dungeon crawler with swappable NPC dialogue."
readme = "README.md"
requires-python = ">=3.12"
dependencies = []

[project.scripts]
dungeon_crawler_llm = "dungeon_crawler_llm.__main__:main"

[project.optional-dependencies]
llm = [
    "anthropic>=2.10.0",
]

[build-system]
requires = ["hatchling"]
build-backend = "hatchling.build"
```

* **`dependencies = []`**: the game itself uses only the standard library.
* **`requires-python = ">=3.12"`**: the code uses `X | None` types, `match` statements, and `tomllib`, which need 3.11 or newer. 3.12 is a safe floor; `.python-version` pins development to 3.13.
* **`[project.scripts]`** creates a `dungeon_crawler_llm` command that calls `main()` in `dungeon_crawler_llm/__main__.py`. That's what makes `uv run dungeon_crawler_llm` work.
* **`[project.optional-dependencies]`** defines an **extra** named `llm`. It's listed in `uv.lock` but **not installed by default**, so the base game stays dependency-free. Section 11 covers how to turn it on.
* **`[build-system]`**: hatchling is the backend that turns the project into an installable package. `uv` uses it when installing the project into `.venv`.

### Running things

```bash
cd ~/Desktop/dungeon_crawler_llm
uv run dungeon_crawler_llm              # play
uv run dungeon_crawler_llm --seed 42    # same dice rolls every run
uv run python -m dungeon_crawler_llm    # same game, run as a module
uv run python -m unittest discover -s tests -v
```

`uv run` makes sure `.venv` exists and matches `uv.lock` before it runs anything, so there's no separate "activate the environment" step.

### Comment headers

Each Python file starts with an Xcode-style header:

```python
# game.py
# dungeon_crawler_llm
#
# Created by Josha Chapman-Dodson on 11/19/26
```

These are plain comments. Python ignores them.

---

## 3. The world file: `world.toml`

All game content lives here. [TOML](https://toml.io/) is a config format with real types (strings, integers, booleans, arrays, tables), and Python reads it with the built-in `tomllib` module.

### Rooms

```toml
start = "gate"

[rooms.gate]
name = "Collapsed Gate"
description = "Rubble chokes the stair you came down. A passage leads east; a heavy iron door stands to the north."
exits = { east = "alcove", north = "crypt" }
locked = { north = "rusty key" }
items = ["torch"]
```

* `[rooms.gate]` creates a table whose **id** is `gate`. Other parts of the file refer to rooms and NPCs by id, never by display name.
* `exits` maps a direction to the id of the room it leads to.
* `locked` maps a direction to the item needed to open it. Once unlocked, it stays unlocked.
* `items` and `npcs` are lists; an empty list can simply be left out.

### NPCs

```toml
[npcs.hermit]
name = "Old Wenna"
hp = 12
attack = 2
drops = ["rusty key"]
persona = "A wary, dry-humored hermit who has lived in the dungeon for decades. ..."
barks = { encounter = "You'll regret that, pup.", hurt = "Ach! Have you no manners?", defeat = "Should've... stayed in bed..." }
```

* `drops` are items left on the floor when the NPC is defeated. Wenna drops the key, so attacking her is a second (rude) way through the door.
* `barks` are one-liners for combat events: `encounter`, `hurt`, and `defeat`.
* `persona` isn't used yet. It's a character description kept ready for an LLM to read later (section 11).
* `hostile = true` (on the Warden) means the NPC attacks as soon as you enter the room.

### Dialogue trees

Dialogue is a set of **nodes**. Each node has text and choices, and each choice names the node it leads to:

```toml
[npcs.hermit.dialogue.start]
text = "Eh? Another one tumbling down the stairs. What do you want?"
choices = [
	{ text = "Who are you?", next = "who" },
	{ text = "I need to get through the north door.", next = "door", unless = "got_key" },
	{ text = "Hand over whatever you've got, old woman.", next = "rude" },
	{ text = "Nothing. Goodbye.", next = "END" },
]

[npcs.hermit.dialogue.door]
text = "The Warden's door. You asked nicely, so... here. Don't make me regret it."
effects = ["give:rusty key", "flag:got_key"]
choices = [{ text = "Thank you.", next = "END" }]

[npcs.hermit.dialogue.rude]
text = "Oh, is that how it is?"
effects = ["fight"]
end = true
```

* Every tree must have a `start` node.
* `next = "END"` closes the conversation.
* `unless = "got_key"` hides a choice once the player has that **flag**. That's how Wenna stops offering the key after giving it.
* `effects` are the only way dialogue can change the game:

| Effect | Meaning |
|---|---|
| `give:<item>` | Add the item to the player's inventory |
| `flag:<name>` | Set a flag on the player (used by `unless`) |
| `fight` | The NPC turns hostile and attacks |

* `end = true` closes the conversation after this node's text, even without choices.

The tree is a **state machine**: the current node is the state, and the player's choice is the transition. Because it's data, a writer can rework a conversation without touching Python.

---

## 4. Data and loading: `models.py`

This module defines the game's data types and turns `world.toml` into Python objects.

### Dataclasses

```python
@dataclass
class Room:
	name: str
	description: str
	exits: dict[str, str] = field(default_factory=dict)   # direction -> room id
	locked: dict[str, str] = field(default_factory=dict)  # direction -> item needed
	items: list[str] = field(default_factory=list)
	npcs: list[str] = field(default_factory=list)         # npc ids
```

`@dataclass` generates `__init__`, `__repr__`, and `__eq__` from the annotated fields, so you declare *what* a room holds and Python writes the boilerplate.

**Why `field(default_factory=dict)` instead of `= {}`?** A default value is created **once**, when the class is defined, and shared by every instance. With `exits: dict = {}`, every room would share the *same* dictionary, so adding an exit to one room would add it to all of them. `default_factory` calls `dict()` fresh for each new instance. Dataclasses actually refuse a plain mutable default and raise `ValueError`, to protect you from this.

`Character` and `Player` follow the same pattern, plus a computed property:

```python
	@property
	def alive(self) -> bool:
		return self.hp > 0
```

`@property` lets you write `npc.alive` like a field while it's calculated from `hp` every time. There's no separate "alive" value to forget to update.

`Character.dialogue` is typed as plain `dict`: it holds the raw TOML node tables, which `ScriptedDialogue` reads directly.

### `GameState`

```python
@dataclass
class GameState:
	rooms: dict[str, Room]
	npcs: dict[str, Character]
	player: Player
	location: str
	previous: str | None = None

	@property
	def room(self) -> Room:
		return self.rooms[self.location]

	def npcs_here(self) -> list[Character]:
		return [self.npcs[n] for n in self.room.npcs if self.npcs[n].alive]
```

Everything that changes during play is in one object. Rooms hold NPC **ids**, and `npcs_here()` looks them up in `self.npcs` and skips the dead. Storing ids instead of objects means each NPC exists exactly once, and defeating one in a room updates it everywhere.

`previous` remembers the last room so fleeing a fight can put you back where you came from.

### Loading the world

```python
def load_world(path: Path = WORLD_FILE) -> GameState:
	with path.open("rb") as f:
		data = tomllib.load(f)

	rooms = {room_id: Room(**room) for room_id, room in data["rooms"].items()}
	npcs = {npc_id: Character(**npc) for npc_id, npc in data.get("npcs", {}).items()}
	check_world(rooms, npcs)
	return GameState(rooms, npcs, Player(), location=data["start"])
```

* `WORLD_FILE = Path(__file__).parent / "world.toml"` finds the file next to `models.py`, so the game works no matter which folder you run it from.
* `tomllib` requires the file to be opened in **binary** mode (`"rb"`); it handles the UTF-8 decoding itself.
* `Room(**room)` unpacks a dict into keyword arguments: `{"name": "Crypt", "description": "..."}` becomes `Room(name="Crypt", description="...")`. TOML keys must match field names exactly. A typo like `exit =` raises `TypeError: unexpected keyword argument` immediately, which is a useful check in itself.
* Every call returns a **fresh** `GameState`. The tests depend on that: each one loads its own world, so they can't affect each other.

### Validating the world

```python
def check_world(rooms: dict[str, Room], npcs: dict[str, Character]) -> None:
	"""Catch typos in world.toml at startup instead of mid-game."""
```

`check_world` follows every reference in the file (exits to rooms, rooms to NPCs, choices to dialogue nodes), **collects all the problems**, and raises one `ValueError` listing them. Without it, a typo like `next = "dorr"` would only crash when a player happened to pick that choice. Reporting everything at once also saves you fix-run-fix cycles.

---

## 5. Dialogue: `dialogue.py`

### `Reply`

```python
@dataclass
class Reply:
	"""One thing an NPC says, plus what the player can do next."""
	text: str
	choices: list[tuple[str, str]] = field(default_factory=list)  # (label shown, key sent back)
	effects: list[str] = field(default_factory=list)              # e.g. "give:rusty key"
	done: bool = False
```

`Reply` is the **only** thing dialogue hands back to the game. A choice has two parts: the label the player sees ("Who are you?") and the key sent back when it's picked (`"who"`). The game shows labels and returns keys without knowing what either means.

### The `Dialogue` protocol

```python
class Dialogue(Protocol):
	"""Anything that can voice an NPC. The game only ever talks to this."""

	def respond(self, npc: Character, state: GameState, said: str | None) -> Reply:
		...
```

A `typing.Protocol` describes a shape: "any object with a `respond` method that takes these arguments and returns a `Reply`." Classes **don't inherit from it or register with it**. If a class has a matching method, it counts. This is called **structural typing**, the static version of duck typing. (Swift's protocols are similar, except Swift requires you to declare conformance explicitly.)

At runtime, the protocol does nothing. Its value is for type checkers (and your editor), which will flag a dialogue class whose `respond` doesn't match.

The `said` argument has three meanings:

* `None`: the conversation is just opening.
* A choice key such as `"door"`: the player picked a choice.
* Free text: the player typed something, when the reply offered no choices. Scripted dialogue never does this; it's there for an LLM later.

### `ScriptedDialogue`

```python
class ScriptedDialogue:
	"""Walks the dialogue tree from world.toml. Each choice key is a node id."""

	def respond(self, npc: Character, state: GameState, said: str | None) -> Reply:
		node_id = said or "start"
		if node_id not in npc.dialogue:  # END, or an NPC with no script
			return Reply("", done=True)

		node = npc.dialogue[node_id]
		flags = state.player.flags
		choices = [
			(choice["text"], choice["next"])
			for choice in node.get("choices", [])
			if choice.get("unless") not in flags
		]
		return Reply(
			text=node[node_id and "text"],
			choices=choices,
			effects=node.get("effects", []),
			done=node.get("end", False) or not choices,
		)
```

The trick that keeps this short: **choice keys are node ids**. When the player picks "Who are you?", the game sends back `"who"`, which is exactly the next node to show. No separate lookup is needed.

* `said or "start"`: `None` is falsy, so the first call starts at `"start"`.
* `"END"` isn't a node, so it falls into the first `if` and closes the conversation. NPCs without any dialogue land there too.
* `choice.get("unless") not in flags`: choices without `unless` return `None`, which is never in the flags set, so they're always shown.
* `done` is true when the node says `end = true`, or when there's nothing left to choose.

`ScriptedDialogue` reads game state (flags) but **never changes it**. It only *requests* changes through `effects`, and the game decides whether to apply them. That rule matters a lot once the dialogue comes from a model instead of a file.

---

## 6. Combat: `combat.py`

```python
def roll_damage(attack: int, rng: random.Random) -> int:
	return max(1, attack + rng.randint(-2, 2))
```

Damage is the attack stat plus or minus 2, never less than 1. `randint` includes both ends.

### Injecting the random number generator

Every function that rolls dice takes `rng: random.Random` as a parameter instead of calling the module-level `random.randint`. That's **dependency injection**:

* `random.Random(42)` produces the same sequence of numbers every time, so `--seed 42` replays the same fight.
* Tests pass a seeded generator and get the same result on every run.
* `random.Random(None)` (no seed) seeds from the system, so normal play is still random.

Using a separate `Random` object also means other code calling the global `random` functions can't throw off the sequence.

### Barks

```python
def say(npc: Character, event: str) -> None:
	if line := npc.barks.get(event):
		print(f'{npc.name}: "{line}"')
```

`:=` (the "walrus" operator) assigns and tests in one expression: get the line, and if there is one, print it. NPCs without a bark for an event just say nothing.

### The fight loop

```python
def fight(player: Player, enemy: Character, rng: random.Random) -> bool:
	"""Run a fight. Returns True if the player won, False if they fled or died."""
	say(enemy, "encounter")

	while player.alive and enemy.alive:
		...
		if action == "f":
			if rng.random() < 0.5:
				print("You get away!")
				return False
			print("You can't get away!")
		elif action == "a":
			...
			if not enemy.alive:
				break
			say(enemy, "hurt")
		else:
			print("Type a or f.")
			continue

		damage = roll_damage(enemy.attack, rng)
		player.hp -= damage
		...
```

Each round is the player's action, then the enemy's attack. The control flow does the bookkeeping:

* A **failed flee** falls through, so the enemy still gets a free hit. Running away has a cost.
* `break` after a killing blow skips the enemy's attack, since a defeated enemy can't hit back.
* `continue` on bad input restarts the loop **without** the enemy attacking, so a typo doesn't cost HP.

`fight` returns a `bool` and leaves the consequences (drops, retreating to the previous room) to `Game`. Combat only knows about one player and one enemy, not rooms.

---

## 7. The game loop: `game.py`

`Game` holds the state, the dialogue implementation, and the RNG, all passed in from outside:

```python
class Game:
	def __init__(self, state: GameState, dialogue: Dialogue, rng: random.Random) -> None:
```

The `dialogue` parameter is typed as the **protocol**. `Game` never imports or names `ScriptedDialogue`.

### Reading commands

```python
		while self.state.player.alive:
			try:
				line = input("\n> ").strip().lower()
			except EOFError:  # Ctrl-D
				break
			line = SHORTCUTS.get(line, line)
			verb, _, arg = line.partition(" ")
```

* **`SHORTCUTS.get(line, line)`** expands `n` to `go north`, `i` to `inventory`, and so on. The second argument is the fallback, so anything that isn't a shortcut passes through unchanged.
* **`str.partition(" ")`** splits at the **first** space only and always returns three parts: `"take silver chalice"` becomes `("take", " ", "silver chalice")`. Multi-word items stay whole, and a bare `"look"` gives `("look", "", "")` with no `IndexError` to handle.
* `EOFError` happens on Ctrl-D, or when input piped from a file runs out. Ending cleanly makes the game scriptable.

### Dispatching with `match`

```python
			match verb:
				case "look":
					self.look()
				case "go":
					self.go(arg)
				...
				case "":
					pass
				case _:
					print("You can't do that. Type 'help'.")
```

`match` compares `verb` against each literal pattern in order. `case _` is the wildcard. The empty-line case keeps a stray Return from printing an error.

### Commands

**`go`** uses guard clauses (`return` early) for each way the move can fail, then performs it. An unlocked door is removed from `room.locked`, so you don't need the key twice. After moving, the first hostile NPC in the room starts a fight.

**`take`** moves an item name from the room's list to the inventory. The item must match exactly; `take chalice` won't find `silver chalice`.

**`find`** locates an NPC by partial name (`talk wenna` finds "Old Wenna"). If only one NPC is present, the name is optional.

### Talking

```python
		said: str | None = None
		while True:
			reply = self.dialogue.respond(npc, self.state, said)
			if reply.text:
				print(f'\n{npc.name}: "{reply.text}"')
			elif said is None:
				print(f"{npc.name} has nothing to say.")
			self.apply(reply.effects, npc)
			if reply.done or npc.hostile:
				break
			said = self.ask(reply)
			if said is None:
				break

		if npc.hostile:
			self.start_fight(npc)
```

The game's half of the conversation: show the reply, apply its effects, stop if the conversation is over, otherwise ask the player and send their answer back. It works the same for any `Dialogue` implementation.

If an effect made the NPC hostile, the loop exits and the fight starts **after** the conversation. That way combat isn't nested inside dialogue.

**`ask`** shows numbered choices and returns the chosen **key**, or `None` if the player types `q`. It loops until the input is valid. If a reply has no choices, it switches to a `You:` prompt for free text. Scripted dialogue never triggers this branch; it's the hook for an LLM later.

### Applying effects

```python
	def apply(self, effects: list[str], npc: Character) -> None:
		"""The only place dialogue is allowed to change the game."""
		player = self.state.player
		for effect in effects:
			kind, _, arg = effect.partition(":")
			match kind:
				case "give" if arg and arg not in player.inventory:
					player.inventory.append(arg)
					print(f"  (You received the {arg}.)")
				case "flag" if arg:
					player.flags.add(arg)
				case "fight":
					npc.hostile = True
```

Every change dialogue makes to the game goes through this one method. The `if` after a `case` is a **guard**: the case matches only if the condition is also true. So `give:` with no item, or a duplicate gift, does nothing. Unknown effects match no case and are silently ignored.

Having one narrow entry point means the rules (no duplicate items, valid arguments only) are enforced in one place, whatever produced the effects.

### Fighting

```python
	def start_fight(self, npc: Character) -> None:
		npc.hostile = True
		print(f"\n-- {npc.name} attacks! --")
		if fight(self.state.player, npc, self.rng):
			drops = [item for item in npc.drops if item not in self.state.player.inventory]
			self.state.room.items.extend(drops)
			if drops:
				print("Something clatters to the floor.")
		elif self.state.player.alive and self.state.previous:
			self.state.location = self.state.previous
			self.look()
```

* **Win:** drops land on the floor. Items you already carry are skipped, so killing Wenna after she gave you the key doesn't create a second one.
* **Flee:** you return to the previous room.
* **Die:** nothing happens here. The main loop's `while self.state.player.alive` condition ends the game.

---

## 8. The entry point: `__main__.py`

```python
def main() -> None:
	parser = argparse.ArgumentParser(prog="dungeon_crawler_llm", description="A tiny CLI dungeon crawler.")
	parser.add_argument("--seed", type=int, help="fix the dice for repeatable runs")
	args = parser.parse_args()

	# Any class with a matching respond() method can go here (see dialogue.Dialogue).
	dialogue: Dialogue = ScriptedDialogue()

	try:
		Game(load_world(), dialogue, random.Random(args.seed)).run()
	except KeyboardInterrupt:  # Ctrl-C
		print("\nFarewell.")


if __name__ == "__main__":
	main()
```

This is the **composition root**: the one place that picks concrete classes and connects them. Everything else receives its collaborators as parameters.

* `argparse` handles `--seed` and generates `--help` for free. `type=int` converts the value and rejects non-numbers with a clear error. With no `--seed`, `args.seed` is `None`, which gives normal random play.
* The annotation `dialogue: Dialogue` says the variable can hold *any* dialogue implementation. That matters when another one is chosen here later.
* Catching `KeyboardInterrupt` turns Ctrl-C into a clean goodbye instead of a traceback.
* A file named `__main__.py` inside a package is what runs for `python -m dungeon_crawler_llm`. The `if __name__ == "__main__":` check makes that work, while `[project.scripts]` calls `main()` directly for the `dungeon_crawler_llm` command.

---

## 9. Tests

The tests use the standard library's `unittest`, so there's nothing to install.

```bash
uv run python -m unittest discover -s tests -v
```

`discover -s tests` finds files named `test*.py` in `tests/`, and runs every method starting with `test` in every `unittest.TestCase` subclass.

| Test | Checks |
|---|---|
| `test_world_loads` | `world.toml` parses and passes validation |
| `test_bad_exit_is_reported` | `check_world` rejects an exit to a room that doesn't exist |
| `test_door_choice_hidden_after_key` | `unless` hides the door choice once `got_key` is set |
| `test_door_node_gives_key` | The `door` node requests `give:rusty key` |
| `test_same_seed_same_result` | Two fights with the same seed end with the same HP |

### Testing code that reads input

`fight()` calls `input()` and `print()`. The combat test replaces both temporarily:

```python
			with patch("builtins.input", return_value="a"), patch("builtins.print"):
				fight(state.player, warden, random.Random(1))
```

`unittest.mock.patch` swaps a name for a mock until the `with` block ends. Here every `input()` returns `"a"` (always attack), and `print` is silenced so the test output stays clean. The test then runs the fight twice with the same seed and checks that both runs end the same way, which is exactly what injecting the RNG promises.

### Why each test calls `load_world()`

Games mutate state: HP drops, items move. If tests shared one `GameState`, one test's damage would leak into the next, and results would depend on the order tests run in. Loading a fresh world per test keeps them independent.

---

## 10. Extending the game

### Add a room

In `world.toml`, add the room and connect it in **both** directions:

```toml
[rooms.gate]
exits = { east = "alcove", north = "crypt", west = "well" }

[rooms.well]
name = "Dry Well"
description = "A ring of stones around a shaft. Cold air rises from below."
exits = { east = "gate" }
items = ["rope"]
```

If you mistype a room id, `check_world` tells you at startup.

### Add an NPC with dialogue

```toml
[npcs.rat]
name = "Talking Rat"
hp = 3
attack = 1
barks = { encounter = "Squeak! Bad idea!" }

[npcs.rat.dialogue.start]
text = "Psst. Got cheese?"
choices = [
	{ text = "Sorry, no.", next = "END" },
	{ text = "Here.", next = "thanks", unless = "fed_rat" },
]

[npcs.rat.dialogue.thanks]
text = "A friend! There's a loose stone in the crypt. Just saying."
effects = ["flag:fed_rat"]
end = true
```

Then add `npcs = ["rat"]` to a room.

### Add a new effect

Effects are a small command language between dialogue and the game. To add one, such as `heal:<amount>`, add a case to `Game.apply`:

```python
				case "heal" if arg.isdigit():
					player.hp = min(30, player.hp + int(arg))
					print(f"  (You feel better. HP {player.hp}.)")
```

Then use `effects = ["heal:10"]` in any dialogue node. Nothing else changes: `ScriptedDialogue` passes effects through without interpreting them.

### Add a command

Add a `case` in `Game.run`, a method that does the work, and a line in `HELP`. For example, a `drop <item>` command is `take` in reverse.

---

## 11. Getting ready for an LLM

The project doesn't use an LLM yet, but several pieces are already in place so one can be added without restructuring:

| Already in place | Why it matters later |
|---|---|
| `Dialogue` protocol | An LLM class with a matching `respond()` drops into `__main__.py`; `Game` doesn't change |
| `said` can be free text | An LLM can take anything the player types, not just choice keys |
| `ask()` free-text branch | A `Reply` with no choices gets a `You:` prompt |
| `Game.apply` as the one entry point | Model output can only change the game through checked effects |
| `persona` on each NPC | Character notes ready for a system prompt |
| Optional `llm` extra in `pyproject.toml` | `anthropic` is resolved in `uv.lock` but not installed until you ask |
| `.env.example` + `.env` in `.gitignore` | A safe place for the API key, already excluded from git |

### Install the Anthropic library

```bash
uv sync --extra llm
uv run --extra llm python -c "import anthropic; print(anthropic.__version__)"
```

`--extra llm` installs the optional group. A plain `uv sync` or `uv run` without `--extra llm` removes it again, because uv keeps `.venv` matching exactly what you ask for. When the LLM code exists, run with `uv run --extra llm ...`, or move `anthropic` into the main `dependencies` list once the feature is permanent.

### Set up the key

```bash
cp .env.example .env
# edit .env and paste your key after ANTHROPIC_API_KEY=
git status   # .env should not be listed
```

`uv run --env-file .env ...` loads the key for one command.

### What's left to write

1. An `llm.py` module with a class like `ClaudeDialogue` that implements `respond()`. It builds a system prompt from `persona`, keeps per-NPC message history, asks Claude for a JSON reply (`text`, `effects`, `end`), and returns a `Reply` with **no choices**, so the game switches to free text.
2. An **allow-list** of effects per NPC, based on what their script could already do, so the model can't hand out items it shouldn't.
3. A **fallback** to `ScriptedDialogue` when the API call fails.
4. A `--llm` flag in `__main__.py` that picks the class.

`~/Desktop/cs212-lab6-claude-api.md` walks through the API-call part in detail. It was written for the original project, so read `cs212_lab6` as `dungeon_crawler_llm` and `cs212-lab6` as `dungeon_crawler_llm`. It also assumes an existing `LLMDialogue` class, which this project doesn't have yet.

---

## 12. Further reading

* [`dataclasses`](https://docs.python.org/3/library/dataclasses.html), including [mutable default values](https://docs.python.org/3/library/dataclasses.html#mutable-default-values)
* [`typing.Protocol`](https://docs.python.org/3/library/typing.html#typing.Protocol) and [PEP 544 (structural subtyping)](https://peps.python.org/pep-0544/)
* [`tomllib`](https://docs.python.org/3/library/tomllib.html) and the [TOML spec](https://toml.io/en/v1.0.0)
* [The `match` statement tutorial (PEP 636)](https://peps.python.org/pep-0636/)
* [`random.Random`](https://docs.python.org/3/library/random.html#random.Random) and [reproducibility](https://docs.python.org/3/library/random.html#notes-on-reproducibility)
* [`argparse` tutorial](https://docs.python.org/3/howto/argparse.html)
* [`unittest`](https://docs.python.org/3/library/unittest.html) and [`unittest.mock.patch`](https://docs.python.org/3/library/unittest.mock.html#patch)
* [`__main__` and `python -m`](https://docs.python.org/3/library/__main__.html)
* [uv: projects](https://docs.astral.sh/uv/concepts/projects/), [optional dependencies](https://docs.astral.sh/uv/concepts/projects/dependencies/#optional-dependencies), and [entry points](https://docs.astral.sh/uv/concepts/projects/config/#entry-points)
* [Python Packaging Guide: src layout vs. flat layout](https://packaging.python.org/en/latest/discussions/src-layout-vs-flat-layout/)
