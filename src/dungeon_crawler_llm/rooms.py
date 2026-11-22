# rooms.py
# dungeon_crawler_llm
#
# Created by Josha Chapman-Dodson on 11/21/26

from typing import Protocol

from .models import GameState, Room

class RoomGenerator(Protocol):
	"""Anything that can build a room behind an unexplored exit."""
	
	def generate(self, state: GameState, direction: str) -> Room:
		"""Return a new room the player reaches by going `direction`
		from state.room The game adds the exit back; don't add it here."""
		...
		
class DeadEnds:
	"""Offline generator: every unexplored exit is a dead end."""
	
	def generate(self, state: GameState, direction: str) -> Room:
		return Room(
			name="Collapsed Passage",
			description="The passage ends in a heap of fallen stone. There is no way forward."
		)