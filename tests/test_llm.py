# test_llm.py
# dungeon_crawler_llm
#
# Created by Josha Chapman-Dodson on 11/21/26
#
# Developed with help from Claude Sonnet and Claude Opus (Anthropic).

import importlib.util
import random
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from dungeon_crawler_llm.dialogue import ScriptedDialogue
from dungeon_crawler_llm.game import Game
from dungeon_crawler_llm.models import Room, load_world
from dungeon_crawler_llm.rooms import DeadEnds, PrefetchRooms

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
		state.catalog.monsters.clear()  # no random encounters
		game = Game(state, ScriptedDialogue(), random.Random(1), DeadEnds())

		with patch("builtins.print"):
			game.go("east")

		new_id = state.rooms["crypt"].exits["east"]
		self.assertEqual(state.location, new_id)
		self.assertEqual(state.rooms[new_id].exits["west"], "crypt")
		self.assertNotIn("east", state.rooms["crypt"].unexplored)


class CountingRooms:
	"""A generator that records every room it's asked for."""

	def __init__(self) -> None:
		self.calls: list[tuple[str, str]] = []

	def generate(self, state, direction: str) -> Room:
		self.calls.append((state.location, direction))
		return Room(name=f"Room {direction}", description="A test room.")

	def prefetch(self, state) -> None:
		pass


class PrefetchTests(unittest.TestCase):
	"""Background room generation. No API needed."""

	def test_look_prefetches_and_go_uses_it(self) -> None:
		state = load_world()
		state.location = "crypt"
		state.npcs["warden"].hp = 0
		state.catalog.monsters.clear()  # no random encounters
		inner = CountingRooms()
		rooms = PrefetchRooms(inner)
		game = Game(state, ScriptedDialogue(), random.Random(1), rooms)

		with patch("builtins.print"):
			game.look()                                   # starts east and down
			for future in list(rooms.pending.values()):
				future.result()                           # wait for the workers
			game.go("east")
		rooms.close()

		self.assertEqual(sorted(inner.calls), [("crypt", "down"), ("crypt", "east")])  # no third call
		self.assertEqual(state.room.name, "Room east")
		self.assertIn(("crypt", "down"), rooms.pending)  # still waiting if you come back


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