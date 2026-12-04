import uuid
import logging
from datetime import datetime
from db import get_db_connection, registrar_audit

logger = logging.getLogger("mcp_lms")

def matricular(user_id: str, curso_id: str, periodo_anio: int = 2026) -> dict:
    """
    MCP LMS (Mock persistente):
    Inserta en `matriculas_lms_mock`, imprime payload en consola
    y registra en `audit_log` con accion='lms_matricular_mock'.
    """
    matricula_id = f"mat_{uuid.uuid4().hex[:10]}"
    now = datetime.now().isoformat()

    print("\n" + "-"*40)
    print(f"[MCP LMS Mock] Matriculando en LMS Moodle UNSA:")
    print(f"Usuario ID: {user_id} | Curso ID: {curso_id} | Matrícula ID: {matricula_id}")
    print("-"*40 + "\n")

    with get_db_connection() as conn:
        existing = conn.execute(
            "SELECT id FROM matriculas_lms_mock WHERE user_id = ? AND curso_id = ? AND periodo_anio = ?",
            (user_id, curso_id, periodo_anio)
        ).fetchone()
        if existing:
            matricula_id = existing["id"]
            conn.execute(
                "UPDATE matriculas_lms_mock SET estado = 'inscrito', matriculado_at = ? WHERE id = ?",
                (now, matricula_id)
            )
        else:
            conn.execute(
                """
                INSERT INTO matriculas_lms_mock (id, user_id, curso_id, matriculado_at, estado, periodo_anio)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (matricula_id, user_id, curso_id, now, "inscrito", periodo_anio)
            )

    registrar_audit(
        user_id=user_id,
        accion="lms_matricular_mock",
        detalle={"matricula_id": matricula_id, "curso_id": curso_id, "estado": "inscrito", "periodo_anio": periodo_anio}
    )

    return {
        "status": "success",
        "matricula_id": matricula_id,
        "user_id": user_id,
        "curso_id": curso_id,
        "estado": "inscrito",
        "periodo_anio": periodo_anio,
        "timestamp": now
    }


def actualizar_estado_lms(user_id: str, curso_id: str, nuevo_estado: str = "completado", periodo_anio: int = 2026) -> dict:
    """Actualiza o registra la finalización de un curso en el LMS Moodle UNSA."""
    now = datetime.now().isoformat()
    with get_db_connection() as conn:
        existing = conn.execute(
            "SELECT id FROM matriculas_lms_mock WHERE user_id = ? AND curso_id = ? AND periodo_anio = ?",
            (user_id, curso_id, periodo_anio)
        ).fetchone()
        if existing:
            mat_id = existing["id"]
            conn.execute(
                "UPDATE matriculas_lms_mock SET estado = ? WHERE id = ?",
                (nuevo_estado, mat_id)
            )
        else:
            mat_id = f"mat_{uuid.uuid4().hex[:10]}"
            conn.execute(
                """
                INSERT INTO matriculas_lms_mock (id, user_id, curso_id, matriculado_at, estado, periodo_anio)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (mat_id, user_id, curso_id, now, nuevo_estado, periodo_anio)
            )

    registrar_audit(
        user_id=user_id,
        accion="lms_actualizar_estado",
        detalle={"matricula_id": mat_id, "curso_id": curso_id, "estado": nuevo_estado, "periodo_anio": periodo_anio}
    )
    return {"status": "success", "matricula_id": mat_id, "curso_id": curso_id, "estado": nuevo_estado}
