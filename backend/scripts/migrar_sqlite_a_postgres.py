"""Migra una base SQLite del Agente G1 (agente.db) al esquema PostgreSQL ``formacion_g1``.

Uso (desde backend/):
    python scripts/migrar_sqlite_a_postgres.py --sqlite agente.db --dry-run
    python scripts/migrar_sqlite_a_postgres.py --sqlite agente.db --verify
    python scripts/migrar_sqlite_a_postgres.py --sqlite agente.db --dsn "postgresql://agente_g1:...@localhost/gestitel"

Destino: variables PG_HOST, PG_PORT, PG_DB, PG_USER, PG_PASSWORD, PG_SCHEMA (o --dsn / --schema).

Garantías:
- Orden topológico por llaves foráneas (17 tablas) y una transacción atómica por tabla.
- Idempotente: ``INSERT ... ON CONFLICT (id) DO NOTHING`` (una 2.ª corrida inserta 0 filas).
- Sincroniza las secuencias IDENTITY de ``mensajes`` y ``audit_log`` con MAX(id).
- ``--dry-run`` no escribe: informa filas nuevas y conflictos de id con contenido distinto.
- ``--verify`` compara conteos (sqlite <= pg) y los hash SHA-256 fila a fila, y ejecuta las
  invariantes de negocio de ``seed_data._validate()`` sobre PostgreSQL.
"""
from __future__ import annotations

import argparse
import os
import sqlite3
import sys
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[1]

# Orden topológico (cada nivel solo depende de niveles anteriores).
TABLE_LEVELS: list[list[str]] = [
    ["usuarios", "formaciones"],
    ["formacion_usuario", "evidencias", "evaluaciones_control", "conversaciones", "audit_log",
     "correos_enviados", "matriculas_lms_mock", "formularios_capacitacion", "eventos_calendario",
     "campanas_incidente"],
    ["mensajes", "acciones_pendientes", "invitaciones_formulario", "asistencias_evento"],
    ["respuestas_formulario"],
]
TABLES: list[str] = [t for level in TABLE_LEVELS for t in level]
IDENTITY_TABLES = ("mensajes", "audit_log")
HASHED_TABLES = ("evidencias", "correos_enviados", "respuestas_formulario", "asistencias_evento")


def _pg_connect(args):
    import psycopg

    if args.dsn:
        conn = psycopg.connect(args.dsn, options=f"-c search_path={args.schema},public")
    else:
        conn = psycopg.connect(
            host=os.getenv("PG_HOST", "localhost"), port=int(os.getenv("PG_PORT", "5432")),
            dbname=os.getenv("PG_DB", "gestitel"), user=os.getenv("PG_USER", "agente_g1"),
            password=os.getenv("PG_PASSWORD", ""), options=f"-c search_path={args.schema},public",
        )
    return conn


def _sqlite_columns(sq: sqlite3.Connection, table: str) -> list[str]:
    return [r[1] for r in sq.execute(f"PRAGMA table_info({table})").fetchall()]


def _pg_columns(pg, schema: str, table: str) -> list[str]:
    rows = pg.execute(
        "SELECT column_name FROM information_schema.columns WHERE table_schema = %s AND table_name = %s "
        "ORDER BY ordinal_position", (schema, table)).fetchall()
    return [r[0] for r in rows]


def _sqlite_has_table(sq: sqlite3.Connection, table: str) -> bool:
    return sq.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (table,)).fetchone() is not None


def _count(conn, table: str) -> int:
    return conn.execute(f"SELECT count(*) FROM {table}").fetchone()[0]


def migrate(sq, pg, schema: str, dry_run: bool) -> int:
    total_new = 0
    print(f"{'tabla':<26}{'sqlite':>8}{'nuevas':>8}{'conflictos':>12}")
    for table in TABLES:
        if not _sqlite_has_table(sq, table):
            print(f"{table:<26}{'(no existe en SQLite)':>28}")
            continue
        pg_cols = _pg_columns(pg, schema, table)
        if not pg_cols:
            raise SystemExit(f"La tabla {schema}.{table} no existe en PostgreSQL: aplique primero el esquema "
                             "(migración 004_g1_formacion_schema.sql o init_schema()).")
        cols = [c for c in _sqlite_columns(sq, table) if c in pg_cols]
        rows = sq.execute(f"SELECT {', '.join(cols)} FROM {table}").fetchall()
        existing = {r[0] for r in pg.execute(f"SELECT id FROM {table}").fetchall()}
        id_idx = cols.index("id")
        new_rows = [r for r in rows if _norm_id(r[id_idx], table) not in existing]
        conflicts = 0
        if existing:
            src_by_id = {_norm_id(r[id_idx], table): r for r in rows}
            ids = [i for i in src_by_id if i in existing]
            if ids:
                pg_rows = pg.execute(f"SELECT {', '.join(cols)} FROM {table} WHERE id = ANY(%s)", (ids,)).fetchall()
                for pr in pg_rows:
                    sr = src_by_id[pr[id_idx]]
                    if [_cmp(v) for v in pr] != [_cmp(v) for v in sr]:
                        conflicts += 1
        print(f"{table:<26}{len(rows):>8}{len(new_rows):>8}{conflicts:>12}")
        if conflicts:
            print(f"   ! {conflicts} id(s) ya existen en PostgreSQL con contenido distinto: se conservan los de "
                  "PostgreSQL (ON CONFLICT DO NOTHING).")
        total_new += len(new_rows)
        if dry_run or not new_rows:
            continue
        placeholders = ", ".join(["%s"] * len(cols))
        sql = (f"INSERT INTO {table} ({', '.join(cols)}) VALUES ({placeholders}) "
               f"ON CONFLICT (id) DO NOTHING")
        with pg.transaction():                       # atómico por tabla
            with pg.cursor() as cur:
                cur.executemany(sql, new_rows)
    if not dry_run:
        for table in IDENTITY_TABLES:
            pg.execute(
                f"SELECT setval(pg_get_serial_sequence('{schema}.{table}', 'id'), "
                f"COALESCE((SELECT MAX(id) FROM {table}), 1), (SELECT MAX(id) FROM {table}) IS NOT NULL)")
    return total_new


def _norm_id(value, table: str):
    return int(value) if table in IDENTITY_TABLES else value


def _cmp(value):
    """Normaliza para comparar: SQLite guarda REAL/INTEGER, PostgreSQL puede devolver float/int."""
    if isinstance(value, float) and value.is_integer():
        return int(value)
    return value


def verify(sq, pg, schema: str, business_checks: bool) -> bool:
    ok = True
    print("\n[verify] conteos y hashes SHA-256")
    for table in TABLES:
        if not _sqlite_has_table(sq, table):
            continue
        s_count, p_count = _count(sq, table), _count(pg, table)
        status = "OK" if s_count <= p_count else "FALLA"
        ok &= s_count <= p_count
        extra = ""
        if table in HASHED_TABLES:
            src = dict(sq.execute(f"SELECT id, hash_sha256 FROM {table}").fetchall())
            dst = dict(pg.execute(f"SELECT id, hash_sha256 FROM {table}").fetchall())
            bad = [i for i, h in src.items() if dst.get(i) != h]
            extra = f" | hashes distintos: {len(bad)}"
            if bad:
                ok = False
                status = "FALLA"
        print(f"   {table:<26} sqlite={s_count:<6} pg={p_count:<6} {status}{extra}")
    for table in IDENTITY_TABLES:
        last = pg.execute(
            f"SELECT last_value FROM {pg_seq_name(pg, schema, table)}").fetchone()[0]
        mx = pg.execute(f"SELECT COALESCE(MAX(id), 0) FROM {table}").fetchone()[0]
        seq_ok = last >= mx
        ok &= seq_ok
        print(f"   secuencia {table:<16} last_value={last} max(id)={mx} {'OK' if seq_ok else 'FALLA'}")
    if business_checks:
        print("\n[verify] invariantes de negocio seed_data._validate() sobre PostgreSQL")
        try:
            sys.path.insert(0, str(BACKEND_DIR))
            from seed_data import _validate
            res = _validate()
            print(f"   OK: {res['usuarios_activos']} usuarios activos, {res['asignaciones']} asignaciones, "
                  f"cumplimiento {res['matriz']['kpis']['cumplimiento_global_pct']}%")
        except Exception as exc:  # noqa: BLE001
            ok = False
            print(f"   FALLA: {exc}")
    return ok


def pg_seq_name(pg, schema: str, table: str) -> str:
    return pg.execute("SELECT pg_get_serial_sequence(%s, 'id')", (f"{schema}.{table}",)).fetchone()[0]


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--sqlite", default=str(BACKEND_DIR / "agente.db"), help="ruta del agente.db de origen")
    ap.add_argument("--dsn", default="", help="DSN PostgreSQL (si no, variables PG_*)")
    ap.add_argument("--schema", default=os.getenv("PG_SCHEMA", "formacion_g1"))
    ap.add_argument("--dry-run", action="store_true", help="no escribe; solo informa")
    ap.add_argument("--verify", action="store_true", help="verifica conteos, hashes e invariantes tras migrar")
    ap.add_argument("--skip-business-checks", action="store_true",
                    help="omite seed_data._validate() (útil con datos reales que no son la demo sembrada)")
    args = ap.parse_args()

    if not Path(args.sqlite).is_file():
        print(f"No existe la base SQLite de origen: {args.sqlite}")
        return 2
    # Las invariantes de negocio leen PostgreSQL a través de db.py.
    os.environ["DB_ENGINE"] = "postgres"
    os.environ["PG_SCHEMA"] = args.schema

    sq = sqlite3.connect(args.sqlite)
    pg = _pg_connect(args)
    pg.autocommit = True
    try:
        print(f"[migrar] {args.sqlite} -> PostgreSQL esquema {args.schema}{' (DRY-RUN)' if args.dry_run else ''}")
        new = migrate(sq, pg, args.schema, args.dry_run)
        print(f"[migrar] filas {'a insertar' if args.dry_run else 'insertadas'}: {new}")
        if args.verify and not args.dry_run:
            if args.dsn:
                print("[verify] aviso: con --dsn, las invariantes de negocio usan las variables PG_* para conectarse.")
            if not verify(sq, pg, args.schema, not args.skip_business_checks):
                print("[verify] RESULTADO: FALLA")
                return 1
            print("[verify] RESULTADO: OK")
    finally:
        sq.close()
        pg.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
