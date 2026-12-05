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

# Asegurar directorios esenciales
EVIDENCIAS_PATH.mkdir(parents=True, exist_ok=True)
CHROMA_PATH.mkdir(parents=True, exist_ok=True)
(KNOWLEDGE_BASE_PATH / "normativas").mkdir(parents=True, exist_ok=True)
(KNOWLEDGE_BASE_PATH / "politicas").mkdir(parents=True, exist_ok=True)
