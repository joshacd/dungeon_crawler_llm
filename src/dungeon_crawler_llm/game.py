# game.py
# dungeon_crawler_llm
#
# Created by Josha Chapman-Dodson on 11/19/26
#
# Developed with help from Claude Sonnet and Claude Opus (Anthropic).

import copy
import random
import textwrap

from .combat import fight, tick
from .dialogue import Dialogue, Reply
from .models import OPPOSITE, Character, GameState
from .rooms import DeadEnds, RoomGenerator

HELP = """Commands:
  look (l)              describe the room
  go <direction>        move (shortcuts: n, s, e, w, u, d)
  take <item>           pick something up
  equip <weapon>        wield a weapon you're carrying
  inventory (i)         show your stats and what you carry
  talk <name>           speak with someone
  attack <name>         start a fight
  help                  show this list
  quit                  leave the game

During a conversation, start a line with / to use look, inventory, take, equip, or help
  (for example /i or /take torch)."""

SHORTCUTS = {
	"n": "go north", "s": "go south", "e": "go east", "w": "go west",
	"u": "go up", "d": "go down",
	"north": "go north", "south": "go south", "east": "go east", "west": "go west",
	"up": "go up", "down": "go down",
	"l": "look", "i": "inventory",
}

CHAT_COMMANDS = {"look", "inventory", "take", "equip", "help"}

ENCOUNTER_CHANCE = 0.35  # danger of a generated room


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

	def run(self) -> None:
		print("You descend into the dark. Type 'help' for commands.")
		self.look()
		while self.state.player.alive:
			try:
				line = input("\n> ")
			except EOFError:  # Ctrl-D
				break
			verb, arg = self.parse(line)
			if verb == "quit":
				break
			self.command(verb, arg)

		if not self.state.player.alive:
			print("\nYou have died. The dungeon keeps you.")
		print("Farewell.")

	def parse(self, line: str) -> tuple[str, str]:
		"""Turn raw input into (verb, arg), expanding shortcuts."""
		line = line.strip().lower()
		line = SHORTCUTS.get(line, line)
		verb, _, arg = line.partition(" ")
		return verb, arg

	def command(self, verb: str, arg: str) -> None:
		match verb:
			case "look":
				self.look()
			case "go":
				self.go(arg)
			case "take":
				self.take(arg)
			case "equip":
				self.equip(arg)
			case "inventory":
				self.inventory()
			case "talk":
				self.talk(arg)
			case "attack":
				self.attack(arg)
			case "help":
				print(HELP)
			case "":
				pass
			case _:
				print("You can't do that. Type 'help'.")

	# ---------- commands ----------

	def look(self) -> None:
		room = self.state.room
		print(f"\n== {room.name} ==")
		print(textwrap.fill(room.description, 80))
		if room.items:
			print("You see: " + ", ".join(room.items))
		if npcs := self.state.npcs_here():
			print("Here: " + ", ".join(npc.name for npc in npcs))
		print("Exits: " + ", ".join([*room.exits, *room.unexplored]))
		self.rooms.prefetch(self.state)

	def go(self, direction: str) -> None:
		room = self.state.room
		if direction in room.unexplored:
			self.explore(direction)
		if direction not in room.exits:
			print("You can't go that way.")
			return

		key = room.locked.get(direction)
		if key:
			if key not in self.state.player.inventory:
				print("It's locked.")
				return
			print(f"You unlock it with the {key}.")
			del room.locked[direction]

		self.state.previous = self.state.location
		self.state.location = room.exits[direction]
		tick(self.state.player, self.state)  # poison keeps working while you walk
		if not self.state.player.alive:
			return
		self.look()
		self.encounter()
		for npc in self.state.npcs_here():
			if npc.hostile:
				self.start_fight(npc)
				break

	def take(self, item: str) -> None:
		room = self.state.room
		if item not in room.items:
			print("You don't see that here.")
			return
		room.items.remove(item)
		self.state.player.inventory.append(item)
		print(f"You take the {item}.")

	def equip(self, name: str) -> None:
		player = self.state.player
		weapon = self.state.catalog.weapons.get(name)
		if name not in player.inventory:
			print("You aren't carrying that.")
		elif weapon is None:
			print("That isn't a weapon.")
		else:
			player.weapon = name
			print(f"You ready the {name} (+{weapon.damage} damage).")

	def inventory(self) -> None:
		player = self.state.player
		catalog = self.state.catalog
		stats = f"{player.cls}: HP {player.hp}/{player.max_hp}, armor {player.armor}"
		if player.max_mp:
			stats += f", MP {player.mp}/{player.max_mp}"
		print(stats + ".")
		if weapon := catalog.weapons.get(player.weapon):
			print(f"Wielding: {weapon.name} (+{weapon.damage} damage).")
		if player.spells:
			spells = [catalog.spells[spell_id] for spell_id in player.spells]
			print("Spells: " + ", ".join(f"{s.name} ({s.cost} MP)" for s in spells) + ".")
		if player.statuses:
			print("Status: " + ", ".join(
				f"{catalog.statuses[status_id].name} ({turns} left)" for status_id, turns in player.statuses.items()
			) + ".")
		print(f"Carrying: {', '.join(player.inventory) or 'nothing'}.")

	def talk(self, name: str) -> None:
		npc = self.find(name)
		if npc is None:
			print("No one by that name here.")
			return
		if npc.hostile:
			print(f"{npc.name} is in no mood to talk.")
			return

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
		else:
			self.look()

	def attack(self, name: str) -> None:
		npc = self.find(name)
		if npc is None:
			print("No one by that name here.")
			return
		self.start_fight(npc)

	# ---------- helpers ----------

	def find(self, name: str) -> Character | None:
		here = self.state.npcs_here()
		if not name and len(here) == 1:
			return here[0]
		for npc in here:
			if name and name in npc.name.lower():
				return npc
		return None

	def ask(self, reply: Reply) -> str | None:
		"""Get the player's response. Returns None if they leave the conversation.
		A line starting with / runs a command without leaving."""
		if reply.choices:
			self.show_choices(reply)
		while True:
			text = input("Choose a number (q to leave): " if reply.choices else "You: ").strip()

			if text.startswith("/"):
				self.chat_command(text[1:])
				if reply.choices:
					self.show_choices(reply)  # the command's output pushed them off screen
				continue

			if not reply.choices:  # free text (Claude)
				return None if text.lower() in {"", "bye"} else text

			pick = text.lower()
			if pick == "q":
				return None
			if pick.isdigit() and 1 <= int(pick) <= len(reply.choices):
				return reply.choices[int(pick) - 1][1]
			print(f"Enter 1-{len(reply.choices)}.")

	def show_choices(self, reply: Reply) -> None:
		for number, (label, _) in enumerate(reply.choices, 1):
			print(f"  {number}. {label}")

	def chat_command(self, line: str) -> None:
		"""Run a command typed mid-conversation, if it's one that's allowed."""
		verb, arg = self.parse(line)
		if verb in CHAT_COMMANDS:
			self.command(verb, arg)
		else:
			print("You can't do that mid-conversation. Say 'bye' first.")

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
		if not new_room.encounters:  # generated rooms are dangerous unless they say otherwise
			new_room.encounters = list(self.state.catalog.monsters)
			new_room.danger = ENCOUNTER_CHANCE

	def encounter(self) -> None:
		"""Maybe a wandering monster finds you. Rooms opt in with `danger` and `encounters`."""
		room = self.state.room
		if not room.encounters or self.rng.random() >= room.danger:
			return
		monster_id = self.rng.choice(room.encounters)
		monster = copy.deepcopy(self.state.catalog.monsters[monster_id])
		npc_id = f"{monster_id}#{len(self.state.npcs)}"  # unique, and can't clash with a bare TOML key
		self.state.npcs[npc_id] = monster
		room.npcs.append(npc_id)
		print(f"\n{monster.name} emerges from the dark!")

	def start_fight(self, npc: Character) -> None:
		npc.hostile = True
		print(f"\n-- {npc.name} attacks! --")
		if fight(self.state, npc, self.rng):
			drops = [item for item in npc.drops if item not in self.state.player.inventory]
			self.state.room.items.extend(drops)
			if drops:
				print("Something clatters to the floor.")
			self.look()
		elif self.state.player.alive and self.state.previous:
			self.state.location = self.state.previous
			self.look()


def choose_class(state: GameState) -> str:
	"""Ask which class to play. Returns a class id from world.toml."""
	ids = list(state.catalog.classes)
	print("Choose your class:")
	for number, class_id in enumerate(ids, 1):
		c = state.catalog.classes[class_id]
		print(f"  {number}. {c.name:<8} HP {c.hp:>2}  armor {c.armor}  MP {c.mp:>2}   {c.description}")
	while True:
		pick = input("> ").strip().lower()
		if pick.isdigit() and 1 <= int(pick) <= len(ids):
			return ids[int(pick) - 1]
		if pick in ids:
			return pick
		print(f"Enter 1-{len(ids)}.")