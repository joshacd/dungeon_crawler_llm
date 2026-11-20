# combat.py
# dungeon_crawler_llm
#
# Created by Josha Chapman-Dodson on 11/19/26

import random

from .models import Character, Player


def roll_damage(attack: int, rng: random.Random) -> int:
	return max(1, attack + rng.randint(-2, 2))


def say(npc: Character, event: str) -> None:
	if line := npc.barks.get(event):
		print(f'{npc.name}: "{line}"')


def fight(player: Player, enemy: Character, rng: random.Random) -> bool:
	"""Run a fight. Returns True if the player won, False if they fled or died."""
	say(enemy, "encounter")

	while player.alive and enemy.alive:
		print(f"[You {player.hp} HP]  [{enemy.name} {enemy.hp} HP]")
		action = input("(a)ttack or (f)lee? ").strip().lower()

		if action == "f":
			if rng.random() < 0.5:
				print("You get away!")
				return False
			print("You can't get away!")
		elif action == "a":
			damage = roll_damage(player.attack, rng)
			enemy.hp -= damage
			print(f"You hit {enemy.name} for {damage}.")
			if not enemy.alive:
				break
			say(enemy, "hurt")
		else:
			print("Type a or f.")
			continue

		damage = roll_damage(enemy.attack, rng)
		player.hp -= damage
		print(f"{enemy.name} hits you for {damage}.")

	if enemy.alive:
		return False
	say(enemy, "defeat")
	print(f"{enemy.name} falls.")
	return True
