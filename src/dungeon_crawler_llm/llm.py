# llm.py
# dungeon_crawler_llm
#
# Created by Josha Chapman-Dodson on 11/22/26
#
# Developed with help from Claude Sonnet and Claude Opus (Anthropic).

import sys
import threading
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
MAX_GENERATED = 12       # rooms Claude may create in one run, including prefetched ones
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
		self.lock = threading.Lock()  # generate() may run on several threads at once
	
	def prefetch(self, state: GameState) -> None:
		pass  # PrefetchRooms does this
	
	def generate(self, state: GameState, direction: str) -> Room:
		back = OPPOSITE[direction]
		with self.lock:
			out_of_rooms = self.generated >= MAX_GENERATED
		onward = [] if out_of_rooms else [d for d in OPPOSITE if d != back]
		items = [item for item in ROOM_ITEMS if item not in state.player.inventory]
	
		messages: list[MessageParam] = [{"role": "user", "content": f"Generate the room to the {direction}."}]
		try:
			draft = ask_claude(self.client, room_prompt(state, direction, items, onward), messages, RoomDraft)
		except LLM_ERRORS as error:
			warn(error)
			return self.fallback.generate(state, direction)
	
		with self.lock:
			self.generated += 1
		return Room(
			name=draft.name.strip()[:40] or "Unnamed Chamber",
			description=draft.description.strip()[:400],
			items=[item for item in dict.fromkeys(draft.items) if item in items][:2],
			unexplored=[d for d in dict.fromkeys(draft.exits) if d in onward][:MAX_NEW_EXITS],
		)