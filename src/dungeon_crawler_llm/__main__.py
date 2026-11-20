# __main__.py
# dungeon_crawler_llm
#
# Created by Josha Chapman-Dodson on 11/19/26

import argparse
import random

from .dialogue import Dialogue, ScriptedDialogue
from .game import Game
from .models import load_world


def main() -> None:
	parser = argparse.ArgumentParser(prog="dungeon_crawler_llm", description="A tiny CLI dungeon crawler.")
	parser.add_argument("--seed", type=int, help="fix the dice for repeatable runs")
	args = parser.parse_args()

	# Any class with a matching respond() method can go here (see dialogue.Dialogue).
	dialogue: Dialogue = ScriptedDialogue()

	try:
		Game(load_world(), dialogue, random.Random(args.seed)).run()
	except KeyboardInterrupt:  # Ctrl-C
		print("\nFarewell.")


if __name__ == "__main__":
	main()
