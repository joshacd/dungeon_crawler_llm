# __main__.py
# dungeon_crawler_llm
#
# Created by Josha Chapman-Dodson on 11/19/26

import argparse
import random
import textwrap
from pathlib import Path

from .dialogue import Dialogue, ScriptedDialogue
from .game import Game
from .models import load_world

TITLE_FILE = Path(__file__).parent / "title.txt"

def load_title(path: Path = TITLE_FILE) -> str:
	lines = [line.rstrip() for line in path.read_text().splitlines()]
	return textwrap.dedent("\n".join(lines).strip("\n"))

def main() -> None:
	parser = argparse.ArgumentParser(prog="dungeon_crawler_llm", description="A tiny CLI dungeon crawler.")
	parser.add_argument("--seed", type=int, help="fix the dice for repeatable runs")
	args = parser.parse_args()

	# Any class with a matching respond() method can go here (see dialogue.Dialogue).
	dialogue: Dialogue = ScriptedDialogue()

	print(load_title())
	print()
	
	try:
		Game(load_world(), dialogue, random.Random(args.seed)).run()
	except KeyboardInterrupt:  # Ctrl-C
		print("\nFarewell.")


if __name__ == "__main__":
	main()
