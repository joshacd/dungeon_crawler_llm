# dungeon_crawler_llm: Adding Claude

This tutorial continues from section 11 of `TUTORIAL.md`. By the end, Claude will do two jobs in the game:

1. **Voice NPCs.** You type whatever you want to Old Wenna, and she answers in character.
2. **Generate rooms.** Some exits lead into unexplored territory, and Claude invents each room the first time you walk through.

Without the `--llm` flag, the game plays exactly as before. The same is true if an API call fails: the game falls back to the scripted version instead of crashing.

Every code block here was run and tested against the project as it is now: `anthropic` 2.10.0, Python 3.13, and uv 0.13.

## Contents

1. [The rule: Claude writes, your code decides](#1-the-rule-claude-writes-your-code-decides)
2. [Before you start](#2-before-you-start)
3. [How a Claude call works](#3-how-a-claude-call-works)
4. [Step 1: Unexplored exits in `models.py`](#4-step-1-unexplored-exits-in-modelspy)
5. [Step 2: The `RoomGenerator` protocol in `rooms.py`](#5-step-2-the-roomgenerator-protocol-in-roomspy)
6. [Step 3: Exploring in `game.py`](#6-step-3-exploring-in-gamepy)
7. [Step 4: Mark exits in `world.toml`](#7-step-4-mark-exits-in-worldtoml)
8. [Checkpoint: play offline](#8-checkpoint-play-offline)
9. [Step 5: `llm.py`](#9-step-5-llmpy)
10. [Step 6: The `--llm` flag in `__main__.py`](#10-step-6-the---llm-flag-in-__main__py)
11. [Step 7: Tests without the network](#11-step-7-tests-without-the-network)
12. [Running it](#12-running-it)
13. [Troubleshooting](#13-troubleshooting)
14. [Where to go next](#14-where-to-go-next)
15. [Further reading](#15-further-reading)

---

## 1. The rule: Claude writes, your code decides

A language model is good at writing and unreliable at following rules. So the design gives Claude the writing and keeps every rule in Python:

| Claude decides | Your code decides |
|---|---|
| What an NPC says | Which actions an NPC is allowed to take right now |
| Which allowed action to take, if any | What that action does (the effects come from `world.toml`, not from Claude) |
| A new room's name and description | The room's id, and the exit back to where you came from |
| Which items and onward exits to suggest | Whether those items and exits are allowed, and how many rooms can exist in total |

This works because the project already funnels everything through narrow interfaces:

* **`Dialogue` protocol.** `Game` only ever calls `respond()`, so `ClaudeDialogue` can replace `ScriptedDialogue` without `Game` knowing.
* **`Game.apply`.** It's still the only place dialogue can change the game. Claude never produces an effect string itself: it picks an action id, and the effects for that action come from your script.
* **`check_world`-style validation.** Generated rooms are cleaned up before they're added to the map, the same way `world.toml` is checked at startup.

You'll add a second protocol, `RoomGenerator`, that works the same way: a simple offline version (`DeadEnds`) for tests and normal play, and a Claude version (`ClaudeRooms`) for `--llm`.

### New and changed files

```
dungeon_crawler_llm/
├── src/dungeon_crawler_llm/
│   ├── __main__.py      changed: --llm flag
│   ├── game.py          changed: explore(), u/d shortcuts
│   ├── llm.py           new: everything that talks to Claude
│   ├── models.py        changed: OPPOSITE, Room.unexplored
│   ├── rooms.py         new: RoomGenerator protocol + DeadEnds
│   └── world.toml       changed: unexplored exits in the crypt
└── tests/
    └── test_llm.py      new
```

Only `llm.py` imports `anthropic`. Everything else runs without it, which is why plain `uv run dungeon_crawler_llm` keeps working.

---

## 2. Before you start

### Install the `llm` extra

`anthropic` is already listed as an optional dependency in `pyproject.toml`:

```toml
[project.optional-dependencies]
llm = [
    "anthropic>=2.10.0",
]
```

Install it:

```bash
uv sync --extra llm
```

`pydantic` comes along as a dependency of `anthropic`. You'll use it to describe the shape of Claude's replies.

One correction to `TUTORIAL.md`: it says a plain `uv run` removes the extra. It doesn't. `uv run` only adds what's missing, while `uv sync` without `--extra llm` does remove it, because `uv sync` makes `.venv` match exactly. To be safe, always pass `--extra llm` when you want Claude.

### The API key

You already have a `.env` file. It should contain one line:

```
ANTHROPIC_API_KEY=sk-ant-...
```

Check that git is ignoring it:

```bash
git check-ignore .env   # prints ".env" if it's ignored
```

`uv run --env-file .env` loads the key for that one command. It never ends up in your shell or in the code.

### Cost

The game uses **Claude Haiku 5.5** (`claude-haiku-5-5`), the fastest and cheapest current model, at $0.10 per million input tokens and $0.50 per million output tokens. A single NPC reply or room is roughly 1,000 to 2,000 tokens in total, so a full play session costs well under a cent. To be safe, set a monthly spending limit in the Claude Console anyway.

---

## 3. How a Claude call works

Every request to the Messages API has the same parts:

```python
response = client.messages.create(
	model="claude-haiku-5-5",
	max_tokens=1024,
	system="You are Old Wenna, a wary hermit...",   # who Claude is and the rules
	messages=[                                        # the conversation so far
		{"role": "user", "content": "Who are you?"},
		{"role": "assistant", "content": "Wenna. I keep the candles lit."},
		{"role": "user", "content": "What's behind the north door?"},
	],
)
```

* **`system`** is the briefing: persona, setting and rules. It isn't part of the conversation.
* **`messages`** alternate `user` and `assistant`, start with `user`, and **must end with `user`**. Haiku 5.5 doesn't support "prefilling" the start of Claude's reply.
* **The API has no memory.** Each request sends the whole conversation again, so `ClaudeDialogue` stores a message list per NPC.

### Structured outputs

Free-form text would be hard to use: the game needs to know *what Wenna says*, *whether she does something*, and *whether the conversation is over*. Structured outputs solve this. You describe the reply as a Pydantic model, and the API **guarantees** the JSON matches it:

```python
from pydantic import BaseModel

class NpcTurn(BaseModel):
	text: str
	action: str
	end: bool

response = client.messages.parse(
	model="claude-haiku-5-5",
	max_tokens=2048,
	system="...",
	messages=[...],
	output_format=NpcTurn,
)
turn = response.parsed_output   # an NpcTurn instance, already validated
```

`messages.parse()` turns `NpcTurn` into a JSON schema, sends it with the request, and parses the reply back into an `NpcTurn`.

The schema guarantees **shape, not permission**. Claude can't return a missing field or a number where a string belongs, but it can still return `action="give_everything"`. Checking *values* is your code's job. That's what the allow-lists in `llm.py` do.

### Thinking and effort

Haiku 5.5 always "thinks" briefly before answering, and that can't be switched off. Two settings keep it fast:

* **`output_config={"effort": "low"}`** asks for less thinking. A one-line NPC reply doesn't need much.
* **`max_tokens` counts thinking too.** If it's too small, the reply gets cut off mid-JSON and `parsed_output` is `None`. 2048 leaves plenty of room.

Haiku 5.5 doesn't accept a `temperature` setting, so don't add one.

### What can go wrong

| Problem | What you get | Handled by |
|---|---|---|
| No network, timeout, server error, bad key | An `anthropic.APIError` subclass | Catching `anthropic.APIError` |
| Reply cut off, or Claude declines | `parsed_output is None` | `ask_claude` raises `ValueError` |
| JSON doesn't validate | `pydantic.ValidationError` (a `ValueError` subclass) | Catching `ValueError` |

Every case ends up in one `except`, and every `except` falls back to the scripted version.

---

## 4. Step 1: Unexplored exits in `models.py`

Room generation needs a way to mark an exit as "nothing generated here yet." Keep those exits in their own list, separate from `exits`, so `check_world` never treats them as broken links.

Add `OPPOSITE` under `WORLD_FILE`:

```python
WORLD_FILE = Path(__file__).parent / "world.toml"

OPPOSITE = {
	"north": "south", "south": "north",
	"east": "west", "west": "east",
	"up": "down", "down": "up",
}
```

It does two jobs: its keys are the list of valid directions, and its values give the way back.

Add one field to the end of `Room`:

```python
@dataclass
class Room:
	name: str
	description: str
	exits: dict[str, str] = field(default_factory=dict)   # direction -> room id
	locked: dict[str, str] = field(default_factory=dict)  # direction -> item needed
	items: list[str] = field(default_factory=list)
	npcs: list[str] = field(default_factory=list)         # npc ids
	unexplored: list[str] = field(default_factory=list)   # directions not generated yet
```

Because it has a default, every existing room in `world.toml` still loads without changes.

In `check_world`, add a check inside the room loop, between the exits check and the NPC check:

```python
	for room_id, room in rooms.items():
		for direction, target in room.exits.items():
			if target not in rooms:
				problems.append(f"room '{room_id}': exit '{direction}' leads to unknown room '{target}'")
		for direction in room.unexplored:
			if direction not in OPPOSITE:
				problems.append(f"room '{room_id}': unexplored '{direction}' is not a direction")
			if direction in room.exits:
				problems.append(f"room '{room_id}': '{direction}' is both an exit and unexplored")
		for npc_id in room.npcs:
			if npc_id not in npcs:
				problems.append(f"room '{room_id}': unknown npc '{npc_id}'")
```

This catches typos like `unexplored = ["est"]` at startup, just like a bad exit.

---

## 5. Step 2: The `RoomGenerator` protocol in `rooms.py`

Create `src/dungeon_crawler_llm/rooms.py`:

```python
# rooms.py
# dungeon_crawler_llm
#
# Created by Josha Chapman-Dodson on 11/21/26

from typing import Protocol

from .models import GameState, Room


class RoomGenerator(Protocol):
	"""Anything that can build a room behind an unexplored exit."""

	def generate(self, state: GameState, direction: str) -> Room:
		"""Return a new room the player reaches by going `direction`
		from state.room. The game adds the exit back; don't add it here."""
		...


class DeadEnds:
	"""Offline generator: every unexplored exit is a dead end."""

	def generate(self, state: GameState, direction: str) -> Room:
		return Room(
			name="Collapsed Passage",
			description="The passage ends in a heap of fallen stone. There is no way forward.",
		)
```

It follows the same pattern as `dialogue.py`:

| `dialogue.py` | `rooms.py` |
|---|---|
| `Dialogue` protocol | `RoomGenerator` protocol |
| `respond(npc, state, said) -> Reply` | `generate(state, direction) -> Room` |
| `ScriptedDialogue`: offline, deterministic | `DeadEnds`: offline, deterministic |
| `ClaudeDialogue` (in `llm.py`) | `ClaudeRooms` (in `llm.py`) |

A generator only *writes* a room. It doesn't give it an id or connect it to anything. That keeps every generator simple, and it means map-building lives in one place, `Game.explore`, which you'll write next.

---

## 6. Step 3: Exploring in `game.py`

### Imports

```python
import random
import textwrap

from .combat import fight
from .dialogue import Dialogue, Reply
from .models import OPPOSITE, Character, GameState
from .rooms import DeadEnds, RoomGenerator
```

### Up and down

Generated rooms can lead up or down, so add shortcuts for them and update the help line:

```python
HELP = """Commands:
  look (l)              describe the room
  go <direction>        move (shortcuts: n, s, e, w, u, d)
  take <item>           pick something up
  inventory (i)         show HP and what you carry
  talk <name>           speak with someone
  attack <name>         start a fight
  help                  show this list
  quit                  leave the game"""

SHORTCUTS = {
	"n": "go north", "s": "go south", "e": "go east", "w": "go west",
	"u": "go up", "d": "go down",
	"l": "look", "i": "inventory",
}
```

### `__init__`

```python
class Game:
	def __init__(
		self,
		state: GameState,
		dialogue: Dialogue,
		rng: random.Random,
		rooms: RoomGenerator | None = None,
	) -> None:
		self.state = state
		self.dialogue = dialogue
		self.rng = rng
		self.rooms = rooms if rooms is not None else DeadEnds()
```

`rooms` is optional, so anything that already builds a `Game` with three arguments still works.

Why `None` and not `rooms: RoomGenerator = DeadEnds()`? A default value is created **once**, when the function is defined, and every call shares that same object. `DeadEnds` has no state, so sharing would be harmless here. But `ClaudeRooms` counts how many rooms it has made, and a shared default would quietly carry that count across games. Defaulting to `None` and building the object inside the function avoids that whole class of bug. It's the same reason dataclasses use `field(default_factory=list)`.

### `look`

Unexplored exits should look like any other exit:

```python
		print("Exits: " + ", ".join([*room.exits, *room.unexplored]))
```

`[*a, *b]` unpacks both into one list. Iterating a dict gives its keys, so `*room.exits` yields the directions.

### `go`

Add two lines at the top. If the direction is unexplored, build the room first, then let the existing code move the player as usual:

```python
	def go(self, direction: str) -> None:
		room = self.state.room
		if direction in room.unexplored:
			self.explore(direction)
		if direction not in room.exits:
			print("You can't go that way.")
			return
```

Leave the rest of `go` unchanged.

### `explore`

Add this method to the helpers section, just above `start_fight`:

```python
	def explore(self, direction: str) -> None:
		"""Build the room behind an unexplored exit and link it both ways."""
		print("You feel your way forward into the dark...")
		here = self.state.location
		room = self.state.room
		new_room = self.rooms.generate(self.state, direction)

		new_id = f"gen{len(self.state.rooms)}"
		new_room.exits[OPPOSITE[direction]] = here
		new_room.unexplored = [d for d in new_room.unexplored if d not in new_room.exits]
		room.exits[direction] = new_id
		room.unexplored.remove(direction)
		self.state.rooms[new_id] = new_room
```

Line by line:

* **`new_id`**: Rooms are never removed, so `len(self.state.rooms)` only grows, and `gen3`, `gen4`, and so on are always unique. Claude never chooses an id.
* **The way back**: Your code adds it, so every generated room can be left the way you came in.
* **The filter**: This removes anything in `unexplored` that now collides with a real exit. It enforces the rule `check_world` checks, for rooms that never pass through `check_world`.
* **The last three lines**: The old room swaps `direction` from unexplored to a real exit, and the new room joins the map. From then on, it's an ordinary room.

The "feel your way forward" line also covers the second or two a Claude call takes.

---

## 7. Step 4: Mark exits in `world.toml`

Give the crypt two ways into the unknown:

```toml
[rooms.crypt]
name = "Crypt"
description = "Stone coffins line the walls. One lid has been pushed aside from within."
exits = { south = "gate" }
unexplored = ["east", "down"]
items = ["silver chalice"]
npcs = ["warden"]
```

The Warden guards the crypt, so the player has to win a fight before exploring. The rest of the generated dungeon is a reward for getting past him.

---

## 8. Checkpoint: play offline

Run the game without `--llm` and walk into an unexplored exit:

```bash
uv run dungeon_crawler_llm
```

After the key, the crypt and the Warden, you should see:

```
== Crypt ==
Stone coffins line the walls. One lid has been pushed aside from within.
You see: silver chalice
Exits: south, east, down

> e
You feel your way forward into the dark...

== Collapsed Passage ==
The passage ends in a heap of fallen stone. There is no way forward.
Exits: west
```

Going `w` returns you to the crypt, and `look` there still lists `east`. If this works, the map-building is done, and anything that goes wrong from here is in `llm.py`.

---

## 9. Step 5: `llm.py`

Here's the whole file. Each part is explained after it.

```python
# llm.py
# dungeon_crawler_llm
#
# Created by Josha Chapman-Dodson on 11/21/26

import sys
from typing import Literal

import anthropic
from anthropic.types import MessageParam
from pydantic import BaseModel, Field

from .dialogue import Dialogue, Reply
from .models import OPPOSITE, Character, GameState, Room
from .rooms import RoomGenerator

MODEL = "claude-haiku-5-5"
MAX_TOKENS = 2048        # includes Claude's thinking, not just the visible reply
MAX_HISTORY = 20         # messages kept per NPC (an even number keeps user/assistant pairs)
MAX_GENERATED = 8        # rooms Claude may create in one run
MAX_NEW_EXITS = 2        # onward exits per generated room
ROOM_ITEMS = ["torch", "rope", "bone", "coin", "candle", "rag", "cracked bowl"]

# Errors that mean "Claude didn't give us something usable"; callers fall back.
# pydantic's ValidationError is a subclass of ValueError.
LLM_ERRORS = (anthropic.APIError, ValueError)


def make_client() -> anthropic.Anthropic:
	"""Reads ANTHROPIC_API_KEY from the environment."""
	return anthropic.Anthropic(timeout=30.0, max_retries=1)


def ask_claude[T: BaseModel](
	client: anthropic.Anthropic, system: str, messages: list[MessageParam], schema: type[T]
) -> T:
	"""Send one request and return Claude's reply parsed into `schema`."""
	response = client.messages.parse(
		model=MODEL,
		max_tokens=MAX_TOKENS,
		system=system,
		messages=messages,
		output_format=schema,
		output_config={"effort": "low"},
	)
	if response.parsed_output is None:
		raise ValueError(f"no structured reply (stop_reason={response.stop_reason})")
	return response.parsed_output


def warn(error: Exception) -> None:
	print(f"  [llm] {type(error).__name__}: {error}", file=sys.stderr)


# ---------- dialogue ----------

class NpcTurn(BaseModel):
	text: str = Field(description="What the character says out loud. One to three short sentences.")
	action: str = Field(description="The id of one allowed action to take now, or an empty string.")
	end: bool = Field(description="True if this reply ends the conversation.")


def available_actions(npc: Character, flags: set[str]) -> dict[str, dict]:
	"""Script nodes with effects that the player could still reach.

	A node is blocked when a choice leading to it has an `unless` flag the
	player already has; that's the same rule ScriptedDialogue uses."""
	blocked = {
		choice["next"]
		for node in npc.dialogue.values()
		for choice in node.get("choices", [])
		if choice.get("unless") in flags
	}
	return {
		node_id: node
		for node_id, node in npc.dialogue.items()
		if node.get("effects") and node_id not in blocked
	}


def dialogue_prompt(npc: Character, state: GameState, actions: dict[str, dict]) -> str:
	room = state.room
	carrying = ", ".join(state.player.inventory) or "nothing"
	script = "\n".join(f"- {node['text']}" for node in npc.dialogue.values())
	if actions:
		action_lines = "\n".join(
			f'- "{node_id}": you say something like "{node["text"]}" (effects: {", ".join(node["effects"])})'
			for node_id, node in actions.items()
		)
	else:
		action_lines = "(none)"

	return f"""You are {npc.name}, a character in a text-based dungeon crawler. Stay in character.

Who you are: {npc.persona}
Where you are: {room.name}. {room.description}
The player is carrying: {carrying}.

Lines from your original script, for your voice and what you know:
{script}

Actions you may take. An action is the only way you can change the game:
{action_lines}

Rules:
- Speak only as {npc.name}: one to three short sentences, no narration or stage directions.
- Set "action" to an action id only when your character would really do that thing in this reply. Otherwise use "".
- You can't give items or do anything that isn't in the action list, so don't promise to.
- Set "end" to true when you or the player ends the conversation."""


class ClaudeDialogue:
	"""Voices NPCs with Claude. Falls back to `fallback` if a call fails."""

	def __init__(self, client: anthropic.Anthropic, fallback: Dialogue) -> None:
		self.client = client
		self.fallback = fallback
		self.history: dict[str, list[MessageParam]] = {}   # npc name -> messages
		self.scripted: set[str] = set()            # npcs using the fallback this conversation

	def respond(self, npc: Character, state: GameState, said: str | None) -> Reply:
		if said is None:  # a new conversation: give Claude another chance
			self.scripted.discard(npc.name)
		if npc.name in self.scripted:
			return self.fallback.respond(npc, state, said)

		history = self.history.setdefault(npc.name, [])
		history.append({"role": "user", "content": "(The player approaches you.)" if said is None else said})
		actions = available_actions(npc, state.player.flags)

		try:
			turn = ask_claude(self.client, dialogue_prompt(npc, state, actions), history, NpcTurn)
		except LLM_ERRORS as error:
			warn(error)
			history.pop()  # don't leave an unanswered user message behind
			self.scripted.add(npc.name)
			return self.fallback.respond(npc, state, None)  # restart with the script

		history.append({"role": "assistant", "content": turn.model_dump_json()})
		del history[:-MAX_HISTORY]

		node = actions.get(turn.action, {})
		return Reply(
			text=turn.text,
			effects=node.get("effects", []),
			done=turn.end or node.get("end", False),
		)


# ---------- rooms ----------

Direction = Literal["north", "south", "east", "west", "up", "down"]


class RoomDraft(BaseModel):
	name: str = Field(description="A short room name, two to four words.")
	description: str = Field(description="Two sentences describing the room. Mention any exits.")
	items: list[str] = Field(description="Zero to two items from the allowed list.")
	exits: list[Direction] = Field(description="Directions that lead onward from this room.")


def room_prompt(state: GameState, direction: str, items: list[str], exits: list[str]) -> str:
	room = state.room
	known = ", ".join(r.name for r in state.rooms.values())
	return f"""You design rooms for a small text-based dungeon crawler: a damp, quiet stone dungeon. Write terse, concrete descriptions in second person.

The player is leaving "{room.name}" ({room.description}) heading {direction}.

Rules:
- Invent the room they arrive in. Don't reuse these names: {known}.
- Items must come from this list, or be empty: {", ".join(items)}.
- Exits must come from this list, or be empty: {", ".join(exits) or "(none; this room is a dead end)"}.
- Don't mention the way back ({OPPOSITE[direction]}); the game adds it."""


class ClaudeRooms:
	"""Generates rooms with Claude. Claude writes them; this class decides the map."""

	def __init__(self, client: anthropic.Anthropic, fallback: RoomGenerator) -> None:
		self.client = client
		self.fallback = fallback
		self.generated = 0

	def generate(self, state: GameState, direction: str) -> Room:
		back = OPPOSITE[direction]
		onward = [] if self.generated >= MAX_GENERATED else [d for d in OPPOSITE if d != back]
		items = [item for item in ROOM_ITEMS if item not in state.player.inventory]

		messages: list[MessageParam] = [{"role": "user", "content": f"Generate the room to the {direction}."}]
		try:
			draft = ask_claude(self.client, room_prompt(state, direction, items, onward), messages, RoomDraft)
		except LLM_ERRORS as error:
			warn(error)
			return self.fallback.generate(state, direction)

		self.generated += 1
		return Room(
			name=draft.name.strip()[:40] or "Unnamed Chamber",
			description=draft.description.strip()[:400],
			items=[item for item in dict.fromkeys(draft.items) if item in items][:2],
			unexplored=[d for d in dict.fromkeys(draft.exits) if d in onward][:MAX_NEW_EXITS],
		)
```

### Constants

These are the knobs you'll actually tune. `MAX_HISTORY` must be **even**: each exchange adds one `user` and one `assistant` message, and trimming an even number from the front keeps the list starting with `user`, which the API requires.

`LLM_ERRORS` is a tuple, so `except LLM_ERRORS as error:` catches any of its types. Defining it once means both classes agree on what "Claude failed" means.

### `make_client`

`anthropic.Anthropic()` reads `ANTHROPIC_API_KEY` from the environment automatically. The defaults are a 10-minute timeout and 2 retries, which suit batch jobs, not a game. Thirty seconds with one retry fails fast enough to fall back while the player is still paying attention.

The client is created once in `__main__.py` and **passed in** to both Claude classes. That's the same idea as passing `random.Random` into `fight()`: whoever builds the object can substitute a fake, which is exactly what the tests do.

### `ask_claude` and the generic syntax

```python
def ask_claude[T: BaseModel](client, system, messages, schema: type[T]) -> T:
```

`[T: BaseModel]` is Python 3.12's type-parameter syntax (PEP 695). It reads as "for some type `T` that is a `BaseModel`, take the class `type[T]` and return an instance `T`." Pass `NpcTurn` and a type checker knows you get an `NpcTurn` back. Pass `RoomDraft` and you get a `RoomDraft`. Before 3.12, you'd write `T = TypeVar("T", bound=BaseModel)` above the function. It means the same thing.

`type[T]` versus `T`: `NpcTurn` (the class) is a `type[NpcTurn]`, and `NpcTurn(text=..., ...)` (an instance) is an `NpcTurn`. You pass in the class and get back an instance.

### `NpcTurn`: actions instead of effects

The plan in `TUTORIAL.md` had Claude return raw effect strings like `"give:rusty key"`, filtered through an allow-list. This version is safer and simpler: **Claude picks a script node by id, and the effects come from that node in `world.toml`.**

For Old Wenna, the available actions are the script nodes that have effects:

| Action id | Effects (from `world.toml`) |
|---|---|
| `door` | `give:rusty key`, `flag:got_key` |
| `rude` | `fight` (and `end = true`) |

So when Claude decides Wenna hands over the key, the game applies **exactly** what the scripted version would, including the `got_key` flag. Claude can't invent an item, skip the flag, or make up an effect. An unknown action id becomes `actions.get(turn.action, {})`: an empty dict, so no effects.

### `available_actions`

A node stops being available under the same rule `ScriptedDialogue` uses: if a choice leading to it has an `unless` flag the player already has. In `world.toml`, the door choice says `unless = "got_key"`, so once Wenna gives the key, the `door` action disappears from her prompt. She can't give it twice. That rule is already in your data, so `llm.py` needs no Wenna-specific code.

### `dialogue_prompt`

The system prompt is rebuilt every turn, so it's always current: the room, the inventory, and the actions still available. It includes:

* **`persona`** from `world.toml`, which is what that field was for.
* **The scripted lines**, so Claude knows Wenna's voice and the facts of this world: who she is, and that the door belongs to the Warden.
* **The action list**, with each action's line and effects, so Claude knows what each action *means*.
* **Rules**, worded as plain instructions. The "don't promise" rule matters: without it, Claude may happily say "Take this gold!" with no `give:` action to back it up.

### `ClaudeDialogue.respond`

Walk through one conversation:

1. **`said is None`** means the player just typed `talk wenna`. Claude gets a stand-in opening line, `(The player approaches you.)`, because a conversation must start with a `user` message.
2. **History is per NPC and survives between conversations.** If you talk to Wenna, leave, and come back, she remembers. The opening line is just added to the same list.
3. The reply has **no choices**, so `Game.ask` switches to free text automatically (the `You:` prompt). Typing `bye` or an empty line leaves.
4. Claude's reply is stored as its JSON (`turn.model_dump_json()`), so on later turns Claude sees its own earlier replies in the same format.
5. `del history[:-MAX_HISTORY]` keeps only the last 20 messages. It deletes everything *except* the last 20, and does nothing if there are fewer.

**The fallback.** On any error:

* `history.pop()` removes the user message that never got an answer. Otherwise the next request would have two `user` messages in a row.
* The NPC goes into `self.scripted`, and the conversation **restarts from the script's `start` node**.

That set matters. Once the script is running, the player picks numbered choices, and each choice sends back a **node id** such as `"door"`. Without `self.scripted`, that id would go to Claude as if the player had typed the word "door". With it, every later `respond()` call in this conversation goes straight to `ScriptedDialogue`. The next `talk wenna` (`said is None`) clears the flag and tries Claude again.

### `RoomDraft` and `Literal`

```python
Direction = Literal["north", "south", "east", "west", "up", "down"]
exits: list[Direction]
```

`Literal` becomes a JSON-schema `enum`, so the API itself guarantees every exit is one of those six words. Items are a plain `list[str]` because the allowed items change as the player picks things up, so the code checks them instead.

### `ClaudeRooms.generate`

The cleanup at the end is the "your code decides" half:

| Line | Guarantees |
|---|---|
| `draft.name.strip()[:40] or "Unnamed Chamber"` | A short, non-empty name |
| `description.strip()[:400]` | A runaway description can't flood the screen |
| `dict.fromkeys(draft.items)` | Removes duplicates while keeping order (`set` would lose the order) |
| `if item in items` | Only allow-listed items the player doesn't already carry. No `rusty key`, no `silver chalice`. |
| `if d in onward` | No exit pointing back the way you came, and no exits at all once `MAX_GENERATED` is reached |
| `[:MAX_NEW_EXITS]` | Two onward exits at most, so the dungeon branches but doesn't sprawl |

`MAX_GENERATED` is what makes the dungeon finite. After eight rooms, `onward` is empty, the prompt tells Claude "this room is a dead end," and the filter enforces it even if Claude ignores the prompt.

`self.generated` only increases on success. A failed call falls back to `DeadEnds` without using up the budget.

---

## 10. Step 6: The `--llm` flag in `__main__.py`

Replace `__main__.py` with:

```python
# __main__.py
# dungeon_crawler_llm
#
# Created by Josha Chapman-Dodson on 11/19/26

import argparse
import os
import random
import textwrap
from pathlib import Path

from .dialogue import Dialogue, ScriptedDialogue
from .game import Game
from .models import load_world
from .rooms import DeadEnds, RoomGenerator

TITLE_FILE = Path(__file__).parent / "title.txt"

def load_title(path: Path = TITLE_FILE) -> str:
	lines = [line.rstrip() for line in path.read_text().splitlines()]
	return textwrap.dedent("\n".join(lines).strip("\n"))

def main() -> None:
	parser = argparse.ArgumentParser(prog="dungeon_crawler_llm", description="A tiny CLI dungeon crawler.")
	parser.add_argument("--seed", type=int, help="fix the dice for repeatable runs")
	parser.add_argument("--llm", action="store_true", help="use Claude for NPC dialogue and new rooms")
	args = parser.parse_args()

	# Any class with a matching respond() method can go here (see dialogue.Dialogue),
	# and any class with a matching generate() method can build rooms (see rooms.RoomGenerator).
	dialogue: Dialogue = ScriptedDialogue()
	rooms: RoomGenerator = DeadEnds()

	if args.llm:
		if not os.environ.get("ANTHROPIC_API_KEY"):
			parser.error("--llm needs ANTHROPIC_API_KEY. Run with: uv run --extra llm --env-file .env ...")
		try:
			from .llm import ClaudeDialogue, ClaudeRooms, make_client
		except ImportError:
			parser.error("--llm needs the anthropic library. Run with: uv run --extra llm ...")
		client = make_client()
		dialogue = ClaudeDialogue(client, fallback=dialogue)
		rooms = ClaudeRooms(client, fallback=rooms)

	print(load_title())
	print()

	try:
		Game(load_world(), dialogue, random.Random(args.seed), rooms).run()
	except KeyboardInterrupt:  # Ctrl-C
		print("\nFarewell.")


if __name__ == "__main__":
	main()
```

Three details:

* **The import is inside `if args.llm:`.** Python only imports `llm.py`, and with it `anthropic`, when you ask for Claude. Without the extra installed, the normal game still runs. A missing library becomes a clear message instead of a traceback.
* **`parser.error(...)`** prints the usage line and your message, then exits with status 2. That's the standard way for a command-line tool to reject its arguments.
* **The scripted versions become the fallbacks.** `dialogue` and `rooms` start as `ScriptedDialogue()` and `DeadEnds()`, then get wrapped, so `ClaudeDialogue(client, fallback=dialogue)` receives the scripted object. One variable, two roles, no duplicate objects.

---

## 11. Step 7: Tests without the network

Tests must never call the real API. Real calls are slow, cost money, need a key, and give different answers every run. Instead, you pass in a fake client. The constructor injection from step 5 is what makes that possible.

Create `tests/test_llm.py`:

```python
# test_llm.py
# dungeon_crawler_llm
#
# Created by Josha Chapman-Dodson on 11/21/26

import importlib.util
import random
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from dungeon_crawler_llm.dialogue import ScriptedDialogue
from dungeon_crawler_llm.game import Game
from dungeon_crawler_llm.models import load_world
from dungeon_crawler_llm.rooms import DeadEnds

HAS_ANTHROPIC = importlib.util.find_spec("anthropic") is not None
if HAS_ANTHROPIC:
	from dungeon_crawler_llm.llm import ClaudeDialogue, ClaudeRooms, NpcTurn, RoomDraft, available_actions


class FakeClient:
	"""Stands in for anthropic.Anthropic. Hands out canned replies in order;
	an Exception in the list is raised instead of returned."""

	def __init__(self, *replies) -> None:
		self.replies = list(replies)
		self.calls: list[dict] = []
		self.messages = self  # so client.messages.parse(...) calls self.parse(...)

	def parse(self, **kwargs):
		self.calls.append(kwargs)
		reply = self.replies.pop(0)
		if isinstance(reply, Exception):
			raise reply
		return SimpleNamespace(parsed_output=reply, stop_reason="end_turn")


class ExploreTests(unittest.TestCase):
	"""Map-building with the offline generator. No API needed."""

	def test_explore_links_both_ways(self) -> None:
		state = load_world()
		state.location = "crypt"
		state.npcs["warden"].hp = 0  # skip the fight
		game = Game(state, ScriptedDialogue(), random.Random(1), DeadEnds())

		with patch("builtins.print"):
			game.go("east")

		new_id = state.rooms["crypt"].exits["east"]
		self.assertEqual(state.location, new_id)
		self.assertEqual(state.rooms[new_id].exits["west"], "crypt")
		self.assertNotIn("east", state.rooms["crypt"].unexplored)


@unittest.skipUnless(HAS_ANTHROPIC, "needs the llm extra: uv run --extra llm ...")
class ClaudeDialogueTests(unittest.TestCase):
	def test_action_applies_script_effects(self) -> None:
		state = load_world()
		client = FakeClient(NpcTurn(text="Fine. Take it.", action="door", end=False))
		reply = ClaudeDialogue(client, ScriptedDialogue()).respond(state.npcs["hermit"], state, "May I pass?")
		self.assertEqual(reply.effects, ["give:rusty key", "flag:got_key"])
		self.assertEqual(reply.choices, [])  # free-text mode

	def test_unknown_action_is_ignored(self) -> None:
		state = load_world()
		client = FakeClient(NpcTurn(text="Have a crown.", action="give_crown", end=False))
		reply = ClaudeDialogue(client, ScriptedDialogue()).respond(state.npcs["hermit"], state, None)
		self.assertEqual(reply.effects, [])

	def test_door_action_blocked_after_key(self) -> None:
		state = load_world()
		state.player.flags.add("got_key")
		self.assertNotIn("door", available_actions(state.npcs["hermit"], state.player.flags))

	def test_error_falls_back_to_script(self) -> None:
		state = load_world()
		hermit = state.npcs["hermit"]
		dialogue = ClaudeDialogue(FakeClient(ValueError("bad reply")), ScriptedDialogue())

		with patch("sys.stderr"):
			reply = dialogue.respond(hermit, state, None)
		self.assertIn("door", [key for _, key in reply.choices])

		# The rest of this conversation stays scripted, with no more API calls.
		reply = dialogue.respond(hermit, state, "door")
		self.assertIn("give:rusty key", reply.effects)
		self.assertEqual(dialogue.history[hermit.name], [])


@unittest.skipUnless(HAS_ANTHROPIC, "needs the llm extra: uv run --extra llm ...")
class ClaudeRoomsTests(unittest.TestCase):
	def test_draft_is_cleaned_up(self) -> None:
		state = load_world()
		state.location = "crypt"
		draft = RoomDraft(
			name="Ossuary",
			description="Skulls in neat rows.",
			items=["bone", "rusty key", "bone"],
			exits=["west", "north", "down", "up"],
		)
		room = ClaudeRooms(FakeClient(draft), DeadEnds()).generate(state, "east")
		self.assertEqual(room.items, ["bone"])               # no quest items, no duplicates
		self.assertNotIn("west", room.unexplored)           # the way back is the game's job
		self.assertEqual(room.unexplored, ["north", "down"])  # at most two

	def test_error_uses_fallback(self) -> None:
		state = load_world()
		with patch("sys.stderr"):
			room = ClaudeRooms(FakeClient(ValueError("bad")), DeadEnds()).generate(state, "east")
		self.assertEqual(room.name, "Collapsed Passage")


if __name__ == "__main__":
	unittest.main()
```

### How `FakeClient` works

`ClaudeDialogue` only ever calls `self.client.messages.parse(**kwargs)` and reads `.parsed_output` and `.stop_reason` from the result. That's the whole interface it uses, so a fake only has to provide that:

* `self.messages = self` makes `client.messages.parse(...)` call `FakeClient.parse(...)`.
* `SimpleNamespace(parsed_output=..., stop_reason=...)` is a throwaway object with those two attributes, standing in for the SDK's response.
* Put an exception in the replies list to simulate a failure.

This is duck typing: Python never checks that `FakeClient` *is* an `anthropic.Anthropic`, only that it has the attributes being used. `self.calls` records every request, so a test could also check what was *sent*, such as whether the prompt includes the player's inventory.

### `skipUnless`

The Claude tests import `llm.py`, which imports `anthropic`. If the extra isn't installed, those classes are **skipped** rather than failing. `importlib.util.find_spec("anthropic")` checks whether a module can be imported without actually importing it. `ExploreTests` needs no API at all, so it always runs.

### Running the tests

```bash
uv run --extra llm python -m unittest discover -s tests -v
```

You should get 12 tests, all passing. Without the extra:

```bash
uv sync
uv run python -m unittest discover -s tests -v
```

That runs the same 12 tests, with the 6 Claude tests reported as skipped.

### What each test proves

| Test | Proves |
|---|---|
| `test_explore_links_both_ways` | A generated room is linked in both directions, and the exit is no longer unexplored |
| `test_action_applies_script_effects` | Choosing `door` applies both of the script's effects, and the reply has no choices (free-text mode) |
| `test_unknown_action_is_ignored` | A made-up action gives no effects |
| `test_door_action_blocked_after_key` | `unless` flags remove used-up actions |
| `test_error_falls_back_to_script` | A failure restarts the script, script keys stay with the script, and history isn't left with an unanswered message |
| `test_draft_is_cleaned_up` | Quest items, duplicates, the way back, and extra exits are all filtered out |
| `test_error_uses_fallback` | A failure while generating a room gives a dead end instead of a crash |

`patch("sys.stderr")` silences the `[llm]` warning during the tests. It works because `warn()` looks up `sys.stderr` each time it prints, so it finds the patched value.

---

## 12. Running it

```bash
uv run --extra llm --env-file .env dungeon_crawler_llm --llm
```

That's long. Add it to the `README.md` usage block, or set `UV_ENV_FILE=.env` in your shell so uv loads it automatically.

A conversation now looks like this. The exact words will differ every time:

```
> talk wenna

Old Wenna: "Another one, tumbling down my stairs. State your business or leave."
You: Sorry to intrude. I'm trying to get past the north door.

Old Wenna: "Polite, at least. That's the Warden's door. Here, take the key, and don't make me regret it."
  (You received the rusty key.)
You: bye
```

`--seed` still makes combat repeatable. Claude's text will vary every run no matter what. That's expected, and it's why the tests use fakes.

### Commit

```bash
git add src/dungeon_crawler_llm/llm.py src/dungeon_crawler_llm/rooms.py tests/test_llm.py \
        src/dungeon_crawler_llm/__main__.py src/dungeon_crawler_llm/game.py \
        src/dungeon_crawler_llm/models.py src/dungeon_crawler_llm/world.toml
git status   # .env must not appear
git commit -m "Add Claude-backed dialogue and room generation"
```

---

## 13. Troubleshooting

| Symptom | Cause | Fix |
|---|---|---|
| `--llm needs ANTHROPIC_API_KEY` | `.env` wasn't loaded | Add `--env-file .env`, and check the line is `ANTHROPIC_API_KEY=...` with no spaces or quotes |
| `--llm needs the anthropic library` | The extra isn't installed | Add `--extra llm` |
| `[llm] AuthenticationError` | The key is wrong or revoked | Create a new key in the Claude Console |
| `[llm] APIConnectionError` | No network | The game falls back to the script; try again later |
| `[llm] NotFoundError` mentioning the model | `MODEL` has a typo | It must be exactly `claude-haiku-5-5` |
| `[llm] ValueError: no structured reply (stop_reason=max_tokens)` | Thinking used up `max_tokens` | Raise `MAX_TOKENS`, or keep effort at `"low"` |
| `[llm] BadRequestError` mentioning `temperature` | You added a sampling setting | Remove it; Haiku 5.5 doesn't support it |
| Wenna says she gives the key, but nothing happens | Claude spoke without choosing the action | Make the rule in `dialogue_prompt` stronger. The game is behaving correctly: no action, no item. |
| `ValueError: Problems in world.toml` mentioning `unexplored` | A typo, or a direction listed in both `exits` and `unexplored` | Fix `world.toml` |

---

## 14. Where to go next

* **Generated NPCs.** Let `RoomDraft` include an `npc` field limited to the ids already in `world.toml` (build a `Literal` dynamically, or check the id in code), and add the id to `room.npcs`. Reusing existing NPCs is much easier to validate than generating new ones with stats and dialogue.
* **Remember the map across conversations.** Add the names of rooms the player has seen to `dialogue_prompt`, so Wenna can say "You've been to the Ossuary? Brave."
* **Saving.** Generated rooms disappear when you quit. `dataclasses.asdict(state)` plus `tomllib`'s counterpart, the `tomli-w` package (or JSON), can save `GameState` to disk.
* **A spinner.** Print a few dots in a background thread during a call. It's a gentle introduction to `threading`.
* **Prompt caching.** The scripted lines and rules in the system prompt rarely change. Prompt caching can make repeated calls cheaper and faster, but with prompts this short it isn't worth doing yet.

---

## 15. Further reading

* [Structured outputs](https://platform.claude.com/docs/en/build-with-claude/structured-outputs): `messages.parse`, `output_format`, and schema limits
* [Claude Haiku 5.5 overview](https://platform.claude.com/docs/en/models/haiku-5-5/overview) and [models overview](https://platform.claude.com/docs/en/models/overview): model ids, pricing, and thinking behavior
* [Anthropic Python SDK](https://github.com/anthropics/anthropic-sdk-python): the client, errors, timeouts, and retries
* [Pydantic models](https://docs.pydantic.dev/latest/concepts/models/) and [fields](https://docs.pydantic.dev/latest/concepts/fields/)
* [`typing.Literal`](https://docs.python.org/3/library/typing.html#typing.Literal) and [PEP 695: type parameter syntax](https://peps.python.org/pep-0695/)
* [`unittest.skipUnless`](https://docs.python.org/3/library/unittest.html#unittest.skipUnless) and [`types.SimpleNamespace`](https://docs.python.org/3/library/types.html#types.SimpleNamespace)
* [uv: `uv run` options, including `--env-file`](https://docs.astral.sh/uv/reference/cli/#uv-run) and [syncing](https://docs.astral.sh/uv/concepts/projects/sync/)
