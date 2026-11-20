# dungeon_crawler_llm (CS 212 - Lab 7)

A tiny CLI dungeon crawler with scripted NPC dialogue. The dialogue system sits behind a `Dialogue` protocol so an LLM-backed version can be swapped in later.

```bash
uv run dungeon_crawler_llm              # play
uv run dungeon_crawler_llm --seed 42    # repeatable dice rolls
uv run python -m unittest discover -s tests -v
```

See `TUTORIAL.md` for a walkthrough of the whole project.
