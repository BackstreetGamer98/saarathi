"""python -m seed.run_seed  – idempotent: seeds catalog, Oracle sim, episodic memory, RL warm-start and demo cases."""
import asyncio

from seed.seed_data import seed_all

if __name__ == "__main__":
    r = asyncio.run(seed_all())
    print("seed complete:", {k: v for k, v in r.items() if k != "rl"}, "| RL:", r["rl"])
