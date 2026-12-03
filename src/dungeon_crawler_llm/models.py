# models.py
# dungeon_crawler_llm
#
# Created by Josha Chapman-Dodson on 11/19/26
#
# Developed with help from Claude Sonnet and Claude Opus (Anthropic).

import tomllib
from dataclasses import dataclass, field
from pathlib import Path

WORLD_FILE = Path(__file__).parent / "world.toml"

OPPOSITE = {
	"north": "south", "south": "north",
	"east": "west", "west": "east",
	"up": "down", "down": "up",
}


# ---------- rules (loaded once, never change during a game) ----------

@dataclass
class Status:
	"""A lingering effect such as poison. Ticks once per combat round and once per move."""
	name: str                 # an adjective: "You are {name}!"
	turns: int = 3            # how many ticks it lasts
	damage: int = 0           # HP lost each tick
	stun: bool = False        # lose your turn while it lasts


@dataclass
class Weapon:
	name: str
	damage: int               # added to the wielder's attack
	inflicts: str = ""        # status id a hit may cause
	chance: float = 0.0       # 0.0 to 1.0


@dataclass
class Spell:
	name: str
	cost: int                 # MP
	damage: int = 0           # ignores armor
	heal: int = 0             # heals the caster instead of hurting the target
	cure: bool = False        # a healing spell that also removes statuses
	inflicts: str = ""
	chance: float = 0.0


@dataclass
class CharClass:
	"""A stat template, used by the player and optionally by NPCs."""
	name: str
	hp: int
	attack: int
	armor: int = 0
	mp: int = 0
	weapon: str = ""
	spells: list[str] = field(default_factory=list)
	description: str = ""


# ---------- the world ----------

@dataclass
class Room:
	name: str
	description: str
	exits: dict[str, str] = field(default_factory=dict)   # direction -> room id
	locked: dict[str, str] = field(default_factory=dict)  # direction -> item needed
	items: list[str] = field(default_factory=list)
	npcs: list[str] = field(default_factory=list)         # npc ids
	unexplored: list[str] = field(default_factory=list)   # directions not generated yet
	danger: float = 0.0                                   # chance of a random encounter on entry
	encounters: list[str] = field(default_factory=list)   # monster ids that can appear here


@dataclass
class Character:
	name: str
	hp: int
	attack: int
	hostile: bool = False
	persona: str = ""                                     # used by ClaudeDialogue
	dialogue: dict = field(default_factory=dict)          # node id -> node (raw TOML)
	barks: dict[str, str] = field(default_factory=dict)   # event -> line
	drops: list[str] = field(default_factory=list)
	cls: str = ""                                         # class id, if the NPC has one
	armor: int = 0
	mp: int = 0
	weapon: str = ""
	spells: list[str] = field(default_factory=list)
	inflicts: str = ""                                    # status its own attacks may cause
	chance: float = 0.0
	statuses: dict[str, int] = field(default_factory=dict)  # status id -> turns left
	max_hp: int = 0                                       # 0 means "same as hp"
	max_mp: int = 0

	def __post_init__(self) -> None:
		self.max_hp = self.max_hp or self.hp
		self.max_mp = self.max_mp or self.mp

	@property
	def alive(self) -> bool:
		return self.hp > 0


@dataclass
class Player:
	hp: int = 30
	attack: int = 5
	inventory: list[str] = field(default_factory=list)
	flags: set[str] = field(default_factory=set)
	cls: str = "Adventurer"                               # class name, for display
	armor: int = 0
	mp: int = 0
	weapon: str = ""
	spells: list[str] = field(default_factory=list)
	statuses: dict[str, int] = field(default_factory=dict)
	max_hp: int = 0
	max_mp: int = 0

	def __post_init__(self) -> None:
		self.max_hp = self.max_hp or self.hp
		self.max_mp = self.max_mp or self.mp

	@property
	def alive(self) -> bool:
		return self.hp > 0


@dataclass
class Catalog:
	"""The parts of world.toml that describe rules rather than places or people."""
	statuses: dict[str, Status] = field(default_factory=dict)
	weapons: dict[str, Weapon] = field(default_factory=dict)   # keyed by item name
	spells: dict[str, Spell] = field(default_factory=dict)
	classes: dict[str, CharClass] = field(default_factory=dict)
	monsters: dict[str, Character] = field(default_factory=dict)  # templates; copied on spawn


@dataclass
class GameState:
	rooms: dict[str, Room]
	npcs: dict[str, Character]
	player: Player
	location: str
	previous: str | None = None
	catalog: Catalog = field(default_factory=Catalog)

	@property
	def room(self) -> Room:
		return self.rooms[self.location]

	def npcs_here(self) -> list[Character]:
		return [self.npcs[n] for n in self.room.npcs if self.npcs[n].alive]


# ---------- building things ----------

def build_npc(data: dict, classes: dict[str, CharClass]) -> Character:
	"""Make a Character from a TOML table. `class = "..."` fills in any
	stats the table leaves out; stats written in the table always win."""
	data = dict(data)  # don't change the parsed TOML
	class_id = data.pop("class", "")
	if base := classes.get(class_id):
		data.setdefault("hp", base.hp)
		data.setdefault("attack", base.attack)
		data.setdefault("armor", base.armor)
		data.setdefault("mp", base.mp)
		data.setdefault("weapon", base.weapon)
		data.setdefault("spells", list(base.spells))
	return Character(cls=class_id, **data)


def make_player(base: CharClass) -> Player:
	return Player(
		hp=base.hp,
		attack=base.attack,
		armor=base.armor,
		mp=base.mp,
		cls=base.name,
		weapon=base.weapon,
		spells=list(base.spells),
		inventory=[base.weapon] if base.weapon else [],
	)


def load_world(path: Path = WORLD_FILE) -> GameState:
	with path.open("rb") as f:
		data = tomllib.load(f)

	classes = {class_id: CharClass(**c) for class_id, c in data.get("classes", {}).items()}
	catalog = Catalog(
		statuses={status_id: Status(**s) for status_id, s in data.get("statuses", {}).items()},
		weapons={name: Weapon(name=name, **w) for name, w in data.get("weapons", {}).items()},
		spells={spell_id: Spell(**s) for spell_id, s in data.get("spells", {}).items()},
		classes=classes,
		monsters={
			monster_id: build_npc({"hostile": True, **m}, classes)
			for monster_id, m in data.get("monsters", {}).items()
		},
	)
	rooms = {room_id: Room(**room) for room_id, room in data["rooms"].items()}
	npcs = {npc_id: build_npc(npc, classes) for npc_id, npc in data.get("npcs", {}).items()}
	check_world(rooms, npcs, catalog)
	return GameState(rooms, npcs, Player(), location=data["start"], catalog=catalog)


def check_world(rooms: dict[str, Room], npcs: dict[str, Character], catalog: Catalog | None = None) -> None:
	"""Catch typos in world.toml at startup instead of mid-game."""
	catalog = catalog or Catalog()
	problems: list[str] = []

	def need(kind: str, table: dict, key: str, where: str) -> None:
		if key and key not in table:
			problems.append(f"{where}: unknown {kind} '{key}'")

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
		for monster_id in room.encounters:
			need("monster", catalog.monsters, monster_id, f"room '{room_id}'")
		if not 0.0 <= room.danger <= 1.0:
			problems.append(f"room '{room_id}': danger must be between 0 and 1")

	people = [(f"npc '{i}'", c) for i, c in npcs.items()]
	people += [(f"monster '{i}'", c) for i, c in catalog.monsters.items()]
	for where, person in people:
		need("class", catalog.classes, person.cls, where)
		need("weapon", catalog.weapons, person.weapon, where)
		need("status", catalog.statuses, person.inflicts, where)
		for spell_id in person.spells:
			need("spell", catalog.spells, spell_id, where)

	for npc_id, npc in npcs.items():
		if npc.dialogue and "start" not in npc.dialogue:
			problems.append(f"npc '{npc_id}': dialogue has no 'start' node")
		for node_id, node in npc.dialogue.items():
			for choice in node.get("choices", []):
				if choice["next"] != "END" and choice["next"] not in npc.dialogue:
					problems.append(f"npc '{npc_id}': node '{node_id}' points to unknown node '{choice['next']}'")

	for class_id, base in catalog.classes.items():
		need("weapon", catalog.weapons, base.weapon, f"class '{class_id}'")
		for spell_id in base.spells:
			need("spell", catalog.spells, spell_id, f"class '{class_id}'")
	for name, weapon in catalog.weapons.items():
		need("status", catalog.statuses, weapon.inflicts, f"weapon '{name}'")
	for spell_id, spell in catalog.spells.items():
		need("status", catalog.statuses, spell.inflicts, f"spell '{spell_id}'")

	if problems:
		raise ValueError("Problems in world.toml:\n  " + "\n  ".join(problems))