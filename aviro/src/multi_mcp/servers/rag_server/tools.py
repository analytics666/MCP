import asyncio

from rag.rag import RAG_engine

rag = RAG_engine()


async def search(query: str) -> str:
    """
    Search the company knowledge base (RAG) and answer the user's query from it.
    """
    # rag.search() is slow normal code -> run it in a thread so the server stays responsive
    return await asyncio.to_thread(rag.search, query)
