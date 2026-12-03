# rooms.py
# dungeon_crawler_llm
#
# Created by Josha Chapman-Dodson on 11/21/26
#
# Developed with help from Claude Sonnet and Claude Opus (Anthropic).

import copy
from concurrent.futures import Future, ThreadPoolExecutor
from typing import Protocol

from .models import GameState, Room

class RoomGenerator(Protocol):
	"""Anything that can build a room behind an unexplored exit."""

	def generate(self, state: GameState, direction: str) -> Room:
		"""Return a new room the player reaches by going `direction`
		from state.room. The game adds the exit back; don't add it here."""
		...

	def prefetch(self, state: GameState) -> None:
		"""Optionally start work on state.room's unexplored exits early."""
		...


class DeadEnds:
	"""Offline generator: every unexplored exit is a dead end."""

	def generate(self, state: GameState, direction: str) -> Room:
		return Room(
			name="Collapsed Passage",
			description="The passage ends in a heap of fallen stone. There is no way forward."
		)

	def prefetch(self, state: GameState) -> None:
		pass  # nothing to prepare
		
class PrefetchRooms:
		"""Wraps another generator and builds rooms in the background,
		so they're usually ready before the player walks through."""
		
		def __init__(self, inner: RoomGenerator, workers: int = 2) -> None:
			self.inner = inner
			self.executor = ThreadPoolExecutor(max_workers=workers)
			self.pending: dict[tuple[str, str], Future[Room]] = {}  # (room id, direction) -> room
		
		def prefetch(self, state: GameState) -> None:
			"""Start generating every unexplored exit of the current room."""
			for direction in state.room.unexplored:
				key = (state.location, direction)
				if key not in self.pending:
					snapshot = copy.deepcopy(state)  # the worker must not see later moves
					self.pending[key] = self.executor.submit(self.inner.generate, snapshot, direction)
		
		def generate(self, state: GameState, direction: str) -> Room:
			future = self.pending.pop((state.location, direction), None)
			if future is None:
				return self.inner.generate(state, direction)
			return future.result()  # waits only if it isn't finished yet
		
		def close(self) -> None:
			self.executor.shutdown(wait=False, cancel_futures=True)