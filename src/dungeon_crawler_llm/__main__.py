# __main__.py
# dungeon_crawler_llm
#
# Created by Josha Chapman-Dodson on 11/19/26
#
# Developed with help from Claude Sonnet and Claude Opus (Anthropic).

import argparse
import os
import random
import textwrap
from pathlib import Path

from .dialogue import Dialogue, ScriptedDialogue
from .game import Game, choose_class
from .models import load_world, make_player
from .rooms import DeadEnds, PrefetchRooms, RoomGenerator

TITLE_FILE = Path(__file__).parent / "title.txt"

def load_title(path: Path = TITLE_FILE) -> str:
	lines = [line.rstrip() for line in path.read_text().splitlines()]
	return textwrap.dedent("\n".join(lines).strip("\n"))

def main() -> None:
	state = load_world()

	parser = argparse.ArgumentParser(prog="dungeon_crawler_llm", description="A tiny CLI dungeon crawler.")
	parser.add_argument("--seed", type=int, help="fix the dice for repeatable runs")
	parser.add_argument("--class", dest="class_id", choices=list(state.catalog.classes), help="skip the class menu")
	parser.add_argument("--llm", action="store_true", help="use Claude for NPC dialogue and new rooms")
	args = parser.parse_args()

	# Any class with a matching respond() method can go here (see dialogue.Dialogue),
	# and any class with a matching generate() method can build rooms (see rooms.RoomGenerator).
	dialogue: Dialogue = ScriptedDialogue()
	rooms: RoomGenerator = DeadEnds()

	if args.llm:
		if not os.environ.get("ANTHROPIC_API_KEY"):
			parser.error("--llm needs ANTHROPIC_API_KEY. Run with: uv run --extra llm --env-file .env ...")
		try:
			from .llm import ClaudeDialogue, ClaudeRooms, make_client
		except ImportError:
			parser.error("--llm needs the anthropic library. Run with: uv run --extra llm ...")
		client = make_client()
		dialogue = ClaudeDialogue(client, fallback=dialogue)
		rooms = PrefetchRooms(ClaudeRooms(client, fallback=rooms))

	print(load_title())
	print()

	try:
		if state.catalog.classes:
			class_id = args.class_id or choose_class(state)
			state.player = make_player(state.catalog.classes[class_id])
		Game(state, dialogue, random.Random(args.seed), rooms).run()
	except (KeyboardInterrupt, EOFError):  # Ctrl-C, or Ctrl-D at any prompt
		print("\nFarewell.")
	finally:
		if isinstance(rooms, PrefetchRooms):
			rooms.close()


if __name__ == "__main__":
	main()
