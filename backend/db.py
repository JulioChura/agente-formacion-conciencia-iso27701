"""Capa de persistencia del Agente G1.

Dos motores intercambiables con DB_ENGINE (config.py):
- ``sqlite`` (por defecto, modo standalone): comportamiento histórico idéntico (backend/agente.db).
- ``postgres`` (plataforma multiagente): esquema dedicado ``formacion_g1`` con el rol ``agente_g1``.

Ningún módulo de negocio importa el driver: todos usan ``get_db_connection()``, que en modo postgres
entrega un envoltorio con la misma interfaz que ``sqlite3.Connection`` (execute/executemany/cursor/
commit/rollback, filas como dict) y traduce los marcadores ``?`` a ``%s`` sin tocar los literales SQL.
"""
import sqlite3
import json
import logging
import re
import threading
from datetime import date, datetime
from contextlib import contextmanager
from functools import lru_cache
from pathlib import Path
from typing import Generator, Any
from config import DB_ENGINE, DB_PATH, G1_TRAINING_SOURCE

logger = logging.getLogger("db")

SCHEMA_POSTGRES_FILE = Path(__file__).resolve().parent / "sql" / "schema_postgres.sql"


def dict_factory(cursor: sqlite3.Cursor, row: tuple) -> dict[str, Any]:
    fields = [column[0] for column in cursor.description]
    return {key: value for key, value in zip(fields, row)}


# ==============================================================================
# MOTOR POSTGRESQL (DB_ENGINE=postgres)
# ==============================================================================
_LIKE_RE = re.compile(r"(?<![A-Za-z0-9_])LIKE(?![A-Za-z0-9_])", re.IGNORECASE)


@lru_cache(maxsize=2048)
def translate_sql(sql: str, with_params: bool) -> str:
    """Traduce SQL escrito para sqlite3 al dialecto de psycopg.

    - ``?`` fuera de literales/identificadores/comentarios -> ``%s``.
    - ``%`` -> ``%%`` cuando hay parámetros (psycopg interpreta ``%`` en toda la cadena).
    - ``LIKE`` -> ``ILIKE`` fuera de literales: en SQLite LIKE no distingue mayúsculas.
    """
    out: list[str] = []
    i, n = 0, len(sql)
    plain_start = 0

    def flush_plain(upto: int):
        chunk = sql[plain_start:upto]
        chunk = _LIKE_RE.sub("ILIKE", chunk)   # el lookbehind ya excluye ILIKE existentes
        if with_params:
            chunk = chunk.replace("%", "%%")
        out.append(chunk.replace("?", "%s") if with_params else chunk)

    while i < n:
        ch = sql[i]
        if ch in ("'", '"'):
            flush_plain(i)
            j = i + 1
            while j < n:
                if sql[j] == ch:
                    if j + 1 < n and sql[j + 1] == ch:   # comilla escapada ('' o "")
                        j += 2
                        continue
                    break
                j += 1
            literal = sql[i:j + 1]
            out.append(literal.replace("%", "%%") if with_params else literal)
            i = j + 1
            plain_start = i
            continue
        if ch == "-" and i + 1 < n and sql[i + 1] == "-":
            flush_plain(i)
            j = sql.find("\n", i)
            j = n if j == -1 else j
            comment = sql[i:j]
            out.append(comment.replace("%", "%%") if with_params else comment)
            i = j
            plain_start = i
            continue
        i += 1
    flush_plain(n)
    return "".join(out)


class _PGCursor:
    """Cursor con la interfaz de sqlite3.Cursor usada por el agente."""

    def __init__(self, owner: "_PGConnection"):
        self._owner = owner
        self._cur = owner._raw.cursor()
        self.lastrowid = None

    def execute(self, sql: str, params: Any = None):
        self._owner._run(self._cur, sql, params, many=False)
        return self

    def executemany(self, sql: str, seq_of_params):
        self._owner._run(self._cur, sql, list(seq_of_params), many=True)
        return self

    def fetchone(self):
        return self._cur.fetchone() if self._cur.description is not None else None

    def fetchall(self):
        return self._cur.fetchall() if self._cur.description is not None else []

    def fetchmany(self, size: int = 1):
        return self._cur.fetchmany(size) if self._cur.description is not None else []

    @property
    def rowcount(self) -> int:
        return self._cur.rowcount

    @property
    def description(self):
        return self._cur.description

    def __iter__(self):
        return iter(self.fetchall())

    def close(self):
        self._cur.close()


class _PGConnection:
    """Envoltorio de psycopg.Connection con la semántica transaccional de sqlite3.

    La conexión física trabaja en autocommit y la transacción se abre aquí de forma perezosa (BEGIN
    antes de la primera sentencia). Cada sentencia corre dentro de un SAVEPOINT: si falla y el código
    de negocio captura la excepción (patrón válido en SQLite), la transacción sigue utilizable en vez de
    quedar en estado "current transaction is aborted".
    """

    def __init__(self, raw):
        self._raw = raw
        self._in_tx = False

    def _begin(self):
        if not self._in_tx:
            self._raw.execute("BEGIN")
            self._in_tx = True

    def _run(self, cur, sql: str, params: Any, many: bool):
        self._begin()
        has_params = params is not None
        q = translate_sql(sql, has_params)
        self._raw.execute("SAVEPOINT g1_stmt")
        try:
            if many:
                if params:
                    cur.executemany(q, params)
            elif has_params:
                cur.execute(q, tuple(params) if isinstance(params, list) else params)
            else:
                cur.execute(q)
        except Exception:
            self._raw.execute("ROLLBACK TO SAVEPOINT g1_stmt")
            self._raw.execute("RELEASE SAVEPOINT g1_stmt")
            raise
        self._raw.execute("RELEASE SAVEPOINT g1_stmt")

    def cursor(self) -> _PGCursor:
        return _PGCursor(self)

    def execute(self, sql: str, params: Any = None) -> _PGCursor:
        return self.cursor().execute(sql, params)

    def executemany(self, sql: str, seq_of_params) -> _PGCursor:
        return self.cursor().executemany(sql, seq_of_params)

    def commit(self):
        if self._in_tx:
            self._raw.execute("COMMIT")
            self._in_tx = False

    def rollback(self):
        if self._in_tx:
            self._raw.execute("ROLLBACK")
            self._in_tx = False


_pg_pool = None
_pg_pool_lock = threading.Lock()


def _pg_configure(conn):
    """Adaptadores de tipos para que los valores se comporten como en sqlite3."""
    from psycopg.adapt import Dumper
    from psycopg.types.numeric import FloatLoader

    class _BoolAsIntDumper(Dumper):          # columnas 0/1 (activo, aprobado) reciben True/False
        oid = 0

        def dump(self, obj):
            return b"1" if obj else b"0"

    class _IsoTextDumper(Dumper):            # sqlite3 guardaba datetime/date como texto ISO
        oid = 0

        def dump(self, obj):
            text = obj.isoformat(" ") if isinstance(obj, datetime) else obj.isoformat()
            return text.encode("utf-8")

    conn.adapters.register_dumper(bool, _BoolAsIntDumper)
    conn.adapters.register_dumper(datetime, _IsoTextDumper)
    conn.adapters.register_dumper(date, _IsoTextDumper)
    conn.adapters.register_loader("numeric", FloatLoader)   # AVG/ROUND devuelven float, no Decimal


def _get_pg_pool():
    global _pg_pool
    if _pg_pool is None:
        with _pg_pool_lock:
            if _pg_pool is None:
                from psycopg.conninfo import make_conninfo
                from psycopg.rows import dict_row
                from psycopg_pool import ConnectionPool
                from config import PG_DB, PG_HOST, PG_PASSWORD, PG_POOL_MAX, PG_PORT, PG_SCHEMA, PG_USER

                conninfo = make_conninfo(
                    host=PG_HOST, port=PG_PORT, dbname=PG_DB, user=PG_USER, password=PG_PASSWORD,
                    application_name="agente-g1-formacion",
                    options=f"-c search_path={PG_SCHEMA},public -c lock_timeout=30000",
                )
                _pg_pool = ConnectionPool(
                    conninfo,
                    min_size=1,
                    max_size=max(PG_POOL_MAX, 2),
                    kwargs={"row_factory": dict_row, "autocommit": True},
                    configure=_pg_configure,
                    name="g1",
                    open=True,
                )
    return _pg_pool


@contextmanager
def _get_pg_connection() -> Generator[_PGConnection, None, None]:
    with _get_pg_pool().connection() as raw:
        conn = _PGConnection(raw)
        try:
            yield conn
            conn.commit()
        except Exception as exc:
            conn.rollback()
            logger.error(f"Error en transacción PostgreSQL: {exc}")
            raise


# ==============================================================================
# CONEXIÓN (despacho por motor)
# ==============================================================================
# Tablas cuya historia puede leerse desde el PostgreSQL compartido (demo.core_training*) en lugar de las propias.
_TABLAS_DEMO = {"usuarios", "formaciones", "formacion_usuario", "respuestas_formulario"}


def fuente(tabla: str) -> str:
    """Nombre a usar en las LECTURAS analíticas de ``tabla``.

    Con G1_TRAINING_SOURCE=demo devuelve la vista ``v_demo_<tabla>`` (misma forma que la tabla del agente, datos en
    demo.auth_user / core_userprofile / core_training / core_trainingassignment / core_trainingexamattempt).
    Las escrituras siempre van a las tablas propias: la base de datos las publica en demo con triggers.
    """
    if tabla not in _TABLAS_DEMO:
        raise ValueError(f"tabla sin fuente alternativa: {tabla}")
    return f"v_demo_{tabla}" if G1_TRAINING_SOURCE == "demo" else tabla


def fuente_bd() -> str:
    """Etiqueta del origen de datos para las respuestas de las herramientas."""
    if G1_TRAINING_SOURCE == "demo":
        return "postgresql_compartido_demo.core_training"
    return "postgresql_formacion_g1" if DB_ENGINE == "postgres" else "sqlite_local"


@contextmanager
def get_db_connection() -> Generator[Any, None, None]:
    if DB_ENGINE == "postgres":
        with _get_pg_connection() as conn:
            yield conn
        return
    with _get_sqlite_connection() as conn:
        yield conn


@contextmanager
def _get_sqlite_connection() -> Generator[sqlite3.Connection, None, None]:
    conn = sqlite3.connect(str(DB_PATH), timeout=30.0, check_same_thread=False)
    conn.row_factory = dict_factory
    conn.execute("PRAGMA foreign_keys = ON;")
    conn.execute("PRAGMA journal_mode = WAL;")
    conn.execute("PRAGMA busy_timeout = 30000;")
    try:
        yield conn
        conn.commit()
    except Exception as exc:
        conn.rollback()
        logger.error(f"Error en transacción SQLite: {exc}")
        raise
    finally:
        conn.close()

def _ensure_column(cursor: Any, table: str, column: str, definition: str):
    """Agrega una columna de forma idempotente si la tabla existente aún no la tiene."""
    if DB_ENGINE == "postgres":
        cols = {
            row["column_name"]
            for row in cursor.execute(
                "SELECT column_name FROM information_schema.columns WHERE table_schema = current_schema() AND table_name = ?",
                (table,),
            ).fetchall()
        }
        definition = definition.replace("REAL", "DOUBLE PRECISION")
    else:
        cols = {row["name"] for row in cursor.execute(f"PRAGMA table_info({table})").fetchall()}
    if column not in cols:
        cursor.execute(f"ALTER TABLE {table} ADD COLUMN {column} {definition}")


def _ensure_columns(cursor: Any):
    """Migraciones seguras de columnas añadidas después de la versión inicial (ambos motores)."""
    _ensure_column(cursor, "usuarios", "sede", "TEXT DEFAULT 'Sede Central'")
    _ensure_column(cursor, "usuarios", "modalidad_contrato", "TEXT DEFAULT 'Docente'")
    _ensure_column(cursor, "respuestas_formulario", "fase_evaluacion", "TEXT DEFAULT 'post'")
    _ensure_column(cursor, "formacion_usuario", "periodo_anio", "INTEGER NOT NULL DEFAULT 2026")
    _ensure_column(cursor, "evidencias", "periodo_anio", "INTEGER NOT NULL DEFAULT 2026")
    _ensure_column(cursor, "evaluaciones_control", "periodo_anio", "INTEGER NOT NULL DEFAULT 2026")
    _ensure_column(cursor, "correos_enviados", "periodo_anio", "INTEGER NOT NULL DEFAULT 2026")
    _ensure_column(cursor, "matriculas_lms_mock", "periodo_anio", "INTEGER NOT NULL DEFAULT 2026")
    _ensure_column(cursor, "formularios_capacitacion", "puntaje_minimo", "REAL NOT NULL DEFAULT 70.0")
    _ensure_column(cursor, "formularios_capacitacion", "incidente_origen_id", "TEXT")
    _ensure_column(cursor, "formularios_capacitacion", "periodo_anio", "INTEGER NOT NULL DEFAULT 2026")
    _ensure_column(cursor, "eventos_calendario", "ics_evidencia_id", "TEXT")
    _ensure_column(cursor, "eventos_calendario", "asistencias_json", "TEXT NOT NULL DEFAULT '[]'")
    _ensure_column(cursor, "eventos_calendario", "periodo_anio", "INTEGER NOT NULL DEFAULT 2026")


def init_schema():
    """Crea (si faltan) las 17 tablas del agente en el motor configurado. Idempotente."""
    if DB_ENGINE == "postgres":
        _init_schema_postgres()
    else:
        _init_schema_sqlite()


def _init_schema_postgres():
    ddl = SCHEMA_POSTGRES_FILE.read_text(encoding="utf-8")
    with get_db_connection() as conn:
        # El DDL no lleva parámetros: se envía tal cual (sin traducción de marcadores).
        conn._begin()
        conn._raw.execute(ddl)
        _ensure_columns(conn.cursor())


def _init_schema_sqlite():
    with get_db_connection() as conn:
        cursor = conn.cursor()

        # 1. Usuarios
        cursor.execute("""
        CREATE TABLE IF NOT EXISTS usuarios (
            id TEXT PRIMARY KEY,
            email TEXT UNIQUE NOT NULL,
            password_hash TEXT NOT NULL,
            nombre TEXT NOT NULL,
            rol TEXT NOT NULL CHECK(rol IN ('docente', 'administrativo', 'jefe', 'admin', 'auditor')),
            facultad TEXT,
            departamento TEXT,
            sede TEXT DEFAULT 'Sede Central',
            modalidad_contrato TEXT DEFAULT 'Docente',
            activo INTEGER DEFAULT 1,
            created_at TEXT NOT NULL
        );
        """)

        # 2. Formaciones
        cursor.execute("""
        CREATE TABLE IF NOT EXISTS formaciones (
            id TEXT PRIMARY KEY,
            titulo TEXT NOT NULL,
            descripcion TEXT,
            obligatoria_para TEXT,
            duracion_minutos INTEGER DEFAULT 60,
            control_iso TEXT NOT NULL,
            created_at TEXT NOT NULL
        );
        """)

        # 3. Formación - Usuario
        cursor.execute("""
        CREATE TABLE IF NOT EXISTS formacion_usuario (
            id TEXT PRIMARY KEY,
            user_id TEXT NOT NULL,
            formacion_id TEXT NOT NULL,
            estado TEXT NOT NULL CHECK(estado IN ('pendiente', 'completado', 'vencido', 'en_curso')),
            fecha_asignacion TEXT NOT NULL,
            fecha_completado TEXT,
            fecha_vencimiento TEXT,
            certificado_url TEXT,
            periodo_anio INTEGER NOT NULL DEFAULT 2026,
            FOREIGN KEY (user_id) REFERENCES usuarios(id) ON DELETE CASCADE,
            FOREIGN KEY (formacion_id) REFERENCES formaciones(id) ON DELETE CASCADE
        );
        """)

        # 4. Evidencias
        cursor.execute("""
        CREATE TABLE IF NOT EXISTS evidencias (
            id TEXT PRIMARY KEY,
            user_id TEXT,
            tipo TEXT NOT NULL,
            control_iso TEXT NOT NULL,
            archivo_url TEXT NOT NULL,
            hash_sha256 TEXT NOT NULL,
            periodo_anio INTEGER NOT NULL DEFAULT 2026,
            created_at TEXT NOT NULL,
            FOREIGN KEY (user_id) REFERENCES usuarios(id) ON DELETE SET NULL
        );
        """)

        # 5. Evaluaciones y Dictámenes de Control (ISO 27701 Cláusula 7.2.d)
        cursor.execute("""
        CREATE TABLE IF NOT EXISTS evaluaciones_control (
            id TEXT PRIMARY KEY,
            solicitante_id TEXT NOT NULL,
            nombre_caso TEXT NOT NULL,
            alcance_json TEXT NOT NULL,
            resultado_json TEXT NOT NULL,
            periodo_anio INTEGER NOT NULL DEFAULT 2026,
            created_at TEXT NOT NULL
        );
        """)

        # 6. Conversaciones
        cursor.execute("""
        CREATE TABLE IF NOT EXISTS conversaciones (
            id TEXT PRIMARY KEY,
            user_id TEXT NOT NULL,
            titulo TEXT NOT NULL,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            FOREIGN KEY (user_id) REFERENCES usuarios(id) ON DELETE CASCADE
        );
        """)

        # 7. Mensajes
        cursor.execute("""
        CREATE TABLE IF NOT EXISTS mensajes (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            conversacion_id TEXT NOT NULL,
            rol TEXT NOT NULL CHECK(rol IN ('user', 'assistant', 'system')),
            contenido TEXT NOT NULL,
            created_at TEXT NOT NULL,
            FOREIGN KEY (conversacion_id) REFERENCES conversaciones(id) ON DELETE CASCADE
        );
        """)

        # 8. Audit Log
        cursor.execute("""
        CREATE TABLE IF NOT EXISTS audit_log (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id TEXT,
            accion TEXT NOT NULL,
            detalle TEXT,
            created_at TEXT NOT NULL
        );
        """)

        # 9. Correos Enviados
        cursor.execute("""
        CREATE TABLE IF NOT EXISTS correos_enviados (
            id TEXT PRIMARY KEY,
            lote_id TEXT,
            remitente_user_id TEXT,
            destinatario_user_id TEXT,
            destinatario_email TEXT NOT NULL,
            asunto TEXT NOT NULL,
            cuerpo TEXT NOT NULL,
            enviado_at TEXT NOT NULL,
            hash_sha256 TEXT NOT NULL,
            periodo_anio INTEGER NOT NULL DEFAULT 2026
        );
        """)

        # 10. Matrículas LMS Mock
        cursor.execute("""
        CREATE TABLE IF NOT EXISTS matriculas_lms_mock (
            id TEXT PRIMARY KEY,
            user_id TEXT NOT NULL,
            curso_id TEXT NOT NULL,
            matriculado_at TEXT NOT NULL,
            estado TEXT NOT NULL DEFAULT 'inscrito',
            periodo_anio INTEGER NOT NULL DEFAULT 2026
        );
        """)

        # 11. Acciones Pendientes (Human Approval)
        cursor.execute("""
        CREATE TABLE IF NOT EXISTS acciones_pendientes (
            id TEXT PRIMARY KEY,
            conversacion_id TEXT NOT NULL,
            tipo_accion TEXT NOT NULL,
            payload_json TEXT NOT NULL,
            created_at TEXT NOT NULL,
            expira_at TEXT,
            FOREIGN KEY (conversacion_id) REFERENCES conversaciones(id) ON DELETE CASCADE
        );
        """)

        # 12. Formularios de Capacitación
        cursor.execute("""
        CREATE TABLE IF NOT EXISTS formularios_capacitacion (
            id TEXT PRIMARY KEY,
            titulo TEXT NOT NULL,
            descripcion TEXT,
            curso_id TEXT,
            preguntas_json TEXT NOT NULL,
            destinatarios_json TEXT NOT NULL,
            estado TEXT NOT NULL DEFAULT 'borrador',
            puntaje_minimo REAL NOT NULL DEFAULT 70.0,
            incidente_origen_id TEXT,
            periodo_anio INTEGER NOT NULL DEFAULT 2026,
            created_at TEXT NOT NULL
        );
        """)

        # 13. Eventos y Recordatorios de Calendario
        cursor.execute("""
        CREATE TABLE IF NOT EXISTS eventos_calendario (
            id TEXT PRIMARY KEY,
            titulo TEXT NOT NULL,
            fecha_inicio TEXT NOT NULL,
            duracion_minutos INTEGER DEFAULT 60,
            descripcion TEXT,
            asistentes_json TEXT NOT NULL,
            ubicacion TEXT,
            enlace_reunion TEXT,
            estado TEXT NOT NULL DEFAULT 'programado',
            ics_evidencia_id TEXT,
            asistencias_json TEXT NOT NULL DEFAULT '[]',
            periodo_anio INTEGER NOT NULL DEFAULT 2026,
            created_at TEXT NOT NULL
        );
        """)

        # 14. Invitaciones Nominales a Formularios (Token único por persona)
        cursor.execute("""
        CREATE TABLE IF NOT EXISTS invitaciones_formulario (
            id TEXT PRIMARY KEY,
            form_id TEXT NOT NULL,
            user_id TEXT NOT NULL,
            email_destino TEXT NOT NULL,
            token_acceso TEXT UNIQUE NOT NULL,
            estado TEXT NOT NULL DEFAULT 'pendiente' CHECK(estado IN ('pendiente', 'respondido', 'expirado')),
            enviado_at TEXT NOT NULL,
            respondido_at TEXT,
            FOREIGN KEY (form_id) REFERENCES formularios_capacitacion(id) ON DELETE CASCADE,
            FOREIGN KEY (user_id) REFERENCES usuarios(id) ON DELETE CASCADE
        );
        """)

        # 15. Respuestas de Formularios (Evidencia nominal calificada)
        cursor.execute("""
        CREATE TABLE IF NOT EXISTS respuestas_formulario (
            id TEXT PRIMARY KEY,
            form_id TEXT NOT NULL,
            user_id TEXT NOT NULL,
            invitacion_id TEXT,
            respuestas_json TEXT NOT NULL,
            puntaje_obtenido REAL NOT NULL,
            puntaje_minimo REAL NOT NULL DEFAULT 70.0,
            aprobado INTEGER NOT NULL CHECK(aprobado IN (0, 1)),
            indice_percepcion REAL,
            fase_evaluacion TEXT DEFAULT 'post',
            periodo_anio INTEGER NOT NULL DEFAULT 2026,
            hash_sha256 TEXT NOT NULL,
            submitted_at TEXT NOT NULL,
            FOREIGN KEY (form_id) REFERENCES formularios_capacitacion(id) ON DELETE CASCADE,
            FOREIGN KEY (user_id) REFERENCES usuarios(id) ON DELETE CASCADE,
            FOREIGN KEY (invitacion_id) REFERENCES invitaciones_formulario(id) ON DELETE SET NULL
        );
        """)

        # 16. Asistencias Nominales a Eventos de Calendario
        cursor.execute("""
        CREATE TABLE IF NOT EXISTS asistencias_evento (
            id TEXT PRIMARY KEY,
            evento_id TEXT NOT NULL,
            user_id TEXT NOT NULL,
            email_asistente TEXT NOT NULL,
            token_acceso TEXT UNIQUE NOT NULL,
            estado TEXT NOT NULL DEFAULT 'convocado' CHECK(estado IN ('convocado', 'asistio', 'ausente')),
            confirmado_at TEXT,
            hash_sha256 TEXT,
            FOREIGN KEY (evento_id) REFERENCES eventos_calendario(id) ON DELETE CASCADE,
            FOREIGN KEY (user_id) REFERENCES usuarios(id) ON DELETE CASCADE
        );
        """)

        # 17. Campañas de Integración PIMS (Incidentes G8 / Auditorías / Riesgos)
        cursor.execute("""
        CREATE TABLE IF NOT EXISTS campanas_incidente (
            id TEXT PRIMARY KEY,
            trace_id TEXT NOT NULL,
            origen_agente TEXT NOT NULL,
            tipo_evento TEXT NOT NULL,
            referencia_id TEXT NOT NULL,
            periodo_anio INTEGER NOT NULL DEFAULT 2026,
            severidad TEXT NOT NULL,
            riesgo_escala_iso INTEGER,
            controles_iso_json TEXT NOT NULL,
            estamentos_json TEXT NOT NULL,
            lecciones_aprendidas TEXT NOT NULL,
            plan_capacitacion_json TEXT NOT NULL,
            diagnostico_brecha_json TEXT NOT NULL,
            formulario_id TEXT,
            evaluacion_control_id TEXT,
            estado TEXT NOT NULL DEFAULT 'pendiente_despacho',
            created_at TEXT NOT NULL
        );
        """)

        # Migraciones seguras para bases de datos ya creadas
        _ensure_columns(cursor)

        conn.commit()

def registrar_audit(user_id: str | None, accion: str, detalle: Any):
    try:
        detalle_str = json.dumps(detalle, ensure_ascii=False) if isinstance(detalle, (dict, list)) else str(detalle)
        now = datetime.now().isoformat()
        with get_db_connection() as conn:
            conn.execute(
                "INSERT INTO audit_log (user_id, accion, detalle, created_at) VALUES (?, ?, ?, ?)",
                (user_id, accion, detalle_str, now)
            )
    except Exception as e:
        logger.error(f"Error registrando en audit_log: {e}")
