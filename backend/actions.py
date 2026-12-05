import uuid
import json
import logging
from datetime import datetime
from typing import Dict, Any, Optional

from config import KNOWLEDGE_BASE_PATH, PUBLIC_FORMS_BASE_URL
from db import get_db_connection, registrar_audit
from mcp_client import MCPClient


def _cargar_plantilla_correo(nombre_archivo: str, fallback: str) -> str:
    ruta = KNOWLEDGE_BASE_PATH / "plantillas" / "correos" / nombre_archivo
    if ruta.exists():
        try:
            return ruta.read_text(encoding="utf-8")
        except Exception:
            pass
    return fallback

logger = logging.getLogger("actions")

def is_approval_text(text: str) -> Optional[bool]:
    """
    Detecta si un mensaje de texto libre representa una confirmación o cancelación directa de acción.
    Si el mensaje es una frase larga o da una nueva instrucción (destinatarios, horas, fechas), devuelve None.
    """
    t = text.strip().lower()
    palabras = t.split()
    
    # Si tiene más de 4 palabras, probablemente es una orden con detalles o una pregunta
    if len(palabras) > 4:
        return None

    afirmaciones = {
        "si", "sí", "ok", "dale", "confirmo", "confirmar", "confirmado", "confirmacion", "confirmación",
        "adelante", "procede", "proceder", "afirmativo", "ejecutar", "ejecuta",
        "hazlo", "de acuerdo", "acepto", "correcto", "dale con fe", "mándalo ya", "mandalo ya",
        "mándalo", "mandalo", "de una", "dale de una"
    }
    negaciones = {
        "no", "cancelar", "cancela", "cancelado", "cancelacion", "cancelación", "rechazar", "rechazo",
        "rechazado", "abortar", "detener", "para", "parar", "no enviar", "no quiero", "déjalo", "dejalo",
        "no lo hagas", "espera", "espera no"
    }

    if t in afirmaciones:
        return True
    if t in negaciones:
        return False

    return None

async def check_approval_semantic(text: str, pending_action: Optional[Dict[str, Any]] = None) -> Optional[bool]:
    """
    Evaluación semántica flexible:
    Primero comprueba expresiones directas breves. Si no coincide y existe una acción pendiente,
    utiliza el LLM para discernir si el usuario confirma la acción pendiente, la cancela,
    o está dando una NUEVA orden / instrucción diferente.
    """
    quick = is_approval_text(text)
    if quick is not None:
        return quick

    if not pending_action:
        return None

    try:
        from llm_service import LLMService
        tipo = pending_action.get("tipo", "acción")
        prev = pending_action.get("preview", {})
        resumen_prev = f"Tipo: {tipo}, Destinatarios: {prev.get('destinatarios') or prev.get('total')}, Asunto/Curso: {prev.get('asunto') or prev.get('curso')}"

        prompt = [
            {
                "role": "user",
                "content": (
                    f"El sistema tiene una acción PREPARADA en espera de confirmación:\n"
                    f"[{resumen_prev}]\n\n"
                    f"El usuario acaba de enviar el siguiente mensaje:\n"
                    f"\"{text}\"\n\n"
                    f"Determina cuál es la intención del usuario con respecto a la acción pendiente:\n"
                    f"- 'APROBADO': El usuario autoriza o confirma ejecutar ESTA MISMA acción pendiente (ej: 'sí adelante', 'dale con fe', 'procede de una vez', 'está bien envíalo').\n"
                    f"- 'CANCELADO': El usuario rechaza, cancela o pide no ejecutar esta acción (ej: 'no lo hagas', 'cancela eso', 'espera me equivoqué', 'déjalo ahí').\n"
                    f"- 'OTRO': El usuario está dando una NUEVA orden, especificando otro destinatario, cambiando datos/fechas, o haciendo otra pregunta distinta (ej: 'enviale a nuevo1...', 'avísale a los profes', 'cuál es la norma', 'quiénes son').\n\n"
                    f"Responde estrictamente una sola palabra: APROBADO, CANCELADO u OTRO."
                )
            }
        ]
        res = await LLMService.chat_completion(messages=prompt, temperature=0.0)
        res_clean = res.strip().upper()
        if "APROBADO" in res_clean:
            return True
        elif "CANCELADO" in res_clean:
            return False
        return None
    except Exception as e:
        logger.warning(f"Error en check_approval_semantic: {e}")
        return None

def registrar_accion_pendiente(conversacion_id: str, tipo_accion: str, payload: Dict[str, Any]) -> Dict[str, Any]:
    """
    Guarda una acción preparada en la tabla `acciones_pendientes` para requerir aprobación humana.
    Asegura integridad referencial comprobando que conversacion_id exista en la BD.
    """
    action_id = f"act_{uuid.uuid4().hex[:8]}"
    now = datetime.now().isoformat()
    payload_json = json.dumps(payload, ensure_ascii=False)

    with get_db_connection() as conn:
        # Verificar que la conversación exista para cumplir con la clave foránea
        chk = conn.execute("SELECT id FROM conversaciones WHERE id = ?", (conversacion_id,)).fetchone()
        if not chk:
            # Buscar la conversación más reciente o registrarla si no existiese
            latest = conn.execute("SELECT id FROM conversaciones ORDER BY updated_at DESC LIMIT 1").fetchone()
            if latest:
                conversacion_id = latest["id"]
            else:
                conn.execute(
                    "INSERT INTO conversaciones (id, user_id, titulo, created_at, updated_at) VALUES (?, 'admin', 'Consulta PIMS', ?, ?)",
                    (conversacion_id, now, now)
                )

        # Limpiar cualquier acción previa pendiente de la misma conversación
        conn.execute("DELETE FROM acciones_pendientes WHERE conversacion_id = ?", (conversacion_id,))
        conn.execute(
            """
            INSERT INTO acciones_pendientes (id, conversacion_id, tipo_accion, payload_json, created_at)
            VALUES (?, ?, ?, ?, ?)
            """,
            (action_id, conversacion_id, tipo_accion, payload_json, now)
        )

    action_record = {
        "action_id": action_id,
        "tipo": tipo_accion,
        "conversacion_id": conversacion_id,
        "preview": payload.get("preview", {}),
        "payload": payload
    }
    return action_record

def obtener_accion_pendiente(conversacion_id: str) -> Optional[Dict[str, Any]]:
    """
    Recupera la acción pendiente EXCLUSIVAMENTE para la conversación indicada.
    Bajo ningún concepto debe recuperar acciones pendientes de otras conversaciones.
    """
    with get_db_connection() as conn:
        row = conn.execute(
            "SELECT * FROM acciones_pendientes WHERE conversacion_id = ? ORDER BY created_at DESC LIMIT 1",
            (conversacion_id,)
        ).fetchone()

        if row:
            payload = json.loads(row["payload_json"])
            return {
                "action_id": row["id"],
                "tipo": row["tipo_accion"],
                "conversacion_id": row["conversacion_id"],
                "preview": payload.get("preview", {}),
                "payload": payload
            }
    return None

def eliminar_accion_pendiente(conversacion_id: str):
    with get_db_connection() as conn:
        conn.execute("DELETE FROM acciones_pendientes WHERE conversacion_id = ?", (conversacion_id,))

async def ejecutar_accion_preparada(action_record: Dict[str, Any], user_id: str = "admin") -> Dict[str, Any]:
    """
    Ejecuta físicamente la acción tras la aprobación humana.
    """
    tipo = action_record.get("tipo")
    payload = action_record.get("payload", {})
    action_id = action_record.get("action_id")

    logger.info(f"Ejecutando acción aprobada: {action_id} de tipo {tipo}")

    if tipo == "correo_masivo":
        user_ids = payload.get("user_ids", [])
        asunto = payload.get("asunto", "Aviso Institucional UNSA")
        cuerpo = payload.get("cuerpo", "")
        camp_hm = payload.get("campana_heatmap")
        form_hm_id = None
        camp_hm_id = None
        cuerpos_hm = None

        # Si proviene de "Iniciar campaña preventiva" del Heatmap, crear campaña + formulario real en BD
        if isinstance(camp_hm, dict) and user_ids:
            import json as _json
            from datetime import datetime as _dt
            from config import DEFAULT_PERIODO_ANIO as _DEF_ANIO
            from db import get_db_connection as _get_conn
            from question_bank import obtener_preguntas_para_formulario

            curso_hm = camp_hm.get("curso_id") or "f003"
            preg_hm = obtener_preguntas_para_formulario(curso_id=curso_hm, seed_key=f"hm|{camp_hm.get('eje_id')}|{_dt.now().isoformat()}")
            res_fhm = await MCPClient.call_tool("crear_formulario_capacitacion", {
                "titulo": f"Campaña Preventiva PII: {camp_hm.get('nombre', 'Sensibilización')}",
                "descripcion": f"Evaluación preventiva asociada al eje Heatmap {camp_hm.get('control_iso', 'A.3.17')}.",
                "curso_id": curso_hm,
                "preguntas": preg_hm,
                "destinatarios": user_ids,
                "solicitante_id": user_id,
            })
            form_hm_id = res_fhm.get("form_id")
            camp_hm_id = f"camp_hm_{uuid.uuid4().hex[:6]}"
            now_hm = _dt.now().isoformat()
            with _get_conn() as _c:
                _c.execute(
                    """
                    INSERT INTO campanas_incidente (
                        id, trace_id, origen_agente, tipo_evento, referencia_id, periodo_anio,
                        severidad, riesgo_escala_iso, controles_iso_json, estamentos_json,
                        lecciones_aprendidas, plan_capacitacion_json, diagnostico_brecha_json,
                        formulario_id, evaluacion_control_id, estado, created_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        camp_hm_id,
                        f"hm_{camp_hm.get('eje_id')}_{_DEF_ANIO}",
                        "G1_heatmap_preventivo",
                        "campana_heatmap_pii",
                        f"HM-{str(camp_hm.get('eje_id', 'PII')).upper()[:12]}",
                        _DEF_ANIO,
                        "ALTA",
                        4,
                        _json.dumps([camp_hm.get("control_iso", "A.3.17")], ensure_ascii=False),
                        _json.dumps(["docente", "administrativo"], ensure_ascii=False),
                        f"Campaña preventiva focalizada en {camp_hm.get('nombre', 'Riesgos PII')} ({camp_hm.get('control_iso', 'A.3.17')}).",
                        _json.dumps({"accion": "Evaluación preventiva y correo", "cursos": camp_hm.get("cursos_eje", [curso_hm])}, ensure_ascii=False),
                        _json.dumps({"origen": "Heatmap", "destinatarios": len(user_ids)}, ensure_ascii=False),
                        form_hm_id,
                        None,
                        "en_ejecucion",
                        now_hm,
                    ),
                )
            cuerpos_hm = {}
            for inv in res_fhm.get("invitaciones", []):
                c_txt = (
                    f"Estimado/a {inv['nombre']},\n\n"
                    f"{cuerpo}\n\n"
                    f"Para cerrar su brecha en este eje de riesgo, complete la evaluación nominal en su enlace único:\n"
                    f"{inv['url_personalizada']}\n"
                )
                cuerpos_hm[inv["user_id"]] = c_txt
                cuerpos_hm[inv["email"]] = c_txt

        res = await MCPClient.call_tool("enviar_correo_masivo", {
            "user_ids": user_ids,
            "asunto": asunto,
            "cuerpo": cuerpo,
            "remitente_id": user_id,
            "cuerpos_personalizados": cuerpos_hm,
        })
        if res.get("status") == "error":
            return {
                "tipo": tipo,
                "status": "error",
                "detalles": res,
                "mensaje": f"⚠️ Error al enviar correo: {res.get('message', 'No se pudo completar el envío')}."
            }
        enviados = res.get("enviados", 0)
        fisico_enviados = res.get("fisico_enviados", 0)
        fisico_errores = res.get("fisico_errores", []) or []
        msg = f"✅ Correo registrado en auditoría para {enviados} destinatarios (Lote: {res.get('lote_id', 'N/A')})."
        if camp_hm_id and form_hm_id:
            msg += f" Campaña preventiva registrada (`{camp_hm_id}`) con formulario nominal vinculado (`{form_hm_id}`)."
        if fisico_enviados > 0:
            msg += f" Entrega física SMTP/API confirmada a {fisico_enviados} bandeja(s)."
        if fisico_errores:
            msg += f" ⚠️ Sin entrega física en {len(fisico_errores)} cuenta(s): {fisico_errores[0]}"
        return {
            "tipo": tipo,
            "status": "completado" if enviados > 0 else "fallido",
            "detalles": res,
            "mensaje": msg,
        }

    elif tipo == "citar_por_estatus":
        grupos = payload.get("grupos", [])
        if not grupos:
            return {"tipo": tipo, "status": "error", "mensaje": "⚠️ No hay destinatarios en los segmentos consultados."}
        total_enviados = 0
        total_fisicos = 0
        resumen_segmentos = []
        errores_fisicos = []
        for grp in grupos:
            uids = grp.get("user_ids") or []
            if not uids:
                continue
            res_g = await MCPClient.call_tool("enviar_correo_masivo", {
                "user_ids": uids,
                "asunto": grp.get("asunto", "Aviso PIMS UNSA"),
                "cuerpo": grp.get("cuerpo", ""),
                "remitente_id": user_id,
                "cuerpos_personalizados": grp.get("cuerpos_personalizados"),
            })
            env_g = res_g.get("enviados", 0)
            fis_g = res_g.get("fisico_enviados", 0)
            total_enviados += env_g
            total_fisicos += fis_g
            if res_g.get("fisico_errores"):
                errores_fisicos.extend(res_g["fisico_errores"])
            resumen_segmentos.append(f"**{grp.get('segmento')}**: {env_g} citados")

        msg = f"✅ Citación diferenciada ejecutada en {len(resumen_segmentos)} grupos ({total_enviados} registros en auditoría): " + " | ".join(resumen_segmentos) + "."
        if total_fisicos > 0:
            msg += f" Entrega física SMTP confirmada en {total_fisicos} bandeja(s)."
        if errores_fisicos:
            msg += f" ⚠️ Sin entrega física en {len(errores_fisicos)} cuenta(s): {errores_fisicos[0]}"
        return {
            "tipo": tipo,
            "status": "completado" if total_enviados > 0 else "fallido",
            "detalles": {"total_enviados": total_enviados, "total_fisicos": total_fisicos, "segmentos": resumen_segmentos},
            "mensaje": msg,
        }

    elif tipo == "inscripcion_masiva":
        user_ids = payload.get("user_ids", [])
        formacion_id = payload.get("formacion_id", "f001")
        exitos = 0
        fallos = 0
        for uid in user_ids:
            r = await MCPClient.call_tool("gestionar_alta_formacion", {
                "user_id": uid,
                "formacion_id": formacion_id
            })
            if r.get("status") == "success":
                exitos += 1
            else:
                fallos += 1

        return {
            "tipo": tipo,
            "status": "completado",
            "total": len(user_ids),
            "exitos": exitos,
            "fallos": fallos,
            "mensaje": f"✅ Inscripción masiva completada: {exitos} usuarios matriculados en formación '{formacion_id}'."
        }

    elif tipo == "inscribir_individual":
        uid = payload.get("user_id")
        fid = payload.get("formacion_id")
        res = await MCPClient.call_tool("gestionar_alta_formacion", {"user_id": uid, "formacion_id": fid})
        return {
            "tipo": tipo,
            "status": "completado",
            "detalles": res,
            "mensaje": f"✅ Matriculado en {res.get('curso')} ({fid}). Vence el {res.get('fecha_vencimiento')}."
        }

    elif tipo == "asignar_cursos_faltantes":
        uid = payload.get("user_id")
        cursos = payload.get("cursos_faltantes") or ["f001"]
        asignados = []
        for cid in cursos:
            r = await MCPClient.call_tool("gestionar_alta_formacion", {"user_id": uid, "formacion_id": cid})
            if r.get("status") == "success":
                asignados.append(f"{r.get('curso', cid)} ({cid})")
        res_mail = await MCPClient.call_tool("enviar_correo_masivo", {
            "user_ids": [uid],
            "asunto": "📚 Asignación de Cursos Obligatorios PIMS UNSA",
            "cuerpo": (
                f"Se le han asignado en su legajo formativo PIMS/LMS Moodle los siguientes módulos obligatorios: "
                f"{', '.join(asignados)}. Por favor ingrese al portal PIMS UNSA para completarlos."
            ),
            "remitente_id": user_id,
        })
        return {
            "tipo": tipo,
            "status": "completado",
            "detalles": {"user_id": uid, "cursos_asignados": asignados, "enviados": res_mail.get("enviados", 0)},
            "mensaje": (
                f"✅ Se asignaron {len(asignados)} curso(s) obligatorio(s) a `{uid}` en BD y LMS Moodle "
                f"({', '.join(asignados)}) y se envió notificación por correo."
            ),
        }

    elif tipo == "nivelacion_estamento":
        estamento = payload.get("estamento", "docente")
        matriculas_plan = payload.get("matriculas", [])
        objetivo_ids = payload.get("objetivo_ids", [])
        titulo = payload.get("titulo", f"Evaluación de Nivelación PIMS — {estamento}")
        descripcion = payload.get("descripcion", "Evaluación dirigida para usuarios con brechas, cursos vencidos o baja calificación.")
        curso_id = payload.get("curso_id", "f003")
        preguntas = payload.get("preguntas", [])

        total_matriculados = 0
        for item in matriculas_plan:
            u_m = item.get("user_id")
            for cid in item.get("cursos", []):
                r_m = await MCPClient.call_tool("gestionar_alta_formacion", {"user_id": u_m, "formacion_id": cid})
                if r_m.get("status") == "success":
                    total_matriculados += 1

        res_form = await MCPClient.call_tool("crear_formulario_capacitacion", {
            "titulo": titulo,
            "descripcion": descripcion,
            "curso_id": curso_id,
            "preguntas": preguntas,
            "destinatarios": objetivo_ids,
            "solicitante_id": user_id,
        })

        enviados_niv = 0
        invitaciones = res_form.get("invitaciones", [])
        if objetivo_ids and invitaciones:
            cuerpos_niv = {}
            for inv in invitaciones:
                c_txt = (
                    f"Estimado/a {inv['nombre']},\n\n"
                    f"Como parte del Plan de Nivelación del estamento '{estamento}' (ISO/IEC 27701 Cláusula 7.2), "
                    f"se le ha habilitado la evaluación de refuerzo '{titulo}'.\n\n"
                    f"Acceda mediante su enlace nominal único:\n{inv['url_personalizada']}\n\n"
                    f"Atentamente,\nOficina PIMS UNSA"
                )
                cuerpos_niv[inv["user_id"]] = c_txt
                cuerpos_niv[inv["email"]] = c_txt
            res_mail_niv = await MCPClient.call_tool("enviar_correo_masivo", {
                "user_ids": objetivo_ids,
                "asunto": f"🎯 Nivelación Obligatoria PIMS: {titulo}",
                "cuerpo": f"Complete su evaluación de nivelación en: {res_form.get('enlace_formulario')}",
                "remitente_id": user_id,
                "cuerpos_personalizados": cuerpos_niv,
            })
            enviados_niv = res_mail_niv.get("enviados", 0)

        return {
            "tipo": tipo,
            "status": "completado",
            "detalles": {"matriculas_bd": total_matriculados, "form_id": res_form.get("form_id"), "enviados": enviados_niv},
            "mensaje": (
                f"✅ Nivelación ejecutada para el estamento `{estamento}`:\n"
                f"- **Matrículas en BD/LMS:** {total_matriculados} asignación(es) de cursos faltantes.\n"
                f"- **Evaluación de Nivelación creada:** `{res_form.get('form_id')}` (*{titulo}*).\n"
                f"- **Correos despachados con enlace nominal:** {enviados_niv} participante(s)."
            ),
        }

    elif tipo == "generar_certificado":
        uid = payload.get("user_id")
        fid = payload.get("formacion_id")
        res = await MCPClient.call_tool("generar_certificado", {"user_id": uid, "formacion_id": fid})
        if res.get("status") == "error":
            return {
                "tipo": tipo,
                "status": "error",
                "detalles": res,
                "mensaje": f"⚠️ {res.get('message', 'No se pudo emitir el certificado.')}",
            }
        return {
            "tipo": tipo,
            "status": "completado",
            "detalles": res,
            "mensaje": f"✅ Certificado PDF emitido y auditado con SHA-256: [Descargar Certificado PDF]({res.get('download_url')})."
        }

    elif tipo == "formulario_capacitacion":
        titulo = payload.get("titulo", "Formulario de Evaluación de Conciencia ISO 27701")
        descripcion = payload.get("descripcion", "Cuestionario de Diagnóstico y Toma de Conciencia de Privacidad")
        curso_id = payload.get("curso_id", "f003")
        preguntas = payload.get("preguntas", [])
        destinatarios = payload.get("destinatarios", [])
        incidente_origen_id = payload.get("incidente_origen_id")

        res_form = await MCPClient.call_tool("crear_formulario_capacitacion", {
            "titulo": titulo,
            "descripcion": descripcion,
            "curso_id": curso_id,
            "preguntas": preguntas,
            "destinatarios": destinatarios,
            "solicitante_id": user_id,
            "incidente_origen_id": incidente_origen_id,
        })

        # Despachar notificación personalizada con token único por persona
        enviados = 0
        fisico_form = 0
        fisico_err_form = []
        invitaciones = res_form.get("invitaciones", [])
        if destinatarios and len(destinatarios) > 0:
            plantilla = _cargar_plantilla_correo(
                "invitacion_formulario.txt",
                "Estimado/a {nombre},\n\nAcceda a su evaluación '{titulo}' ({curso_id}):\n{enlace_evaluacion}\n\nPIMS UNSA",
            )
            cuerpos_personalizados = {}
            for inv in invitaciones:
                cuerpo_u = plantilla.format(
                    nombre=inv["nombre"],
                    titulo=titulo,
                    curso_id=curso_id,
                    enlace_evaluacion=inv["url_personalizada"],
                )
                cuerpos_personalizados[inv["user_id"]] = cuerpo_u
                cuerpos_personalizados[inv["email"]] = cuerpo_u

            link_base = res_form.get("enlace_formulario", f"{PUBLIC_FORMS_BASE_URL}/evaluacion/{res_form.get('form_id')}")
            cuerpo_generico = plantilla.format(
                nombre="miembro de la comunidad UNSA",
                titulo=titulo,
                curso_id=curso_id,
                enlace_evaluacion=link_base,
            )
            res_correo = await MCPClient.call_tool("enviar_correo_masivo", {
                "user_ids": destinatarios,
                "asunto": f"📋 Convocatoria: {titulo}",
                "cuerpo": cuerpo_generico,
                "remitente_id": user_id,
                "cuerpos_personalizados": cuerpos_personalizados,
            })
            enviados = res_correo.get("enviados", 0)
            fisico_form = res_correo.get("fisico_enviados", 0)
            fisico_err_form = res_correo.get("fisico_errores", []) or []

        msg_form = (
            f"✅ Formulario '{titulo}' creado (`{res_form.get('form_id')}`) y despachado con enlaces nominales únicos "
            f"a {enviados} destinatarios. Enlace base: {res_form.get('enlace_formulario')}."
        )
        if fisico_form > 0:
            msg_form += f" Entrega física SMTP confirmada a {fisico_form} bandeja(s)."
        if fisico_err_form:
            msg_form += f" ⚠️ Sin entrega física en {len(fisico_err_form)} cuenta(s): {fisico_err_form[0]}"

        return {
            "tipo": tipo,
            "status": "completado",
            "detalles": res_form,
            "enviados": enviados,
            "mensaje": msg_form,
        }

    elif tipo == "agendar_calendario":
        titulo = payload.get("titulo", "Capacitación en Privacidad ISO 27701")
        fecha_inicio = payload.get("fecha_inicio", "2026-12-10T10:00:00")
        duracion_minutos = payload.get("duracion_minutos", 60)
        descripcion = payload.get("descripcion", "Sesión de sensibilización obligatoria sobre protección de datos")
        asistentes = payload.get("asistentes", [])
        ubicacion = payload.get("ubicacion", "Google Meet UNSA (Virtual)")
        enlace_reunion = payload.get("enlace_reunion")

        res_cal = await MCPClient.call_tool("programar_evento_calendario", {
            "titulo": titulo,
            "fecha_inicio": fecha_inicio,
            "duracion_minutos": duracion_minutos,
            "descripcion": descripcion,
            "asistentes": asistentes,
            "ubicacion": ubicacion,
            "enlace_reunion": enlace_reunion,
            "solicitante_id": user_id
        })

        if asistentes:
            plantilla_cal = _cargar_plantilla_correo(
                "invitacion_evento_calendario.txt",
                "Estimado/a {nombre},\n\nEvento: {titulo}\nFecha: {fecha_inicio}\nEnlace: {enlace_reunion}\nCalendario .ics: {enlace_ics}\nAsistencia: {enlace_asistencia}",
            )
            ics_url = res_cal.get("ics_download_url", "")
            cuerpos_cal = {}
            for att in res_cal.get("asistencias_links", []):
                c_u = plantilla_cal.format(
                    nombre=att["nombre"],
                    titulo=titulo,
                    fecha_inicio=fecha_inicio,
                    duracion_minutos=duracion_minutos,
                    ubicacion=ubicacion,
                    enlace_reunion=res_cal.get("enlace_reunion", ""),
                    enlace_asistencia=att["url_asistencia"],
                    enlace_ics=ics_url,
                )
                cuerpos_cal[att["user_id"]] = c_u
                cuerpos_cal[att["email"]] = c_u

            cuerpo_gen_cal = plantilla_cal.format(
                nombre="miembro de la comunidad UNSA",
                titulo=titulo,
                fecha_inicio=fecha_inicio,
                duracion_minutos=duracion_minutos,
                ubicacion=ubicacion,
                enlace_reunion=res_cal.get("enlace_reunion", ""),
                enlace_asistencia=f"/eventos/calendario/{res_cal.get('evento_id')}",
                enlace_ics=ics_url,
            )
            res_cal_mail = await MCPClient.call_tool("enviar_correo_masivo", {
                "user_ids": asistentes,
                "asunto": f"📅 Invitación: {titulo} ({fecha_inicio[:10]})",
                "cuerpo": cuerpo_gen_cal,
                "remitente_id": user_id,
                "cuerpos_personalizados": cuerpos_cal,
            })
            enviados_cal = res_cal_mail.get("enviados", 0)
        else:
            enviados_cal = 0

        return {
            "tipo": tipo,
            "status": "completado",
            "detalles": res_cal,
            "mensaje": (
                f"📅 Evento **'{titulo}'** agendado para `{fecha_inicio}`.\n"
                f"- **Sala virtual funcional (Jitsi):** [Unirse a la sesión]({res_cal.get('enlace_reunion')})\n"
                f"- **Convocatoria por correo:** enviada a **{enviados_cal}** participante(s) con enlace Meet y archivo `.ics`.\n"
                f"- **Agendar en 1 clic:** [Google Calendar]({res_cal.get('google_calendar_url')}) | "
                f"[Outlook Calendar]({res_cal.get('outlook_calendar_url')}) | "
                f"[Descargar .ics]({res_cal.get('ics_download_url')}) ({len(asistentes)} invitados)."
            )
        }
    return {
        "tipo": tipo,
        "status": "error",
        "mensaje": f"Tipo de acción desconocido: {tipo}"
    }
