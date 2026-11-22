# models.py
# dungeon_crawler_llm
#
# Created by Josha Chapman-Dodson on 11/19/26

import tomllib
from dataclasses import dataclass, field
from pathlib import Path

WORLD_FILE = Path(__file__).parent / "world.toml"

OPPOSITE = {
	"north": "south", "south": "north",
	"east": "west", "west": "east",
	"up": "down", "down": "up",
}


@dataclass
class Room:
	name: str
	description: str
	exits: dict[str, str] = field(default_factory=dict)   # direction -> room id
	locked: dict[str, str] = field(default_factory=dict)  # direction -> item needed
	items: list[str] = field(default_factory=list)
	npcs: list[str] = field(default_factory=list)         # npc ids
	unexplored: list[str] = field(default_factory=list)   # directions not generated yet


@dataclass
class Character:
	name: str
	hp: int
	attack: int
	hostile: bool = False
	persona: str = ""                                     # used by the LLM later
	dialogue: dict = field(default_factory=dict)          # node id -> node (raw TOML)
	barks: dict[str, str] = field(default_factory=dict)   # event -> line
	drops: list[str] = field(default_factory=list)

	@property
	def alive(self) -> bool:
		return self.hp > 0


@dataclass
class Player:
	hp: int = 30
	attack: int = 5
	inventory: list[str] = field(default_factory=list)
	flags: set[str] = field(default_factory=set)

	@property
	def alive(self) -> bool:
		return self.hp > 0


@dataclass
class GameState:
	rooms: dict[str, Room]
	npcs: dict[str, Character]
	player: Player
	location: str
	previous: str | None = None

	@property
	def room(self) -> Room:
		return self.rooms[self.location]

	def npcs_here(self) -> list[Character]:
		return [self.npcs[n] for n in self.room.npcs if self.npcs[n].alive]


def load_world(path: Path = WORLD_FILE) -> GameState:
	with path.open("rb") as f:
		data = tomllib.load(f)

	rooms = {room_id: Room(**room) for room_id, room in data["rooms"].items()}
	npcs = {npc_id: Character(**npc) for npc_id, npc in data.get("npcs", {}).items()}
	check_world(rooms, npcs)
	return GameState(rooms, npcs, Player(), location=data["start"])


def check_world(rooms: dict[str, Room], npcs: dict[str, Character]) -> None:
	"""Catch typos in world.toml at startup instead of mid-game."""
	problems: list[str] = []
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
	for npc_id, npc in npcs.items():
		if npc.dialogue and "start" not in npc.dialogue:
			problems.append(f"npc '{npc_id}': dialogue has no 'start' node")
		for node_id, node in npc.dialogue.items():
			for choice in node.get("choices", []):
				if choice["next"] != "END" and choice["next"] not in npc.dialogue:
					problems.append(f"npc '{npc_id}': node '{node_id}' points to unknown node '{choice['next']}'")
	if problems:
		raise ValueError("Problems in world.toml:\n  " + "\n  ".join(problems))
