import asyncio
from pathlib import Path
from typing import AsyncIterator


async def file_chunks(
    path: Path,
    *,
    start: int = 0,
    length: int | None = None,
    chunk_size: int = 1024 * 1024,
) -> AsyncIterator[bytes]:
    remaining = length
    with path.open("rb") as file:
        file.seek(start)
        while remaining is None or remaining > 0:
            requested = chunk_size if remaining is None else min(chunk_size, remaining)
            chunk = await asyncio.to_thread(file.read, requested)
            if not chunk:
                break
            yield chunk
            if remaining is not None:
                remaining -= len(chunk)
