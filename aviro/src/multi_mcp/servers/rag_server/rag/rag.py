import sys
import warnings
from pathlib import Path

from dotenv import load_dotenv
from langchain_chroma import Chroma
from langchain_community.document_loaders import DirectoryLoader, PyMuPDFLoader, TextLoader
from langchain_huggingface import HuggingFaceEmbeddings
from langchain_text_splitters import RecursiveCharacterTextSplitter

RAG_DIR = Path(__file__).resolve().parents[1]      # .../rag_server
DB_PATH = str(RAG_DIR / "storage" / "vector_DB")
DOCS_PATH = str(RAG_DIR / "data")

# this server is started as a plain script, so add  .../src  to import the shared llm_manager
sys.path.insert(0, str(Path(__file__).resolve().parents[4]))
from multi_mcp.client.llm_manager import get_llm, text_of   # noqa: E402

load_dotenv()
warnings.filterwarnings("ignore")


def log(*args):
    """stdout is the MCP channel of this server -> never print() to it, log to stderr."""
    print(*args, file=sys.stderr, flush=True)


class RAG_engine:

    def __init__(self):
        self._db = None

    def load_documents(self, path):
        pdfs = DirectoryLoader(path, glob="**/*.pdf", loader_cls=PyMuPDFLoader).load()
        texts = DirectoryLoader(
            path,
            glob="**/*.txt",
            loader_cls=TextLoader,
            loader_kwargs={"encoding": "utf-8"},
        ).load()
        return pdfs + texts

    def document_splitter(self, documents):
        splitter = RecursiveCharacterTextSplitter(chunk_size=500, chunk_overlap=200)
        chunks = splitter.split_documents(documents)
        log(f"length of chunks: {len(chunks)}")
        return chunks

    def get_db(self):
        """Open the vector database. The first time (database empty) it is built from data/."""
        if self._db is None:
            embeddings = HuggingFaceEmbeddings(model_name="all-MiniLM-L6-v2")
            db = Chroma(
                persist_directory=DB_PATH,
                embedding_function=embeddings,
                collection_name="rag_documents",
                collection_metadata={"hnsw:space": "cosine"},
            )
            if not db.get()["ids"]:
                log("vector database is empty -> building it from the data folder ...")
                chunks = self.document_splitter(self.load_documents(DOCS_PATH))
                if chunks:
                    db.add_documents(chunks)
                log("vector database ready")
            self._db = db
        return self._db

    def add_new_data(self, pdf_path):
        """Add one more PDF to the knowledge base."""
        chunks = self.document_splitter(PyMuPDFLoader(file_path=pdf_path).load())
        self.get_db().add_documents(chunks)
        log("new data added successfully")

    def search(self, query):
        chunks = self.get_db().similarity_search(query, k=3)
        if not chunks:
            return "I could not find enough information in the provided documents."
        return self.answer_generator(query, chunks)

    def answer_generator(self, query, chunks):
        context = "\n\n".join(
            f"[source: {Path(c.metadata.get('source', 'unknown')).name}]\n{c.page_content}"
            for c in chunks
        )

        prompt = f"""
You are a RAG-based document assistant. Answer the user's question using only the information provided in the retrieved context.

Rules:
- Use the retrieved context as the primary and authoritative source.
- Do not use your general knowledge when the answer is not supported by the retrieved context.
- Do not invent, assume, or hallucinate information.
- If the retrieved context does not contain enough information to answer the question, clearly say: "I could not find enough information in the provided documents."
- If multiple retrieved documents contain relevant information, combine them accurately.
- Preserve important numbers, dates, names, technical terms, and facts exactly when possible.
- When relevant, mention the source document.
- Give a concise, clear, and direct answer.
- If the user asks for a summary, summarize only the retrieved information.
- If the user asks a question unrelated to the retrieved documents, state that the information is not available in the knowledge base.

Retrieved context:
{context}

User question:
{query}
"""
        # FAST profile: primary model first, the fallback model if it fails
        return text_of(get_llm("FAST").invoke(prompt))


if __name__ == "__main__":
    print(RAG_engine().search("when was google founded?"))
