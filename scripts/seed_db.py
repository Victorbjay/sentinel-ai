import asyncio
from app.core.database import AsyncSessionLocal, init_db
from app.services.knowledge_base import seed_verified_facts


async def seed():
    print("[Seed] Initializing database and extensions...")
    await init_db()

    async with AsyncSessionLocal() as session:
        created, updated, total = await seed_verified_facts(session)
        print(
            f"[Seed] Completed! Created: {created}, Updated with semantic embeddings: {updated} (Total: {total})"
        )


if __name__ == "__main__":
    asyncio.run(seed())
