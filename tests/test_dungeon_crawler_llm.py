# test_dungeon_crawler_llm.py
# dungeon_crawler_llm
#
# Created by Josha Chapman-Dodson on 11/19/26
#
# Developed with help from Claude Sonnet and Claude Opus (Anthropic).

import random
import unittest
from unittest.mock import patch

from dungeon_crawler_llm.combat import fight
from dungeon_crawler_llm.dialogue import ScriptedDialogue
from dungeon_crawler_llm.models import Room, check_world, load_world


class WorldTests(unittest.TestCase):
	def test_world_loads(self) -> None:
		state = load_world()
		self.assertEqual(state.location, "gate")
		self.assertIn("hermit", state.npcs)

	def test_bad_exit_is_reported(self) -> None:
		rooms = {"gate": Room("Gate", "A gate.", exits={"north": "nowhere"})}
		with self.assertRaises(ValueError):
			check_world(rooms, {})


class ScriptedDialogueTests(unittest.TestCase):
	def test_door_choice_hidden_after_key(self) -> None:
		state = load_world()
		hermit = state.npcs["hermit"]
		dialogue = ScriptedDialogue()

		before = dialogue.respond(hermit, state, None)
		self.assertIn("door", [key for _, key in before.choices])

		state.player.flags.add("got_key")
		after = dialogue.respond(hermit, state, None)
		self.assertNotIn("door", [key for _, key in after.choices])

	def test_door_node_gives_key(self) -> None:
		state = load_world()
		reply = ScriptedDialogue().respond(state.npcs["hermit"], state, "door")
		self.assertIn("give:rusty key", reply.effects)


class CombatTests(unittest.TestCase):
	def test_same_seed_same_result(self) -> None:
		results = []
		for _ in range(2):
			state = load_world()
			warden = state.npcs["warden"]
			with patch("builtins.input", return_value="a"), patch("builtins.print"):
				fight(state, warden, random.Random(1))
			results.append((state.player.hp, warden.hp))
		self.assertEqual(results[0], results[1])


if __name__ == "__main__":
	unittest.main()
