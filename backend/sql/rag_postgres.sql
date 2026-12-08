-- RAG del Grupo 1 en PostgreSQL (reemplaza a ChromaDB y al respaldo SQLite cuando DB_ENGINE=postgres).
-- Un fragmento por fila: colección (normas_iso | politicas_negocio), texto, metadatos y su embedding.
-- Los embeddings son los del modelo ONNX all-MiniLM-L6-v2 (384 dimensiones, se calculan en local: 0 tokens)
-- y la búsqueda usa distancia L2 al cuadrado, igual que la colección de ChromaDB a la que reemplaza.
-- Sin pgvector: con unos 1 600 fragmentos la similitud se calcula en el agente (numpy) en milisegundos.
-- Idempotente; el propio agente lo ejecuta al iniciar (es dueño de su esquema).
CREATE TABLE IF NOT EXISTS rag_fragmentos (
    coleccion      TEXT        NOT NULL CHECK (coleccion IN ('normas_iso', 'politicas_negocio')),
    id             TEXT        NOT NULL,
    documento      TEXT        NOT NULL,
    metadata       JSONB       NOT NULL DEFAULT '{}'::jsonb,
    embedding      REAL[]      NOT NULL,
    modelo         TEXT        NOT NULL,
    actualizado_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (coleccion, id)
);
