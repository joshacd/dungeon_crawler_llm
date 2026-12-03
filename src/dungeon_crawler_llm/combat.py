# combat.py
# dungeon_crawler_llm
#
# Created by Josha Chapman-Dodson on 11/19/26
#
# Developed with help from Claude Sonnet and Claude Opus (Anthropic).

import random

from .models import Character, GameState, Player, Spell

type Fighter = Player | Character


# ---------- wording ----------

def who(fighter: Fighter) -> str:
	"""The subject of a sentence: 'You' or the NPC's name."""
	return "You" if isinstance(fighter, Player) else fighter.name


def whom(fighter: Fighter) -> str:
	"""The object of a sentence: 'you' or the NPC's name."""
	return "you" if isinstance(fighter, Player) else fighter.name


def verb(fighter: Fighter, word: str) -> str:
	"""'You hit' but 'Giant Rat hits'."""
	return word if isinstance(fighter, Player) else word + "s"


def be(fighter: Fighter) -> str:
	return "are" if isinstance(fighter, Player) else "is"


def say(npc: Character, event: str) -> None:
	if line := npc.barks.get(event):
		print(f'{npc.name}: "{line}"')


# ---------- numbers ----------

def roll_damage(attack: int, rng: random.Random, armor: int = 0) -> int:
	"""Attack plus or minus 2, minus armor. Never below 1, so armor can't make anyone untouchable."""
	return max(1, attack + rng.randint(-2, 2) - armor)


def attack_power(fighter: Fighter, state: GameState) -> int:
	weapon = state.catalog.weapons.get(fighter.weapon)
	return fighter.attack + (weapon.damage if weapon else 0)


# ---------- statuses ----------

def inflict(target: Fighter, status_id: str, chance: float, state: GameState, rng: random.Random) -> None:
	"""Maybe give `target` a status. Getting it again resets the timer; it doesn't stack."""
	if not status_id or not target.alive or rng.random() >= chance:
		return
	status = state.catalog.statuses[status_id]
	target.statuses[status_id] = max(target.statuses.get(status_id, 0), status.turns)
	print(f"{who(target)} {be(target)} {status.name}!")


def tick(fighter: Fighter, state: GameState) -> bool:
	"""Apply each status once and count it down. Returns True if the fighter is stunned."""
	stunned = False
	for status_id in list(fighter.statuses):  # a copy, because we delete while looping
		status = state.catalog.statuses[status_id]
		if status.damage:
			fighter.hp -= status.damage
			print(f"{who(fighter)} {verb(fighter, 'lose')} {status.damage} HP ({status.name}).")
		stunned = stunned or status.stun
		fighter.statuses[status_id] -= 1
		if fighter.statuses[status_id] <= 0:
			del fighter.statuses[status_id]
			if not status.stun:  # "can't act this turn" already says it
				print(f"{who(fighter)} {be(fighter)} no longer {status.name}.")
	return stunned


# ---------- actions ----------

def strike(attacker: Fighter, defender: Fighter, state: GameState, rng: random.Random) -> None:
	"""A weapon (or claw) attack. Armor reduces it."""
	damage = roll_damage(attack_power(attacker, state), rng, defender.armor)
	defender.hp -= damage
	print(f"{who(attacker)} {verb(attacker, 'hit')} {whom(defender)} for {damage}.")
	if weapon := state.catalog.weapons.get(attacker.weapon):
		inflict(defender, weapon.inflicts, weapon.chance, state, rng)
	if isinstance(attacker, Character):  # a monster's own bite or claws
		inflict(defender, attacker.inflicts, attacker.chance, state, rng)


def cast(caster: Fighter, target: Fighter, spell: Spell, state: GameState, rng: random.Random) -> None:
	"""Spells cost MP and ignore armor. A healing spell targets the caster."""
	caster.mp -= spell.cost
	print(f"{who(caster)} {verb(caster, 'cast')} {spell.name}!")
	if spell.heal:
		caster.hp = min(caster.max_hp, caster.hp + spell.heal)
		print(f"{who(caster)} {verb(caster, 'heal')} to {caster.hp} HP.")
		if spell.cure and caster.statuses:
			caster.statuses.clear()
			print(f"{who(caster)} {be(caster)} cured.")
		return
	damage = max(1, spell.damage + rng.randint(-1, 1))
	target.hp -= damage
	print(f"It hits {whom(target)} for {damage}.")
	inflict(target, spell.inflicts, spell.chance, state, rng)


def choose_spell(player: Player, state: GameState) -> Spell | None:
	"""Show the player's spells and return the one picked, or None to go back."""
	spells = [state.catalog.spells[spell_id] for spell_id in player.spells]
	for number, spell in enumerate(spells, 1):
		print(f"  {number}. {spell.name} ({spell.cost} MP)")
	pick = input(f"Cast which? (MP {player.mp}, Enter to go back) ").strip()
	if not (pick.isdigit() and 1 <= int(pick) <= len(spells)):
		return None
	spell = spells[int(pick) - 1]
	if spell.cost > player.mp:
		print("Not enough MP.")
		return None
	return spell


def player_turn(state: GameState, enemy: Character, rng: random.Random) -> bool:
	"""Ask until the player does something. Returns True if they escaped."""
	player = state.player
	prompt = "(a)ttack, (c)ast or (f)lee? " if player.spells else "(a)ttack or (f)lee? "
	while True:
		match input(prompt).strip().lower():
			case "a":
				strike(player, enemy, state, rng)
				return False
			case "c" if player.spells:
				if spell := choose_spell(player, state):
					cast(player, enemy, spell, state, rng)
					return False
			case "f":
				if rng.random() < 0.5:
					print("You get away!")
					return True
				print("You can't get away!")
				return False
			case _:
				print("Type " + ("a, c or f." if player.spells else "a or f."))


def enemy_turn(enemy: Character, state: GameState, rng: random.Random) -> None:
	"""NPCs with spells cast one 40% of the time, if they can afford it.
	They only heal when they're below half HP."""
	spells = [state.catalog.spells[spell_id] for spell_id in enemy.spells]
	usable = [
		s for s in spells
		if s.cost <= enemy.mp and (s.damage or (s.heal and enemy.hp < enemy.max_hp // 2))
	]
	if usable and rng.random() < 0.4:
		cast(enemy, state.player, rng.choice(usable), state, rng)
	else:
		strike(enemy, state.player, state, rng)


def status_line(fighter: Fighter, state: GameState) -> str:
	parts = [f"{who(fighter)} {fighter.hp}/{fighter.max_hp} HP"]
	if fighter.max_mp:
		parts.append(f"{fighter.mp} MP")
	parts += [state.catalog.statuses[s].name for s in fighter.statuses]
	return "[" + ", ".join(parts) + "]"


# ---------- the fight ----------

def fight(state: GameState, enemy: Character, rng: random.Random) -> bool:
	"""Run a fight. Returns True if the player won, False if they fled or died."""
	player = state.player
	say(enemy, "encounter")

	while player.alive and enemy.alive:
		print(f"{status_line(player, state)}  {status_line(enemy, state)}")

		# The player's turn: statuses first, then an action.
		if tick(player, state):
			print("You can't act this turn.")
		elif player.alive:
			before = enemy.hp
			if player_turn(state, enemy, rng):
				return False
			if enemy.alive and enemy.hp < before:
				say(enemy, "hurt")
		if not (player.alive and enemy.alive):
			break

		# The enemy's turn.
		if tick(enemy, state):
			print(f"{enemy.name} can't act this turn.")
		elif enemy.alive:
			enemy_turn(enemy, state, rng)

	if enemy.alive:
		return False
	say(enemy, "defeat")
	print(f"{enemy.name} falls.")
	if player.mp < player.max_mp:
		player.mp = player.max_mp
		print("You catch your breath. (MP restored.)")
	return True