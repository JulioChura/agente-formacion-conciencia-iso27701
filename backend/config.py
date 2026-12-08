import os
from pathlib import Path

# Cargar variables de entorno desde .env de forma resiliente
env_path = Path(__file__).resolve().parent / ".env"
try:
    from dotenv import load_dotenv
    load_dotenv(dotenv_path=env_path)
except ImportError:
    pass

# Rutas del sistema
BASE_DIR = Path(__file__).resolve().parent


def _resolve_backend_path(env_key: str, default_name: str) -> Path:
    raw = os.getenv(env_key, "").strip()
    if not raw:
        return (BASE_DIR / default_name).resolve()
    p = Path(raw)
    return p.resolve() if p.is_absolute() else (BASE_DIR / p).resolve()


def _env_bool(key: str, default: bool) -> bool:
    raw = os.getenv(key)
    if raw is None or not raw.strip():
        return default
    return raw.strip().lower() in ("1", "true", "yes", "on", "si", "sí")


# Motor de persistencia: "sqlite" (standalone, por defecto) o "postgres" (plataforma multiagente,
# esquema dedicado formacion_g1 con el rol de mínimo privilegio agente_g1).
DB_ENGINE = os.getenv("DB_ENGINE", "sqlite").strip().lower()
if DB_ENGINE not in ("sqlite", "postgres"):
    raise RuntimeError(f"DB_ENGINE inválido: {DB_ENGINE!r} (use 'sqlite' o 'postgres')")
PG_HOST = os.getenv("PG_HOST", "localhost")
PG_PORT = int(os.getenv("PG_PORT", "5432"))
PG_DB = os.getenv("PG_DB", "gestitel")
PG_USER = os.getenv("PG_USER", "agente_g1")
PG_PASSWORD = os.getenv("PG_PASSWORD", "")
PG_SCHEMA = os.getenv("PG_SCHEMA", "formacion_g1").strip() or "formacion_g1"
PG_POOL_MAX = int(os.getenv("PG_POOL_MAX", "20"))

DB_PATH = _resolve_backend_path("DB_PATH", "agente.db")
CHROMA_PATH = _resolve_backend_path("CHROMA_PATH", "chroma_db")
EVIDENCIAS_PATH = _resolve_backend_path("EVIDENCIAS_PATH", "evidencias")
KNOWLEDGE_BASE_PATH = BASE_DIR.parent / "knowledge_base"
PLANTILLAS_BASE_PATH = KNOWLEDGE_BASE_PATH / "plantillas_base"

# Modo de operación y URLs públicas
AGENT_MODE = os.getenv("AGENT_MODE", "standalone").strip().lower()  # standalone | orchestrator
PUBLIC_FORMS_BASE_URL = os.getenv("PUBLIC_FORMS_BASE_URL", "http://localhost:5173").rstrip("/")
DEFAULT_PERIODO_ANIO = int(os.getenv("DEFAULT_PERIODO_ANIO", "2026"))

# Sedes institucionales UNSA
SEDES_UNSA = ["Sede Central", "Filial Camaná", "Filial Mollendo", "Filial El Pedregal"]

# JWT y Seguridad
JWT_SECRET = os.getenv("JWT_SECRET", "unsa_pims_secret_key_demo_2025_academico")
JWT_ALGORITHM = os.getenv("JWT_ALGORITHM", "HS256")
JWT_EXPIRATION_HOURS = int(os.getenv("JWT_EXPIRATION_HOURS", "8"))

# Proveedor de LLM (openrouter u ollama)
LLM_PROVIDER = os.getenv("LLM_PROVIDER", "openrouter").lower()

# Configuración OpenRouter
OPENROUTER_API_KEY = os.getenv("OPENROUTER_API_KEY", "")
raw_model = os.getenv("OPENROUTER_MODEL", "openrouter/auto").strip()

# Limpieza defensiva en caso de duplicar el nombre de variable o comillas
if "OPENROUTER_MODEL=" in raw_model:
    raw_model = raw_model.replace("OPENROUTER_MODEL=", "").strip()
raw_model = raw_model.strip("\"' ")

OPENROUTER_MODEL = raw_model
OPENROUTER_BASE_URL = os.getenv("OPENROUTER_BASE_URL", "https://openrouter.ai/api/v1")

# Configuración Ollama
OLLAMA_HOST = os.getenv("OLLAMA_HOST", "http://localhost:11434")
OLLAMA_MODEL = os.getenv("OLLAMA_MODEL", "llama3.2")
OLLAMA_EMBED_MODEL = os.getenv("OLLAMA_EMBED_MODEL", "nomic-embed-text")

# Configuración SMTP para despacho real de correos (Gmail / UNSA)
SMTP_HOST = os.getenv("SMTP_HOST", "smtp.gmail.com")
SMTP_PORT = int(os.getenv("SMTP_PORT", "587"))
SMTP_USER = os.getenv("SMTP_USER", "").strip()
SMTP_PASSWORD = os.getenv("SMTP_PASSWORD", "").strip()
SMTP_FROM_EMAIL = os.getenv("SMTP_FROM_EMAIL", "jchuraaca@unsa.edu.pe").strip()

# Despacho moderno vía Resend API (Directo a Gmail sin contraseñas de app)
RESEND_API_KEY = os.getenv("RESEND_API_KEY", "").strip()

# Interruptor global de salida física de correos (SMTP / Resend). En la plataforma multiagente se fija en
# "false" (igual que G3_MAIL_SEND_ENABLED): cada envío se registra en correos_enviados con su SHA-256, sin
# salir a la red. En standalone se mantiene el comportamiento histórico (true).
G1_MAIL_SEND_ENABLED = _env_bool("G1_MAIL_SEND_ENABLED", True)

# Tiempo máximo de espera de una respuesta LLM. El llm-gateway de la plataforma usa 120 s y reintenta
# los 429 hasta 60 s, así que un corte a 30 s caía en la respuesta de contingencia sin esperar al gateway.
LLM_HTTP_TIMEOUT = float(os.getenv("LLM_HTTP_TIMEOUT", "120"))

# Si es true, el arranque falla cuando ChromaDB no está disponible (en vez de usar el emulador SQLite).
G1_REQUIRE_CHROMA = _env_bool("G1_REQUIRE_CHROMA", False)

# Origen de la historia de capacitación que leen las analíticas (brechas, radar, mapa de calor) y las demos:
#   local -> tablas propias del agente (usuarios, formacion_usuario, respuestas_formulario)
#   demo  -> esquema compartido Gestitel demo.core_training* (vistas formacion_g1.v_demo_*, migración 005 de la
#            plataforma multiagente). Solo con DB_ENGINE=postgres.
G1_TRAINING_SOURCE = os.getenv("G1_TRAINING_SOURCE", "local").strip().lower()
if G1_TRAINING_SOURCE not in ("local", "demo"):
    raise RuntimeError(f"G1_TRAINING_SOURCE inválido: {G1_TRAINING_SOURCE!r} (use 'local' o 'demo')")
if G1_TRAINING_SOURCE == "demo" and DB_ENGINE != "postgres":
    raise RuntimeError("G1_TRAINING_SOURCE=demo requiere DB_ENGINE=postgres")

# Motor vectorial del RAG:
#   postgres -> tabla rag_fragmentos en la misma base PostgreSQL del agente (sql/rag_postgres.sql); sin archivos.
#   chroma   -> ChromaDB en CHROMA_PATH (con el emulador SQLite si ChromaDB no se puede instalar).
# Por defecto sigue al motor de base de datos: postgres con DB_ENGINE=postgres, chroma con SQLite.
G1_RAG_ENGINE = (os.getenv("G1_RAG_ENGINE") or ("postgres" if DB_ENGINE == "postgres" else "chroma")).strip().lower()
if G1_RAG_ENGINE not in ("postgres", "chroma"):
    raise RuntimeError(f"G1_RAG_ENGINE inválido: {G1_RAG_ENGINE!r} (use 'postgres' o 'chroma')")
if G1_RAG_ENGINE == "postgres" and DB_ENGINE != "postgres":
    raise RuntimeError("G1_RAG_ENGINE=postgres requiere DB_ENGINE=postgres")

# Asegurar directorios esenciales
EVIDENCIAS_PATH.mkdir(parents=True, exist_ok=True)
if G1_RAG_ENGINE == "chroma":
    CHROMA_PATH.mkdir(parents=True, exist_ok=True)
(KNOWLEDGE_BASE_PATH / "normativas").mkdir(parents=True, exist_ok=True)
(KNOWLEDGE_BASE_PATH / "politicas").mkdir(parents=True, exist_ok=True)
