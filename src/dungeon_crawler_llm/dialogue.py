# dialogue.py
# dungeon_crawler_llm
#
# Created by Josha Chapman-Dodson on 11/19/26
#
# Developed with help from Claude Sonnet and Claude Opus (Anthropic).

from dataclasses import dataclass, field
from typing import Protocol

from .models import Character, GameState

END = "END"


@dataclass
class Reply:
	"""One thing an NPC says, plus what the player can do next."""
	text: str
	choices: list[tuple[str, str]] = field(default_factory=list)  # (label shown, key sent back)
	effects: list[str] = field(default_factory=list)              # e.g. "give:rusty key"
	done: bool = False


class Dialogue(Protocol):
	"""Anything that can voice an NPC. The game only ever talks to this."""

	def respond(self, npc: Character, state: GameState, said: str | None) -> Reply:
		"""said is None when the conversation opens; otherwise it's the key
		of the choice the player picked, or free text if there were no choices."""
		...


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
			text=node["text"],
			choices=choices,
			effects=node.get("effects", []),
			done=node.get("end", False) or not choices,
		)
