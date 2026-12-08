import logging
import math
import hashlib
import json
import sqlite3
from typing import List, Dict, Any, Optional
import httpx
from pathlib import Path

import threading

from config import CHROMA_PATH, DB_PATH, G1_RAG_ENGINE, G1_REQUIRE_CHROMA, OLLAMA_HOST, OLLAMA_EMBED_MODEL

logger = logging.getLogger("rag")

# ==============================================================================
# GENERACIÓN DE EMBEDDINGS RESILIENTE
# ==============================================================================
class ResilientOllamaEmbedding:
    """
    Función de Embeddings con caché en memoria y conexión keep-alive a Ollama (nomic-embed-text).
    """
    def __init__(self, host: str = OLLAMA_HOST, model: str = OLLAMA_EMBED_MODEL):
        self.host = host.rstrip("/")
        self.model = model
        self.fallback_dim = 768
        self._cache = {}
        self._client = httpx.Client(timeout=3.0)

    def _fallback_embed(self, text: str) -> List[float]:
        vec = [0.0] * self.fallback_dim
        words = text.lower().split()
        for idx, word in enumerate(words):
            h = int(hashlib.sha256(word.encode("utf-8")).hexdigest(), 16)
            slot = h % self.fallback_dim
            vec[slot] += 1.0 / (1.0 + math.log(idx + 1))
        norm = math.sqrt(sum(v * v for v in vec))
        if norm > 0:
            vec = [v / norm for v in vec]
        return vec

    def __call__(self, input: List[str]) -> List[List[float]]:
        embeddings = []
        for text in input:
            text_key = text.strip()
            if text_key in self._cache:
                embeddings.append(self._cache[text_key])
                continue

            emb = None
            try:
                resp = self._client.post(
                    f"{self.host}/api/embeddings",
                    json={"model": self.model, "prompt": text}
                )
                if resp.status_code == 200:
                    emb = resp.json().get("embedding")
            except Exception:
                pass

            if not emb:
                emb = self._fallback_embed(text)

            self._cache[text_key] = emb
            embeddings.append(emb)
        return embeddings

embed_fn = ResilientOllamaEmbedding()

# ==============================================================================
# MOTOR VECTORIAL: POSTGRESQL (plataforma) | CHROMA O FALLBACK SQLITE (standalone con SQLite)
# ==============================================================================
CHROMA_DISPONIBLE = False
if G1_RAG_ENGINE == "chroma":
    try:
        import chromadb
        chroma_client = chromadb.PersistentClient(path=str(CHROMA_PATH))
        col_normas_iso = chroma_client.get_or_create_collection(
            name="normas_iso",
            metadata={"descripcion": "Normas ISO y Regulación Peruana"}
        )
        col_politicas_negocio = chroma_client.get_or_create_collection(
            name="politicas_negocio",
            metadata={"descripcion": "Políticas Internas UNSA"}
        )
        CHROMA_DISPONIBLE = True
        logger.info("ChromaDB nativo inicializado con éxito (Embeddings semánticos ONNX rápidos).")
    except Exception as e:
        if G1_REQUIRE_CHROMA:
            # Si se exige ChromaDB, no se cae al emulador SQLite.
            raise RuntimeError(f"G1_REQUIRE_CHROMA=true y ChromaDB no está disponible: {e}") from e
        logger.warning(f"ChromaDB no disponible ({e}). Activando motor vectorial SQLite compatible.")

class SQLiteVectorCollection:
    """
    Emulador de colección vectorial sobre SQLite para entornos Windows
    sin Microsoft Visual C++ Build Tools instalado.
    """
    def __init__(self, table_name: str):
        self.table_name = table_name
        self._init_table()

    def _init_table(self):
        with sqlite3.connect(str(DB_PATH)) as conn:
            conn.execute(f"""
            CREATE TABLE IF NOT EXISTS {self.table_name} (
                id TEXT PRIMARY KEY,
                document TEXT NOT NULL,
                metadata_json TEXT,
                embedding_json TEXT
            );
            """)
            conn.commit()

    def count(self) -> int:
        with sqlite3.connect(str(DB_PATH)) as conn:
            cursor = conn.execute(f"SELECT count(*) FROM {self.table_name}")
            return cursor.fetchone()[0]

    def add(self, documents: List[str], metadatas: List[Dict[str, Any]], ids: List[str]):
        self.upsert(documents, metadatas, ids)

    def upsert(self, documents: List[str], metadatas: List[Dict[str, Any]], ids: List[str]):
        embeddings = embed_fn(documents)
        with sqlite3.connect(str(DB_PATH)) as conn:
            for doc_id, doc, meta, emb in zip(ids, documents, metadatas, embeddings):
                conn.execute(
                    f"""
                    INSERT OR REPLACE INTO {self.table_name} (id, document, metadata_json, embedding_json)
                    VALUES (?, ?, ?, ?)
                    """,
                    (doc_id, doc, json.dumps(meta, ensure_ascii=False), json.dumps(emb))
                )
            conn.commit()

    def query(self, query_texts: List[str], n_results: int = 5) -> Dict[str, Any]:
        if not query_texts:
            return {"documents": [[]], "metadatas": [[]], "distances": [[]]}

        def coseno(a, b):
            dot = sum(x * y for x, y in zip(a, b))
            na = math.sqrt(sum(x * x for x in a))
            nb = math.sqrt(sum(y * y for y in b))
            return dot / (na * nb) if na and nb else 0.0

        query_emb = embed_fn([query_texts[0]])[0]

        with sqlite3.connect(str(DB_PATH)) as conn:
            cursor = conn.execute(f"SELECT id, document, metadata_json, embedding_json FROM {self.table_name}")
            rows = cursor.fetchall()

        if not rows:
            return {"documents": [[]], "metadatas": [[]], "distances": [[]]}

        scored_docs = []
        for row in rows:
            doc_id, doc, meta_str, emb_str = row
            emb = json.loads(emb_str) if emb_str else []
            sim = coseno(query_emb, emb)
            meta = json.loads(meta_str) if meta_str else {}
            scored_docs.append((sim, doc, meta))

        scored_docs.sort(key=lambda x: x[0], reverse=True)
        top_k = scored_docs[:n_results]

        return {
            "documents": [[r[1] for r in top_k]],
            "metadatas": [[r[2] for r in top_k]],
            "distances": [[1.0 - r[0] for r in top_k]]
        }


# ==============================================================================
# MOTOR VECTORIAL POSTGRESQL (G1_RAG_ENGINE=postgres)
# ==============================================================================
MODELO_EMBEDDING = "onnx/all-MiniLM-L6-v2"
_onnx_ef = None
_onnx_lock = threading.Lock()


def _embed_onnx(textos: List[str]):
    """Embeddings locales con el mismo modelo ONNX que usa ChromaDB por defecto (384 dim, 0 tokens LLM)."""
    global _onnx_ef
    import numpy as np
    with _onnx_lock:
        if _onnx_ef is None:
            from chromadb.utils.embedding_functions import DefaultEmbeddingFunction
            _onnx_ef = DefaultEmbeddingFunction()
        vectores = _onnx_ef(list(textos))
    return [np.asarray(v, dtype=np.float32) for v in vectores]


def _sql_sin_comentarios(ruta: Path) -> str:
    return "\n".join(l for l in ruta.read_text(encoding="utf-8").splitlines() if not l.lstrip().startswith("--"))


class PostgresVectorCollection:
    """
    Colección vectorial en la tabla rag_fragmentos de la base PostgreSQL del agente (sql/rag_postgres.sql).
    Misma interfaz que una colección de ChromaDB (count, add, upsert, query) y los mismos resultados:
    embeddings ONNX all-MiniLM-L6-v2 y distancia L2 al cuadrado. Sin pgvector: la matriz de embeddings
    se carga una vez en memoria (numpy) y se recarga solo si la colección cambia.
    """
    _tabla_lista = False
    _ddl_lock = threading.Lock()

    def __init__(self, nombre: str):
        self.nombre = nombre
        self._lock = threading.Lock()
        self._firma = None
        self._ids: List[str] = []
        self._docs: List[str] = []
        self._metas: List[Dict[str, Any]] = []
        self._matriz = None

    @classmethod
    def _asegurar_tabla(cls):
        if cls._tabla_lista:
            return
        with cls._ddl_lock:
            if cls._tabla_lista:
                return
            from db import get_db_connection
            with get_db_connection() as conn:
                conn.execute(_sql_sin_comentarios(Path(__file__).parent / "sql" / "rag_postgres.sql"))
                conn.commit()
            cls._tabla_lista = True

    def count(self) -> int:
        self._asegurar_tabla()
        from db import get_db_connection
        with get_db_connection() as conn:
            row = conn.execute("SELECT count(*) AS n FROM rag_fragmentos WHERE coleccion = ?", (self.nombre,)).fetchone()
        return int(row["n"])

    def add(self, documents: List[str], metadatas: List[Dict[str, Any]], ids: List[str]):
        self.upsert(documents, metadatas, ids)

    def upsert(self, documents: List[str], metadatas: List[Dict[str, Any]], ids: List[str]):
        self._asegurar_tabla()
        from db import get_db_connection
        vectores = _embed_onnx(documents)
        filas = [
            (self.nombre, doc_id, doc, json.dumps(meta or {}, ensure_ascii=False), [float(x) for x in vec], MODELO_EMBEDDING)
            for doc_id, doc, meta, vec in zip(ids, documents, metadatas, vectores)
        ]
        with get_db_connection() as conn:
            conn.executemany(
                """
                INSERT INTO rag_fragmentos (coleccion, id, documento, metadata, embedding, modelo)
                VALUES (?, ?, ?, ?::jsonb, ?::real[], ?)
                ON CONFLICT (coleccion, id) DO UPDATE
                   SET documento = EXCLUDED.documento, metadata = EXCLUDED.metadata,
                       embedding = EXCLUDED.embedding, modelo = EXCLUDED.modelo, actualizado_at = now()
                """,
                filas,
            )
            conn.commit()

    def _cargar(self):
        import numpy as np
        from db import get_db_connection
        with get_db_connection() as conn:
            f = conn.execute(
                "SELECT count(*) AS n, max(actualizado_at)::text AS t FROM rag_fragmentos WHERE coleccion = ?",
                (self.nombre,),
            ).fetchone()
            firma = (f["n"], f["t"])
            if firma == self._firma:
                return
            filas = conn.execute(
                "SELECT id, documento, metadata, embedding FROM rag_fragmentos WHERE coleccion = ? ORDER BY id",
                (self.nombre,),
            ).fetchall()
        self._ids = [r["id"] for r in filas]
        self._docs = [r["documento"] for r in filas]
        self._metas = [r["metadata"] if isinstance(r["metadata"], dict) else json.loads(r["metadata"] or "{}") for r in filas]
        self._matriz = np.asarray([r["embedding"] for r in filas], dtype=np.float32) if filas else None
        self._firma = firma

    def query(self, query_texts: List[str], n_results: int = 5) -> Dict[str, Any]:
        vacio = {"ids": [[]], "documents": [[]], "metadatas": [[]], "distances": [[]]}
        if not query_texts:
            return vacio
        import numpy as np
        self._asegurar_tabla()
        with self._lock:
            self._cargar()
            if self._matriz is None:
                return vacio
            q = _embed_onnx([query_texts[0]])[0]
            dist = ((self._matriz - q) ** 2).sum(axis=1)
            orden = np.argsort(dist, kind="stable")[: max(0, min(n_results, len(dist)))]
            return {
                "ids": [[self._ids[i] for i in orden]],
                "documents": [[self._docs[i] for i in orden]],
                "metadatas": [[self._metas[i] for i in orden]],
                "distances": [[float(dist[i]) for i in orden]],
            }

if G1_RAG_ENGINE == "postgres":
    col_normas_iso = PostgresVectorCollection("normas_iso")
    col_politicas_negocio = PostgresVectorCollection("politicas_negocio")
    MOTOR_RAG = "postgresql"
elif CHROMA_DISPONIBLE:
    MOTOR_RAG = "chromadb"
else:
    col_normas_iso = SQLiteVectorCollection("rag_normas_iso")
    col_politicas_negocio = SQLiteVectorCollection("rag_politicas_negocio")
    MOTOR_RAG = "sqlite_fallback"


def estado_rag() -> Dict[str, Any]:
    """Estado del motor RAG para /health (sin llamadas LLM: solo conteos locales)."""
    estado: Dict[str, Any] = {"motor": MOTOR_RAG}
    try:
        estado["normas_iso"] = col_normas_iso.count()
        estado["politicas_negocio"] = col_politicas_negocio.count()
    except Exception as exc:  # noqa: BLE001
        estado["error"] = type(exc).__name__
    return estado

# ==============================================================================
# HERRAMIENTAS RAG EXPUESTAS
# ==============================================================================
def buscar_normativa_iso(query: str, n_results: int = 5) -> List[Dict[str, Any]]:
    try:
        count = col_normas_iso.count()
        if count == 0:
            return [{"fuente": "Base de Conocimiento", "texto": "Colección normas_iso vacía. Ejecute ingesta.py", "score": 0.0}]

        results = col_normas_iso.query(query_texts=[query], n_results=min(n_results, count))
        docs = []
        if results and "documents" in results and results["documents"]:
            for i, doc in enumerate(results["documents"][0]):
                meta = results["metadatas"][0][i] if "metadatas" in results and results["metadatas"] else {}
                dist = results["distances"][0][i] if "distances" in results and results["distances"] else 0.0
                docs.append({
                    "texto": doc,
                    "fuente": meta.get("fuente", "Normativa ISO / Ley 29733"),
                    "doc_id": meta.get("doc_id", ""),
                    "score": round(1.0 - float(dist), 3)
                })
        return docs
    except Exception as e:
        logger.error(f"Error en RAG ISO: {e}")
        return [{"texto": f"Error consultando RAG ISO: {e}", "fuente": "Error"}]

def buscar_politica_negocio(query: str, n_results: int = 5) -> List[Dict[str, Any]]:
    try:
        count = col_politicas_negocio.count()
        if count == 0:
            return [{"fuente": "Base de Conocimiento", "texto": "Colección politicas_negocio vacía. Ejecute ingesta.py", "score": 0.0}]

        results = col_politicas_negocio.query(query_texts=[query], n_results=min(n_results, count))
        docs = []
        if results and "documents" in results and results["documents"]:
            for i, doc in enumerate(results["documents"][0]):
                meta = results["metadatas"][0][i] if "metadatas" in results and results["metadatas"] else {}
                dist = results["distances"][0][i] if "distances" in results and results["distances"] else 0.0
                docs.append({
                    "texto": doc,
                    "fuente": meta.get("fuente", "Política Interna UNSA"),
                    "doc_id": meta.get("doc_id", ""),
                    "score": round(1.0 - float(dist), 3)
                })
        return docs
    except Exception as e:
        logger.error(f"Error en RAG Negocio: {e}")
        return [{"texto": f"Error consultando RAG Negocio: {e}", "fuente": "Error"}]
