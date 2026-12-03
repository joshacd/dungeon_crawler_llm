# test_combat.py
# dungeon_crawler_llm
#
# Created by Josha Chapman-Dodson on 11/23/26
#
# Developed with help from Claude Sonnet and Claude Opus (Anthropic).

import random
import unittest
from unittest.mock import patch

from dungeon_crawler_llm.combat import attack_power, cast, fight, roll_damage, strike, tick
from dungeon_crawler_llm.dialogue import ScriptedDialogue
from dungeon_crawler_llm.game import Game
from dungeon_crawler_llm.models import Character, Room, check_world, load_world, make_player


class AlwaysRoll(random.Random):
	"""random() always returns 0.0, so every chance succeeds."""

	def random(self) -> float:
		return 0.0


class ClassTests(unittest.TestCase):
	def test_player_class_sets_stats_and_weapon(self) -> None:
		state = load_world()
		player = make_player(state.catalog.classes["warrior"])
		self.assertEqual((player.hp, player.max_hp, player.armor), (40, 40, 2))
		self.assertEqual(player.weapon, "iron sword")
		self.assertIn("iron sword", player.inventory)

	def test_npc_class_fills_gaps_but_toml_wins(self) -> None:
		warden = load_world().npcs["warden"]
		self.assertEqual(warden.cls, "warrior")
		self.assertEqual(warden.armor, 2)               # from the class
		self.assertEqual(warden.hp, 18)                 # written in world.toml
		self.assertEqual(warden.weapon, "rusted halberd")

	def test_unknown_weapon_is_reported(self) -> None:
		npcs = {"x": Character("X", 5, 1, weapon="laser")}
		with self.assertRaises(ValueError):
			check_world({"a": Room("A", "A room.")}, npcs)


class DamageTests(unittest.TestCase):
	def test_armor_never_reduces_below_one(self) -> None:
		self.assertEqual(roll_damage(5, random.Random(1), armor=100), 1)

	def test_weapon_adds_to_attack(self) -> None:
		state = load_world()
		state.player = make_player(state.catalog.classes["warrior"])
		self.assertEqual(attack_power(state.player, state), 5 + 3)

	def test_spell_costs_mp_and_inflicts(self) -> None:
		state = load_world()
		state.player = make_player(state.catalog.classes["mage"])
		rat = Character("Rat", 20, 1, armor=50)
		with patch("builtins.print"):
			cast(state.player, rat, state.catalog.spells["firebolt"], state, AlwaysRoll(1))
		self.assertEqual(state.player.mp, 14 - 4)
		self.assertLess(rat.hp, 20)                     # armor 50 didn't matter
		self.assertIn("burn", rat.statuses)

	def test_heal_caps_at_max_and_cures(self) -> None:
		state = load_world()
		player = state.player = make_player(state.catalog.classes["mage"])
		player.hp = 20
		player.statuses["poison"] = 3
		with patch("builtins.print"):
			cast(player, player, state.catalog.spells["mend"], state, random.Random(1))
		self.assertEqual(player.hp, player.max_hp)
		self.assertEqual(player.statuses, {})


class StatusTests(unittest.TestCase):
	def test_poison_ticks_then_wears_off(self) -> None:
		state = load_world()
		state.player.statuses["poison"] = 2
		with patch("builtins.print"):
			tick(state.player, state)
			tick(state.player, state)
		self.assertEqual(state.player.hp, 30 - 4)
		self.assertEqual(state.player.statuses, {})

	def test_stun_skips_one_turn(self) -> None:
		state = load_world()
		state.player.statuses["stun"] = 1
		with patch("builtins.print"):
			self.assertTrue(tick(state.player, state))
			self.assertFalse(tick(state.player, state))

	def test_monster_bite_can_poison(self) -> None:
		state = load_world()
		spider = state.catalog.monsters["spider"]
		with patch("builtins.print"):
			strike(spider, state.player, state, AlwaysRoll(1))
		self.assertIn("poison", state.player.statuses)

	def test_fight_with_statuses_ends(self) -> None:
		state = load_world()
		state.player = make_player(state.catalog.classes["rogue"])
		ghoul = state.catalog.monsters["ghoul"]
		with patch("builtins.input", return_value="a"), patch("builtins.print"):
			fight(state, ghoul, random.Random(3))
		self.assertTrue(not ghoul.alive or not state.player.alive)


class EncounterTests(unittest.TestCase):
	def test_encounter_spawns_a_fresh_copy(self) -> None:
		state = load_world()
		room = state.room
		room.danger = 1.0
		room.encounters = ["spider"]
		game = Game(state, ScriptedDialogue(), random.Random(1))

		with patch("builtins.print"):
			game.encounter()
		spawned = [state.npcs[n] for n in room.npcs if n.startswith("spider#")]
		self.assertEqual(len(spawned), 1)
		self.assertTrue(spawned[0].hostile)

		spawned[0].hp = 0
		self.assertEqual(state.catalog.monsters["spider"].hp, 9)  # the template is untouched

	def test_safe_room_has_no_encounters(self) -> None:
		state = load_world()
		game = Game(state, ScriptedDialogue(), random.Random(1))
		with patch("builtins.print"):
			game.encounter()
		self.assertEqual(state.room.npcs, [])


class EquipTests(unittest.TestCase):
	def test_equip_only_carried_weapons(self) -> None:
		state = load_world()
		game = Game(state, ScriptedDialogue(), random.Random(1))
		with patch("builtins.print"):
			game.equip("bone club")                     # not carried
			self.assertEqual(state.player.weapon, "")
			state.player.inventory.append("bone club")
			game.equip("bone club")
		self.assertEqual(state.player.weapon, "bone club")


if __name__ == "__main__":
	unittest.main()