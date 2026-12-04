import hashlib
import json
import logging
import uuid
from datetime import datetime
from typing import Any, Dict, List, Optional

from config import DEFAULT_PERIODO_ANIO, PUBLIC_FORMS_BASE_URL
from db import get_db_connection, registrar_audit
from exportador import generar_certificado_pdf
from mcp_externos.lms_mock import actualizar_estado_lms

logger = logging.getLogger("formularios_service")


def crear_invitaciones_y_links(
    form_id: str,
    destinatarios: List[str],
    base_url: str = PUBLIC_FORMS_BASE_URL,
) -> List[Dict[str, Any]]:
    """
    Crea o recupera invitaciones nominales con token único para cada destinatario
    de un formulario de capacitación, garantizando trazabilidad por persona.
    """
    if not destinatarios:
        return []

    now = datetime.now().isoformat()
    invitaciones: List[Dict[str, Any]] = []

    with get_db_connection() as conn:
        placeholders = ",".join(["?"] * len(destinatarios))
        users = conn.execute(
            f"SELECT id, nombre, email, rol, facultad FROM usuarios WHERE id IN ({placeholders}) OR email IN ({placeholders})",
            destinatarios + destinatarios,
        ).fetchall()

        for u in users:
            existing = conn.execute(
                "SELECT * FROM invitaciones_formulario WHERE form_id = ? AND user_id = ?",
                (form_id, u["id"]),
            ).fetchone()

            if existing:
                token = existing["token_acceso"]
                inv_id = existing["id"]
                estado = existing["estado"]
            else:
                inv_id = f"inv_{uuid.uuid4().hex[:10]}"
                token = uuid.uuid4().hex[:20]
                estado = "pendiente"
                conn.execute(
                    """
                    INSERT INTO invitaciones_formulario (
                        id, form_id, user_id, email_destino, token_acceso, estado, enviado_at
                    ) VALUES (?, ?, ?, ?, ?, 'pendiente', ?)
                    """,
                    (inv_id, form_id, u["id"], u["email"], token, now),
                )

            invitaciones.append({
                "invitacion_id": inv_id,
                "user_id": u["id"],
                "nombre": u["nombre"],
                "email": u["email"],
                "rol": u["rol"],
                "facultad": u["facultad"],
                "token_acceso": token,
                "estado": estado,
                "url_personalizada": f"{base_url}/evaluacion/{form_id}?token={token}",
            })

    return invitaciones


def _sanitize_questions(preguntas: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Elimina respuesta_correcta antes de enviar las preguntas al frontend."""
    sanitized = []
    for p in preguntas:
        copia = dict(p)
        copia.pop("respuesta_correcta", None)
        sanitized.append(copia)
    return sanitized


def obtener_formulario_para_responder(
    form_id: str,
    token: Optional[str] = None,
    user_id: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Resuelve el formulario y la identidad exacta de la persona que va a responder,
    ya sea mediante token único en la URL o mediante usuario autenticado.
    """
    with get_db_connection() as conn:
        form = conn.execute(
            "SELECT * FROM formularios_capacitacion WHERE id = ?",
            (form_id,),
        ).fetchone()
        if not form:
            raise ValueError(f"Formulario no encontrado: {form_id}")

        inv = None
        user = None

        if token:
            inv = conn.execute(
                "SELECT * FROM invitaciones_formulario WHERE form_id = ? AND token_acceso = ?",
                (form_id, token),
            ).fetchone()
            if not inv:
                raise PermissionError("El enlace de evaluación no es válido o no corresponde a este formulario.")
            user = conn.execute(
                "SELECT id, nombre, email, rol, facultad, departamento FROM usuarios WHERE id = ?",
                (inv["user_id"],),
            ).fetchone()
        elif user_id:
            user = conn.execute(
                "SELECT id, nombre, email, rol, facultad, departamento FROM usuarios WHERE id = ?",
                (user_id,),
            ).fetchone()
            if not user:
                raise PermissionError("Usuario no encontrado.")
            inv = conn.execute(
                "SELECT * FROM invitaciones_formulario WHERE form_id = ? AND user_id = ?",
                (form_id, user_id),
            ).fetchone()
            if not inv and form["estado"] == "activo":
                inv_id = f"inv_{uuid.uuid4().hex[:10]}"
                new_tok = uuid.uuid4().hex[:20]
                now = datetime.now().isoformat()
                conn.execute(
                    """
                    INSERT INTO invitaciones_formulario (
                        id, form_id, user_id, email_destino, token_acceso, estado, enviado_at
                    ) VALUES (?, ?, ?, ?, ?, 'pendiente', ?)
                    """,
                    (inv_id, form_id, user["id"], user["email"], new_tok, now),
                )
                inv = conn.execute("SELECT * FROM invitaciones_formulario WHERE id = ?", (inv_id,)).fetchone()
        else:
            raise PermissionError("Se requiere token de invitación o sesión autenticada para responder.")

        prev_resp = conn.execute(
            "SELECT * FROM respuestas_formulario WHERE form_id = ? AND user_id = ? ORDER BY submitted_at DESC LIMIT 1",
            (form_id, user["id"]),
        ).fetchone()

        cert_ev = None
        if prev_resp and prev_resp["aprobado"] == 1 and form.get("curso_id"):
            cert_ev = conn.execute(
                """
                SELECT id, archivo_url, hash_sha256 FROM evidencias
                WHERE user_id = ? AND tipo = 'certificado_pdf'
                ORDER BY created_at DESC LIMIT 1
                """,
                (user["id"],),
            ).fetchone()

    preguntas_raw = json.loads(form["preguntas_json"]) if form.get("preguntas_json") else []
    resultado_previo = None
    if prev_resp:
        resultado_previo = {
            "respuesta_id": prev_resp["id"],
            "puntaje_obtenido": prev_resp["puntaje_obtenido"],
            "puntaje_minimo": prev_resp["puntaje_minimo"],
            "aprobado": bool(prev_resp["aprobado"]),
            "indice_percepcion": prev_resp["indice_percepcion"],
            "hash_sha256": prev_resp["hash_sha256"],
            "submitted_at": prev_resp["submitted_at"],
            "detalle": json.loads(prev_resp["respuestas_json"]),
            "certificado_download_url": f"/evidencias/{cert_ev['id']}/descargar" if cert_ev else None,
        }

    return {
        "status": "success",
        "formulario": {
            "id": form["id"],
            "titulo": form["titulo"],
            "descripcion": form["descripcion"],
            "curso_id": form["curso_id"],
            "estado": form["estado"],
            "puntaje_minimo": form.get("puntaje_minimo", 70.0),
            "periodo_anio": form.get("periodo_anio", DEFAULT_PERIODO_ANIO),
            "preguntas": _sanitize_questions(preguntas_raw),
        },
        "evaluado": user,
        "token_acceso": inv["token_acceso"] if inv else None,
        "ya_respondido": bool(prev_resp) or (inv is not None and inv["estado"] == "respondido"),
        "resultado_previo": resultado_previo,
    }


def registrar_respuesta_formulario(
    form_id: str,
    respuestas_usuario: Dict[str, Any],
    token: Optional[str] = None,
    user_id: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Registra la respuesta nominal de una persona, califica automáticamente,
    persiste con hash SHA-256, y si aprueba cierra el curso en SQLite/LMS y emite certificado PDF real.
    """
    info = obtener_formulario_para_responder(form_id=form_id, token=token, user_id=user_id)
    if info["ya_respondido"]:
        return {
            "status": "already_submitted",
            "message": "Esta evaluación ya fue enviada previamente por este usuario.",
            "resultado": info["resultado_previo"],
            "evaluado": info["evaluado"],
        }

    evaluado = info["evaluado"]
    uid = evaluado["id"]
    tok = info["token_acceso"]

    with get_db_connection() as conn:
        form = conn.execute("SELECT * FROM formularios_capacitacion WHERE id = ?", (form_id,)).fetchone()
        inv = conn.execute(
            "SELECT * FROM invitaciones_formulario WHERE form_id = ? AND user_id = ?",
            (form_id, uid),
        ).fetchone()
        curso = (
            conn.execute("SELECT * FROM formaciones WHERE id = ?", (form["curso_id"],)).fetchone()
            if form.get("curso_id")
            else None
        )

    preguntas_raw = json.loads(form["preguntas_json"]) if form.get("preguntas_json") else []
    min_score = float(form.get("puntaje_minimo") or 70.0)
    periodo = int(form.get("periodo_anio") or DEFAULT_PERIODO_ANIO)

    detalle_respuestas = []
    total_gradables = 0
    correctas = 0
    escala_vals = []

    for idx, q in enumerate(preguntas_raw):
        qid = q.get("id") or f"p{idx+1}"
        # Soporta mapeo por ID de pregunta o por índice string
        val = respuestas_usuario.get(qid)
        if val is None:
            val = respuestas_usuario.get(str(idx))

        tipo = q.get("tipo", "opcion_multiple")
        if tipo == "opcion_multiple" and q.get("respuesta_correcta"):
            total_gradables += 1
            correcta = q["respuesta_correcta"]
            es_ok = str(val).strip() == str(correcta).strip()
            if es_ok:
                correctas += 1
            detalle_respuestas.append({
                "pregunta_id": qid,
                "pregunta": q["pregunta"],
                "tipo": tipo,
                "respuesta_usuario": val,
                "respuesta_correcta": correcta,
                "es_correcta": es_ok,
                "control_iso": q.get("control_iso", "A.3.17"),
            })
        elif tipo == "escala":
            try:
                num = float(val) if val is not None else None
            except (TypeError, ValueError):
                num = None
            if num is not None:
                escala_vals.append(num)
            detalle_respuestas.append({
                "pregunta_id": qid,
                "pregunta": q["pregunta"],
                "tipo": tipo,
                "respuesta_usuario": num,
                "es_correcta": None,
                "control_iso": q.get("control_iso", "A.3.17"),
            })
        else:
            detalle_respuestas.append({
                "pregunta_id": qid,
                "pregunta": q["pregunta"],
                "tipo": tipo,
                "respuesta_usuario": val,
                "es_correcta": None,
                "control_iso": q.get("control_iso", "A.3.17"),
            })

    puntaje = round((correctas / total_gradables * 100.0), 1) if total_gradables > 0 else 100.0
    aprobado = 1 if puntaje >= min_score else 0
    percepcion = round(sum(escala_vals) / len(escala_vals), 2) if escala_vals else None

    now = datetime.now().isoformat()
    today = datetime.now().strftime("%Y-%m-%d")
    resp_id = f"resp_{uuid.uuid4().hex[:10]}"
    resp_json = json.dumps(detalle_respuestas, ensure_ascii=False)
    hash_sha256 = hashlib.sha256(f"RESP|{form_id}|{uid}|{puntaje}|{now}".encode("utf-8")).hexdigest()

    with get_db_connection() as conn:
        conn.execute(
            """
            INSERT INTO respuestas_formulario (
                id, form_id, user_id, invitacion_id, respuestas_json, puntaje_obtenido,
                puntaje_minimo, aprobado, indice_percepcion, periodo_anio, hash_sha256, submitted_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                resp_id, form_id, uid, inv["id"] if inv else None, resp_json,
                puntaje, min_score, aprobado, percepcion, periodo, hash_sha256, now,
            ),
        )
        if inv:
            conn.execute(
                "UPDATE invitaciones_formulario SET estado = 'respondido', respondido_at = ? WHERE id = ?",
                (now, inv["id"]),
            )
        elif tok:
            conn.execute(
                "UPDATE invitaciones_formulario SET estado = 'respondido', respondido_at = ? WHERE token_acceso = ?",
                (now, tok),
            )

    certificado_info = None
    if aprobado == 1 and curso:
        certificado_info = generar_certificado_pdf(
            user=evaluado,
            curso=curso,
            nota=puntaje,
            anio=periodo,
            fecha_emision=today,
        )
        cert_url = certificado_info["download_url"]
        with get_db_connection() as conn:
            asig = conn.execute(
                """
                SELECT id FROM formacion_usuario
                WHERE user_id = ? AND formacion_id = ? AND periodo_anio = ?
                """,
                (uid, curso["id"], periodo),
            ).fetchone()
            if asig:
                conn.execute(
                    """
                    UPDATE formacion_usuario
                    SET estado = 'completado', fecha_completado = ?, certificado_url = ?
                    WHERE id = ?
                    """,
                    (today, cert_url, asig["id"]),
                )
            else:
                conn.execute(
                    """
                    INSERT INTO formacion_usuario (
                        id, user_id, formacion_id, estado, fecha_asignacion, fecha_completado,
                        fecha_vencimiento, certificado_url, periodo_anio
                    ) VALUES (?, ?, ?, 'completado', ?, ?, ?, ?, ?)
                    """,
                    (
                        f"fu_{uuid.uuid4().hex[:8]}", uid, curso["id"], today, today,
                        today, cert_url, periodo,
                    ),
                )
        actualizar_estado_lms(user_id=uid, curso_id=curso["id"], nuevo_estado="completado", periodo_anio=periodo)

    registrar_audit(
        user_id=uid,
        accion="responder_formulario_capacitacion",
        detalle={
            "form_id": form_id,
            "respuesta_id": resp_id,
            "puntaje": puntaje,
            "aprobado": bool(aprobado),
            "curso_cerrado": curso["id"] if (aprobado == 1 and curso) else None,
            "hash_sha256": hash_sha256,
        },
    )

    return {
        "status": "success",
        "evaluado": evaluado,
        "resultado": {
            "respuesta_id": resp_id,
            "puntaje_obtenido": puntaje,
            "puntaje_minimo": min_score,
            "aprobado": bool(aprobado),
            "indice_percepcion": percepcion,
            "hash_sha256": hash_sha256,
            "submitted_at": now,
            "detalle": detalle_respuestas,
            "curso_completado": curso["titulo"] if (aprobado == 1 and curso) else None,
            "certificado": certificado_info,
            "certificado_download_url": certificado_info["download_url"] if certificado_info else None,
        },
    }


def obtener_resultados_formulario(form_id: str, base_url: str = PUBLIC_FORMS_BASE_URL) -> Dict[str, Any]:
    """Devuelve estadísticas completas y detalle nominal (quién respondió y quién falta) de un formulario."""
    with get_db_connection() as conn:
        form = conn.execute("SELECT * FROM formularios_capacitacion WHERE id = ?", (form_id,)).fetchone()
        if not form:
            raise ValueError(f"Formulario no encontrado: {form_id}")

        invitaciones = conn.execute(
            """
            SELECT inv.*, u.nombre, u.rol, u.facultad
            FROM invitaciones_formulario inv
            JOIN usuarios u ON inv.user_id = u.id
            WHERE inv.form_id = ?
            ORDER BY inv.estado ASC, u.nombre ASC
            """,
            (form_id,),
        ).fetchall()

        respuestas = conn.execute(
            """
            SELECT rf.*, u.nombre, u.email, u.rol, u.facultad
            FROM respuestas_formulario rf
            JOIN usuarios u ON rf.user_id = u.id
            WHERE rf.form_id = ?
            ORDER BY rf.submitted_at DESC
            """,
            (form_id,),
        ).fetchall()

    total_inv = len(invitaciones)
    total_resp = len(respuestas)
    aprobados = sum(1 for r in respuestas if r["aprobado"] == 1)
    tasa_part = round((total_resp / total_inv * 100), 1) if total_inv else 0.0
    tasa_aprob = round((aprobados / total_resp * 100), 1) if total_resp else 0.0
    prom = round(sum(r["puntaje_obtenido"] for r in respuestas) / total_resp, 1) if total_resp else 0.0

    # Desglose de aciertos por pregunta
    preguntas = json.loads(form["preguntas_json"]) if form.get("preguntas_json") else []
    stats_preguntas: Dict[str, Dict[str, Any]] = {}
    for q in preguntas:
        stats_preguntas[q["id"]] = {
            "pregunta_id": q["id"],
            "pregunta": q["pregunta"],
            "tipo": q.get("tipo", "opcion_multiple"),
            "control_iso": q.get("control_iso", "A.3.17"),
            "total": 0,
            "correctas": 0,
            "valores_escala": [],
        }

    for r in respuestas:
        det = json.loads(r["respuestas_json"])
        for d in det:
            st = stats_preguntas.get(d.get("pregunta_id"))
            if not st:
                continue
            st["total"] += 1
            if d.get("es_correcta") is True:
                st["correctas"] += 1
            if d.get("tipo") == "escala" and d.get("respuesta_usuario") is not None:
                st["valores_escala"].append(float(d["respuesta_usuario"]))

    resumen_preguntas = []
    for st in stats_preguntas.values():
        t = st["total"]
        item = {
            "pregunta_id": st["pregunta_id"],
            "pregunta": st["pregunta"],
            "tipo": st["tipo"],
            "control_iso": st["control_iso"],
            "total_respuestas": t,
            "tasa_acierto_pct": round(st["correctas"] / t * 100, 1) if (t and st["tipo"] == "opcion_multiple") else None,
            "promedio_escala": round(sum(st["valores_escala"]) / len(st["valores_escala"]), 2) if st["valores_escala"] else None,
        }
        resumen_preguntas.append(item)

    invitados_detalle = [
        {
            "user_id": inv["user_id"],
            "nombre": inv["nombre"],
            "email": inv["email_destino"],
            "rol": inv["rol"],
            "facultad": inv["facultad"],
            "estado": inv["estado"],
            "respondido_at": inv["respondido_at"],
            "enlace_personal": f"{base_url}/evaluacion/{form_id}?token={inv['token_acceso']}",
        }
        for inv in invitaciones
    ]

    respuestas_detalle = [
        {
            "respuesta_id": r["id"],
            "user_id": r["user_id"],
            "nombre": r["nombre"],
            "email": r["email"],
            "rol": r["rol"],
            "facultad": r["facultad"],
            "puntaje_obtenido": r["puntaje_obtenido"],
            "aprobado": bool(r["aprobado"]),
            "indice_percepcion": r["indice_percepcion"],
            "hash_sha256": r["hash_sha256"],
            "submitted_at": r["submitted_at"],
        }
        for r in respuestas
    ]

    return {
        "status": "success",
        "formulario": {
            "id": form["id"],
            "titulo": form["titulo"],
            "descripcion": form["descripcion"],
            "curso_id": form["curso_id"],
            "estado": form["estado"],
            "periodo_anio": form.get("periodo_anio", DEFAULT_PERIODO_ANIO),
            "puntaje_minimo": form.get("puntaje_minimo", 70.0),
        },
        "metricas": {
            "total_invitados": total_inv,
            "total_respondidos": total_resp,
            "pendientes": max(0, total_inv - total_resp),
            "tasa_participacion_pct": tasa_part,
            "aprobados": aprobados,
            "tasa_aprobacion_pct": tasa_aprob,
            "puntaje_promedio": prom,
        },
        "preguntas_analisis": resumen_preguntas,
        "respuestas": respuestas_detalle,
        "invitados": invitados_detalle,
    }


def listar_mis_evaluaciones(user_id: str, base_url: str = PUBLIC_FORMS_BASE_URL) -> List[Dict[str, Any]]:
    """Lista las evaluaciones asignadas al usuario autenticado con enlace directo."""
    with get_db_connection() as conn:
        rows = conn.execute(
            """
            SELECT inv.form_id, inv.token_acceso, inv.estado AS estado_invitacion, inv.enviado_at, inv.respondido_at,
                   fc.titulo, fc.descripcion, fc.curso_id, fc.periodo_anio, fc.estado AS estado_form,
                   rf.puntaje_obtenido, rf.aprobado
            FROM invitaciones_formulario inv
            JOIN formularios_capacitacion fc ON inv.form_id = fc.id
            LEFT JOIN respuestas_formulario rf ON rf.form_id = inv.form_id AND rf.user_id = inv.user_id
            WHERE inv.user_id = ?
            ORDER BY fc.periodo_anio DESC, inv.estado ASC, inv.enviado_at DESC
            """,
            (user_id,),
        ).fetchall()

    return [
        {
            **r,
            "aprobado": bool(r["aprobado"]) if r["aprobado"] is not None else None,
            "ruta_evaluacion": f"/evaluacion/{r['form_id']}?token={r['token_acceso']}",
            "url_completa": f"{base_url}/evaluacion/{r['form_id']}?token={r['token_acceso']}",
        }
        for r in rows
    ]
