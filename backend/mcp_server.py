import uuid
import json
import logging
from datetime import datetime, timedelta
from typing import Optional, List, Dict, Any

from config import DEFAULT_PERIODO_ANIO, PUBLIC_FORMS_BASE_URL
from db import fuente, fuente_bd, get_db_connection, registrar_audit
from mcp_externos.lms_mock import actualizar_estado_lms, matricular as lms_matricular
from mcp_externos.correo_mock import enviar_correo as correo_enviar
from mcp_externos.evidencias_mock import guardar_evidencia as evidencia_guardar

logger = logging.getLogger("mcp_server")

# Inicialización condicional de FastMCP si la librería está disponible
try:
    from fastmcp import FastMCP
    mcp = FastMCP("PIMS-UNSA-Formacion-Conciencia")
except ImportError:
    try:
        from mcp.server.fastmcp import FastMCP
        mcp = FastMCP("PIMS-UNSA-Formacion-Conciencia")
    except ImportError:
        class FastMCPStub:
            def tool(self):
                def decorator(fn):
                    return fn
                return decorator
            def run(self, **kwargs):
                print("FastMCP corriendo en modo embebido")
        mcp = FastMCPStub()

# ==============================================================================
# HERRAMIENTA 1: gestionar_alta_formacion
# ==============================================================================
@mcp.tool()
def gestionar_alta_formacion(user_id: str, formacion_id: str, anio: Optional[int] = None) -> dict:
    """
    Inscribe al usuario en una formación.
    Internamente orquesta con el MCP LMS (mock) para matricularlo en Moodle UNSA.
    """
    periodo = int(anio or DEFAULT_PERIODO_ANIO)
    now = datetime.now()
    fecha_asignacion = now.strftime("%Y-%m-%d")
    fecha_vencimiento = (now + timedelta(days=30)).strftime("%Y-%m-%d")

    with get_db_connection() as conn:
        user = conn.execute("SELECT id, nombre, email FROM usuarios WHERE id = ?", (user_id,)).fetchone()
        if not user:
            return {"status": "error", "message": f"Usuario no encontrado: {user_id}"}

        curso = conn.execute("SELECT id, titulo, control_iso FROM formaciones WHERE id = ?", (formacion_id,)).fetchone()
        if not curso:
            return {"status": "error", "message": f"Formación no encontrada: {formacion_id}"}

        asignacion = conn.execute(
            "SELECT id, estado FROM formacion_usuario WHERE user_id = ? AND formacion_id = ? AND periodo_anio = ?",
            (user_id, formacion_id, periodo)
        ).fetchone()

        if asignacion:
            asignacion_id = asignacion["id"]
            if asignacion["estado"] == "completado":
                return {
                    "status": "success",
                    "skipped": True,
                    "asignacion_id": asignacion_id,
                    "usuario": user["nombre"],
                    "curso": curso["titulo"],
                    "estado": "completado",
                    "mensaje": f"El usuario '{user['nombre']}' ya completó '{curso['titulo']}' en el ciclo {periodo}.",
                }
            conn.execute(
                """
                UPDATE formacion_usuario
                SET estado = 'en_curso', fecha_asignacion = ?, fecha_vencimiento = ?
                WHERE id = ?
                """,
                (fecha_asignacion, fecha_vencimiento, asignacion_id)
            )
        else:
            asignacion_id = f"fu_{uuid.uuid4().hex[:8]}"
            conn.execute(
                """
                INSERT INTO formacion_usuario (
                    id, user_id, formacion_id, estado, fecha_asignacion, fecha_vencimiento, periodo_anio
                ) VALUES (?, ?, ?, 'en_curso', ?, ?, ?)
                """,
                (asignacion_id, user_id, formacion_id, fecha_asignacion, fecha_vencimiento, periodo)
            )

        form_activo = conn.execute(
            "SELECT id, titulo FROM formularios_capacitacion WHERE curso_id = ? AND estado = 'activo' ORDER BY created_at DESC LIMIT 1",
            (formacion_id,)
        ).fetchone()

    # Orquestación con el MCP LMS externo
    lms_res = lms_matricular(user_id=user_id, curso_id=formacion_id, periodo_anio=periodo)

    registrar_audit(
        user_id=user_id,
        accion="gestionar_alta_formacion",
        detalle={"formacion_id": formacion_id, "periodo_anio": periodo, "lms_status": lms_res.get("status")}
    )

    return {
        "status": "success",
        "asignacion_id": asignacion_id,
        "usuario": user["nombre"],
        "curso": curso["titulo"],
        "control_iso": curso["control_iso"],
        "estado": "en_curso",
        "periodo_anio": periodo,
        "fecha_vencimiento": fecha_vencimiento,
        "evaluacion_disponible": form_activo,
        "lms_integracion": lms_res
    }

# ==============================================================================
# HERRAMIENTA 2: consultar_estado_formacion
# ==============================================================================
@mcp.tool()
def consultar_estado_formacion(user_id: str, anio: Optional[int] = None) -> dict:
    """
    Retorna lista de formaciones asignadas, su estado y avance en concientización ISO 27701 (A.3.17).
    """
    periodo = int(anio or DEFAULT_PERIODO_ANIO)
    with get_db_connection() as conn:
        user = conn.execute(f"SELECT id, nombre, rol, facultad, email FROM {fuente('usuarios')} WHERE id = ?", (user_id,)).fetchone()
        if not user:
            return {"status": "error", "message": f"Usuario no encontrado: {user_id}"}

        cursos = conn.execute(
            f"""
            SELECT fu.id as asignacion_id, f.id as formacion_id, f.titulo, f.control_iso,
                   fu.estado, fu.fecha_asignacion, fu.fecha_vencimiento, fu.certificado_url, fu.periodo_anio
            FROM {fuente('formacion_usuario')} fu
            JOIN {fuente('formaciones')} f ON fu.formacion_id = f.id
            WHERE fu.user_id = ? AND fu.periodo_anio = ?
            ORDER BY fu.fecha_vencimiento ASC
            """,
            (user_id, periodo)
        ).fetchall()

    completados = [c for c in cursos if c["estado"] == "completado"]
    pendientes = [c for c in cursos if c["estado"] in ("pendiente", "en_curso")]
    vencidos = [c for c in cursos if c["estado"] == "vencido"]

    porcentaje_cumplimiento = int((len(completados) / len(cursos) * 100)) if cursos else 0

    return {
        "status": "success",
        "periodo_anio": periodo,
        "usuario": {
            "id": user["id"],
            "nombre": user["nombre"],
            "rol": user["rol"],
            "facultad": user["facultad"],
            "email": user["email"]
        },
        "resumen": {
            "total_formaciones": len(cursos),
            "completadas": len(completados),
            "pendientes": len(pendientes),
            "vencidas": len(vencidos),
            "porcentaje_cumplimiento": porcentaje_cumplimiento
        },
        "formaciones": cursos
    }

# ==============================================================================
# HERRAMIENTA 3: generar_reporte_conciencia
# ==============================================================================
@mcp.tool()
def generar_reporte_conciencia(facultad: Optional[str] = None, anio: Optional[int] = None) -> dict:
    """
    Genera reporte agregado de cumplimiento de formación y concienciación en privacidad
    (Control ISO 27701 A.3.17 y Ley 29733) para una facultad específica o a nivel global UNSA.
    """
    periodo = int(anio or DEFAULT_PERIODO_ANIO)
    with get_db_connection() as conn:
        if facultad and facultad.lower() not in ("todas", "global", "unsa"):
            usuarios = conn.execute(
                f"SELECT id, nombre, rol, facultad FROM {fuente('usuarios')} WHERE facultad LIKE ? AND activo = 1",
                (f"%{facultad}%",)
            ).fetchall()
            alcance = f"Facultad: {facultad}"
        else:
            usuarios = conn.execute(f"SELECT id, nombre, rol, facultad FROM {fuente('usuarios')} WHERE activo = 1").fetchall()
            alcance = "Toda la UNSA"

        user_ids = [u["id"] for u in usuarios]
        if not user_ids:
            return {
                "status": "success",
                "periodo_anio": periodo,
                "alcance": alcance,
                "total_usuarios": 0,
                "mensaje": "No se encontraron usuarios en la facultad indicada"
            }

        placeholders = ",".join(["?"] * len(user_ids))

        # Métricas formaciones del periodo
        cursos_asignados = conn.execute(
            f"SELECT estado, count(*) as count FROM {fuente('formacion_usuario')} WHERE periodo_anio = ? AND user_id IN ({placeholders}) GROUP BY estado",
            [periodo] + user_ids
        ).fetchall()

    resumen_formacion = {r["estado"]: r["count"] for r in cursos_asignados}

    total_f = sum(resumen_formacion.values())
    completadas = resumen_formacion.get("completado", 0)
    tasa_formacion = round((completadas / total_f * 100), 1) if total_f > 0 else 0.0

    return {
        "status": "success",
        "periodo_anio": periodo,
        "alcance": alcance,
        "total_usuarios": len(usuarios),
        "tasa_cumplimiento_formacion_pct": tasa_formacion,
        "formaciones": {
            "total": total_f,
            "completadas": completadas,
            "pendientes": resumen_formacion.get("pendiente", 0) + resumen_formacion.get("en_curso", 0),
            "vencidas": resumen_formacion.get("vencido", 0)
        },
        "timestamp": datetime.now().isoformat()
    }

# ==============================================================================
# HERRAMIENTA 4: evaluar_matriz_brechas
# ==============================================================================
@mcp.tool()
def evaluar_matriz_brechas(rol: Optional[str] = None, anio: Optional[int] = None) -> dict:
    """
    Evalúa la Matriz de Brechas de Competencia por Rol (Skill Gap Analysis)
    conforme a ISO/IEC 27701:2025 Cláusula 7.2 (Competencia), Cláusula 7.3 (Concienciación),
    Control A.3.17 y Ley N° 29733 (Art. 19 / D.S. 003-2013-JUS Art. 38).
    """
    from brechas import calcular_matriz_brechas
    return calcular_matriz_brechas(rol_filtro=rol, anio=anio)

# ==============================================================================
# HERRAMIENTA 5: evaluar_mapa_calor
# ==============================================================================
@mcp.tool()
def evaluar_mapa_calor(facultad: Optional[str] = None, anio: Optional[int] = None) -> dict:
    """
    Evalúa el Mapa de Calor (Heatmap) de Vulnerabilidad y Sensibilización sobre Riesgos PII
    conforme a ISO/IEC 27701:2025 Control A.3.17 (Sensibilización), Control A.3.11 y Ley N° 29733.
    """
    from heatmap import calcular_mapa_calor
    return calcular_mapa_calor(facultad_filtro=facultad, anio=anio)

# ==============================================================================
# HERRAMIENTA 6: evaluar_radar_cobertura
# ==============================================================================
@mcp.tool()
def evaluar_radar_cobertura(estamento: Optional[str] = None, facultad: Optional[str] = None, anio: Optional[int] = None) -> dict:
    """
    Evalúa la cobertura de capacitación por estamento universitario (Control A.3.17 y Cláusula 7.2 ISO/IEC 27701:2025).
    """
    from radar import calcular_radar_cobertura
    return calcular_radar_cobertura(estamento_filtro=estamento, facultad_filtro=facultad, anio=anio)

# ==============================================================================
# HERRAMIENTA 7: crear_formulario_capacitacion
# ==============================================================================
@mcp.tool()
def crear_formulario_capacitacion(
    titulo: str,
    descripcion: str,
    curso_id: Optional[str] = None,
    preguntas: Optional[List[Dict[str, Any]]] = None,
    destinatarios: Optional[List[str]] = None,
    solicitante_id: str = "admin",
    puntaje_minimo: float = 70.0,
    incidente_origen_id: Optional[str] = None,
    estado: str = "activo",
    anio: Optional[int] = None,
) -> dict:
    """
    Crea un formulario de evaluación o diagnóstico formativo con enlaces nominales tokenizados
    para identificar exactamente qué persona responde y calificar automáticamente.
    """
    from formularios_service import crear_invitaciones_y_links
    from question_bank import mezclar_opciones_preguntas, obtener_preguntas_para_formulario

    form_id = f"gform_{uuid.uuid4().hex[:8]}"
    now = datetime.now().isoformat()
    periodo = int(anio or DEFAULT_PERIODO_ANIO)

    if preguntas and len(preguntas) > 0:
        preguntas_finales = mezclar_opciones_preguntas(preguntas, seed_key=form_id)
    else:
        preguntas_finales = obtener_preguntas_para_formulario(
            curso_id=curso_id or "f003",
            seed_key=form_id,
            total_gradables=4,
            incluir_escala=True,
        )
    destinatarios_finales = destinatarios or []

    with get_db_connection() as conn:
        conn.execute(
            """
            INSERT INTO formularios_capacitacion (
                id, titulo, descripcion, curso_id, preguntas_json, destinatarios_json,
                estado, puntaje_minimo, incidente_origen_id, periodo_anio, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                form_id,
                titulo,
                descripcion,
                curso_id or "f003",
                json.dumps(preguntas_finales, ensure_ascii=False),
                json.dumps(destinatarios_finales, ensure_ascii=False),
                estado,
                float(puntaje_minimo),
                incidente_origen_id,
                periodo,
                now
            )
        )

    invitaciones = crear_invitaciones_y_links(form_id, destinatarios_finales)
    enlace_form = f"{PUBLIC_FORMS_BASE_URL}/evaluacion/{form_id}"

    registrar_audit(
        user_id=solicitante_id,
        accion="crear_formulario_capacitacion",
        detalle={
            "form_id": form_id,
            "titulo": titulo,
            "destinatarios_count": len(invitaciones),
            "periodo_anio": periodo,
        }
    )

    return {
        "status": "success",
        "form_id": form_id,
        "titulo": titulo,
        "descripcion": descripcion,
        "curso_id": curso_id or "f003",
        "estado": estado,
        "periodo_anio": periodo,
        "enlace_formulario": enlace_form,
        "total_preguntas": len(preguntas_finales),
        "preguntas": preguntas_finales,
        "destinatarios": destinatarios_finales,
        "invitaciones": invitaciones,
        "mensaje": f"Formulario '{titulo}' creado exitosamente con {len(preguntas_finales)} preguntas y {len(invitaciones)} enlaces nominales."
    }

# ==============================================================================
# HERRAMIENTA 8: programar_evento_calendario
# ==============================================================================
@mcp.tool()
def programar_evento_calendario(
    titulo: str,
    fecha_inicio: str,
    duracion_minutos: int = 60,
    descripcion: str = "",
    asistentes: Optional[List[str]] = None,
    ubicacion: str = "Sala Virtual PIMS UNSA (Jitsi Meet)",
    enlace_reunion: Optional[str] = None,
    solicitante_id: str = "admin",
    anio: Optional[int] = None,
    notificar_correo: bool = False,
) -> dict:
    """
    Programa un evento en el calendario institucional, genera enlaces directos 1-clic
    para Google Calendar y Outlook Web, sala Jitsi Meet real funcional y archivo .ics.
    """
    from urllib.parse import quote
    from exportador import generar_evento_ics

    evento_id = f"cal_{uuid.uuid4().hex[:8]}"
    now = datetime.now().isoformat()
    asistentes_finales = asistentes or []
    if not enlace_reunion or "meet.google.com/unsa-" in str(enlace_reunion):
        link = f"https://meet.jit.si/UNSA-PIMS-{evento_id}"
    else:
        link = enlace_reunion
    try:
        dt_start = datetime.fromisoformat(fecha_inicio.replace(" ", "T"))
    except Exception:
        dt_start = datetime.now() + timedelta(days=2)
    dt_end = dt_start + timedelta(minutes=int(duracion_minutos or 60))
    periodo = int(anio or dt_start.year or DEFAULT_PERIODO_ANIO)

    gcal_dates = f"{dt_start.strftime('%Y%m%dT%H%M%S')}/{dt_end.strftime('%Y%m%dT%H%M%S')}"
    gcal_details = f"{descripcion}\nEnlace de reunion: {link}".strip()
    google_calendar_url = (
        "https://calendar.google.com/calendar/render?action=TEMPLATE"
        f"&text={quote(titulo)}"
        f"&dates={gcal_dates}"
        f"&details={quote(gcal_details)}"
        f"&location={quote(ubicacion)}"
    )
    outlook_calendar_url = (
        "https://outlook.live.com/calendar/0/deeplink/compose?path=/calendar/action/compose&rru=addevent"
        f"&subject={quote(titulo)}"
        f"&startdt={quote(dt_start.strftime('%Y-%m-%dT%H:%M:%S'))}"
        f"&enddt={quote(dt_end.strftime('%Y-%m-%dT%H:%M:%S'))}"
        f"&body={quote(gcal_details)}"
        f"&location={quote(ubicacion)}"
    )

    with get_db_connection() as conn:
        conn.execute(
            """
            INSERT INTO eventos_calendario (
                id, titulo, fecha_inicio, duracion_minutos, descripcion, asistentes_json,
                ubicacion, enlace_reunion, estado, periodo_anio, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'programado', ?, ?)
            """,
            (
                evento_id,
                titulo,
                fecha_inicio,
                duracion_minutos,
                descripcion,
                json.dumps(asistentes_finales, ensure_ascii=False),
                ubicacion,
                link,
                periodo,
                now
            )
        )

        asistencias_links = []
        if asistentes_finales:
            placeholders = ",".join(["?"] * len(asistentes_finales))
            users = conn.execute(
                f"SELECT id, nombre, email FROM usuarios WHERE id IN ({placeholders}) OR email IN ({placeholders})",
                asistentes_finales + asistentes_finales,
            ).fetchall()
            for u in users:
                att_id = f"att_{uuid.uuid4().hex[:10]}"
                tok = uuid.uuid4().hex[:20]
                conn.execute(
                    """
                    INSERT INTO asistencias_evento (
                        id, evento_id, user_id, email_asistente, token_acceso, estado
                    ) VALUES (?, ?, ?, ?, ?, 'convocado')
                    """,
                    (att_id, evento_id, u["id"], u["email"], tok),
                )
                asistencias_links.append({
                    "user_id": u["id"],
                    "nombre": u["nombre"],
                    "email": u["email"],
                    "token_acceso": tok,
                    "url_asistencia": f"/eventos/calendario/{evento_id}/confirmar-asistencia?token={tok}",
                })

    ics_info = generar_evento_ics(
        {
            "id": evento_id,
            "titulo": titulo,
            "fecha_inicio": fecha_inicio,
            "duracion_minutos": duracion_minutos,
            "descripcion": descripcion,
            "ubicacion": ubicacion,
            "enlace_reunion": link,
            "periodo_anio": periodo,
        },
        solicitante_id=solicitante_id,
    )

    # Notificar por correo solo si se invoca directo sin pasar por actions.agendar_calendario
    correos_enviados_cal = 0
    if notificar_correo and asistencias_links:
        cuerpos_cal = {}
        dest_cal = []
        for al in asistencias_links:
            dest_cal.append({"id": al["user_id"], "nombre": al["nombre"], "email": al["email"]})
            cuerpos_cal[al["user_id"]] = (
                f"Estimado/a {al['nombre']},\n\n"
                f"Se ha programado su participación en la siguiente actividad formativa del PIMS UNSA:\n"
                f"• Actividad: {titulo}\n"
                f"• Fecha y hora: {fecha_inicio} ({duracion_minutos} minutos)\n"
                f"• Ubicación / Enlace: {ubicacion} ({link})\n\n"
                f"Confirme su asistencia directamente desde el portal Evaluaciones y Calendario "
                f"o usando su enlace nominal: {PUBLIC_FORMS_BASE_URL}/evaluaciones\n\n"
                f"Atentamente,\nOficina PIMS UNSA - ISO/IEC 27701:2025"
            )
            cuerpos_cal[al["email"]] = cuerpos_cal[al["user_id"]]
        res_mail = correo_enviar(
            destinatarios=dest_cal,
            asunto=f"📅 Convocatoria PIMS: {titulo}",
            cuerpo=f"Se ha programado '{titulo}' para el {fecha_inicio}. Enlace: {link}",
            remitente_id=solicitante_id,
            cuerpos_personalizados=cuerpos_cal,
        )
        correos_enviados_cal = res_mail.get("enviados", 0)

    registrar_audit(
        user_id=solicitante_id,
        accion="programar_evento_calendario",
        detalle={
            "evento_id": evento_id,
            "titulo": titulo,
            "fecha_inicio": fecha_inicio,
            "asistentes": len(asistentes_finales),
            "correos_enviados": correos_enviados_cal,
            "ics_evidencia_id": ics_info["evidencia_id"],
        }
    )

    return {
        "status": "success",
        "evento_id": evento_id,
        "titulo": titulo,
        "fecha_inicio": fecha_inicio,
        "duracion_minutos": duracion_minutos,
        "ubicacion": ubicacion,
        "enlace_reunion": link,
        "google_calendar_url": google_calendar_url,
        "outlook_calendar_url": outlook_calendar_url,
        "periodo_anio": periodo,
        "ics_evidencia_id": ics_info["evidencia_id"],
        "ics_download_url": ics_info["download_url"],
        "total_asistentes": len(asistentes_finales),
        "asistentes": asistentes_finales,
        "asistencias_links": asistencias_links,
        "correos_enviados": correos_enviados_cal,
        "recordatorio": "15 minutos antes por notificación push, calendario y correo",
        "mensaje": f"Evento '{titulo}' agendado para {fecha_inicio} y citación enviada por correo a {correos_enviados_cal} participante(s)."
    }

# ==============================================================================
# HERRAMIENTA 6: listar_usuarios
# ==============================================================================
@mcp.tool()
def listar_usuarios(
    filtros: Optional[Dict[str, Any]] = None,
    solicitante_rol: str = "admin",
    solicitante_facultad: Optional[str] = None,
    solicitante_id: Optional[str] = None
) -> dict:
    """
    Devuelve lista de usuarios según filtros:
    filtros: {'rol': str, 'facultad': str, 'departamento': str, 'antiguedad_dias': int, 'estado_formacion': str}
    Respeta el alcance del rol:
      - docente/administrativo/estudiante: solo a sí mismo
      - jefe: solo su equipo o facultad
      - admin: toda la UNSA
      - auditor: toda la UNSA (solo lectura)
    """
    filtros = filtros or {}
    query = "SELECT id, email, nombre, rol, facultad, departamento, created_at FROM usuarios WHERE activo = 1"
    params = []

    # Control de acceso basado en rol (RBAC / Context Guardrail)
    if solicitante_rol in ("docente", "administrativo", "estudiante"):
        query += " AND id = ?"
        params.append(solicitante_id)
    elif solicitante_rol == "jefe":
        if solicitante_facultad:
            query += " AND facultad = ?"
            params.append(solicitante_facultad)

    # Filtros opcionales
    if "rol" in filtros and filtros["rol"]:
        query += " AND rol = ?"
        params.append(filtros["rol"])

    if "facultad" in filtros and filtros["facultad"]:
        fac_raw = str(filtros["facultad"]).strip()
        fac_low = fac_raw.lower()
        for pref in ("facultad de ", "area de ", "área de "):
            if fac_low.startswith(pref):
                fac_raw = fac_raw[len(pref):].strip()
                fac_low = fac_raw.lower()
                break
        if "social" in fac_low:
            fac_raw = "Sociales"
        elif "administraci" in fac_low:
            fac_raw = "Administración Central"
        elif "ingenier" in fac_low:
            fac_raw = "Ingeniería"
        elif "medicina" in fac_low:
            fac_raw = "Medicina"
        elif "derecho" in fac_low:
            fac_raw = "Derecho"
        query += " AND facultad LIKE ?"
        params.append(f"%{fac_raw}%")

    if "departamento" in filtros and filtros["departamento"]:
        query += " AND departamento LIKE ?"
        params.append(f"%{filtros['departamento']}%")

    if "antiguedad_dias" in filtros and filtros["antiguedad_dias"] is not None:
        limite_dias = int(filtros["antiguedad_dias"])
        fecha_corte = (datetime.now() - timedelta(days=limite_dias)).strftime("%Y-%m-%d")
        query += " AND created_at >= ?"
        params.append(fecha_corte)

    query += " ORDER BY facultad, departamento, nombre"

    with get_db_connection() as conn:
        usuarios = conn.execute(query, params).fetchall()

        # Filtro adicional si se pide por estado de formación
        if "estado_formacion" in filtros and filtros["estado_formacion"]:
            estado_req = filtros["estado_formacion"]
            filtrados = []
            for u in usuarios:
                check = conn.execute(
                    "SELECT 1 FROM formacion_usuario WHERE user_id = ? AND estado = ? LIMIT 1",
                    (u["id"], estado_req)
                ).fetchone()
                if check:
                    filtrados.append(u)
            usuarios = filtrados

    return {
        "status": "success",
        "total": len(usuarios),
        "usuarios": usuarios
    }

# ==============================================================================
# HERRAMIENTA 6: enviar_correo_masivo
# ==============================================================================
@mcp.tool()
def enviar_correo_masivo(
    user_ids: List[str],
    asunto: str,
    cuerpo: str,
    remitente_id: str = "admin",
    cuerpos_personalizados: Optional[Dict[str, str]] = None,
) -> dict:
    """
    Envía correo a una lista de usuarios. Por cada usuario, invoca al MCP Correo (Resend/SMTP + SQLite).
    Devuelve {total, enviados, fallidos, lote_id}.
    """
    if not user_ids:
        return {"status": "error", "message": "Lista de destinatarios vacía"}

    with get_db_connection() as conn:
        placeholders = ",".join(["?"] * len(user_ids))
        encontrados = conn.execute(
            f"SELECT id, email, nombre FROM usuarios WHERE id IN ({placeholders}) OR email IN ({placeholders})",
            user_ids + user_ids
        ).fetchall()

    usuarios = list(encontrados)
    ids_o_emails_encontrados = {u["id"] for u in usuarios} | {u["email"] for u in usuarios if u["email"]}

    # Aceptar destinatarios con formato de correo directo (@) aunque no existan en la tabla usuarios
    for item in user_ids:
        if item not in ids_o_emails_encontrados and "@" in str(item):
            usuarios.append({
                "id": str(item),
                "email": str(item),
                "nombre": str(item).split("@")[0]
            })

    if not usuarios:
        return {"status": "error", "message": "Ninguno de los usuarios o correos especificados fue encontrado"}

    lote_id = f"lote_{uuid.uuid4().hex[:8]}"

    # Orquestación con el MCP Correo
    resultado_correo = correo_enviar(
        destinatarios=usuarios,
        asunto=asunto,
        cuerpo=cuerpo,
        remitente_id=remitente_id,
        lote_id=lote_id,
        cuerpos_personalizados=cuerpos_personalizados,
    )

    return {
        "status": "success",
        "lote_id": lote_id,
        "total": len(usuarios),
        "enviados": resultado_correo.get("enviados", 0),
        "fisico_enviados": resultado_correo.get("fisico_enviados", 0),
        "fisico_errores": resultado_correo.get("fisico_errores", []),
        "fallidos": resultado_correo.get("fallidos", 0),
        "asunto": asunto,
        "destinatarios_nombres": [u["nombre"] for u in usuarios]
    }

# ==============================================================================
# HERRAMIENTA 11: generar_certificado
# ==============================================================================
@mcp.tool()
def generar_certificado(user_id: str, formacion_id: str, anio: Optional[int] = None) -> dict:
    """
    Genera PDF real del certificado (FPDF2) y guarda evidencia en `evidencias` con SHA-256.
    """
    from exportador import generar_certificado_pdf

    periodo = int(anio or DEFAULT_PERIODO_ANIO)
    with get_db_connection() as conn:
        user = conn.execute("SELECT id, nombre, email, rol, facultad FROM usuarios WHERE id = ?", (user_id,)).fetchone()
        curso = conn.execute("SELECT id, titulo, control_iso FROM formaciones WHERE id = ?", (formacion_id,)).fetchone()

        if not user or not curso:
            return {"status": "error", "message": "Usuario o formación no válidos"}

    today = datetime.now().strftime("%Y-%m-%d")
    evidencia_res = generar_certificado_pdf(
        user=user,
        curso=curso,
        anio=periodo,
        fecha_emision=today,
    )
    cert_url = evidencia_res["download_url"]

    with get_db_connection() as conn:
        asig = conn.execute(
            "SELECT id FROM formacion_usuario WHERE user_id = ? AND formacion_id = ? AND periodo_anio = ?",
            (user_id, formacion_id, periodo)
        ).fetchone()
        if asig:
            conn.execute(
                """
                UPDATE formacion_usuario
                SET estado = 'completado', fecha_completado = ?, certificado_url = ?
                WHERE id = ?
                """,
                (today, cert_url, asig["id"])
            )
        else:
            conn.execute(
                """
                INSERT INTO formacion_usuario (
                    id, user_id, formacion_id, estado, fecha_asignacion, fecha_completado,
                    fecha_vencimiento, certificado_url, periodo_anio
                ) VALUES (?, ?, ?, 'completado', ?, ?, ?, ?, ?)
                """,
                (f"fu_{uuid.uuid4().hex[:8]}", user_id, formacion_id, today, today, today, cert_url, periodo)
            )
    actualizar_estado_lms(user_id=user_id, curso_id=formacion_id, nuevo_estado="completado", periodo_anio=periodo)

    return {
        "status": "success",
        "certificado_url": cert_url,
        "download_url": cert_url,
        "usuario": user["nombre"],
        "curso": curso["titulo"],
        "control_iso": curso["control_iso"],
        "periodo_anio": periodo,
        "evidencia": evidencia_res
    }


# ==============================================================================
# HERRAMIENTA 12: exportar_documento_pims
# ==============================================================================
@mcp.tool()
def exportar_documento_pims(
    tipo_documento: str = "plan_capacitacion",
    anio: Optional[int] = None,
    referencia_id: Optional[str] = None,
    solicitante_id: str = "admin",
) -> dict:
    """
    Exporta documentos oficiales del PIMS UNSA:
      - 'plan_capacitacion': Rellena 09_Plan_de_capacitacion_y_concienciacion_ES.docx
      - 'informe_brechas': Informe ejecutivo PDF de Matriz de Brechas
      - 'registro_formulario': Registro nominal PDF (REG-PIMS-7.2-02) de un form_id
    """
    from exportador import (
        exportar_informe_brechas_pdf,
        exportar_plan_capacitacion_docx,
        exportar_registro_formulario_pdf,
    )

    if tipo_documento == "plan_capacitacion":
        return exportar_plan_capacitacion_docx(anio=anio, solicitante_id=solicitante_id)
    if tipo_documento == "muestra_registro":
        from exportador import exportar_muestra_registro_docx
        return exportar_muestra_registro_docx(anio=anio, solicitante_id=solicitante_id)
    if tipo_documento == "informe_brechas":
        return exportar_informe_brechas_pdf(anio=anio, solicitante_id=solicitante_id)
    if tipo_documento == "registro_formulario":
        if not referencia_id:
            return {"status": "error", "message": "Se requiere referencia_id (form_id) para exportar registro."}
        return exportar_registro_formulario_pdf(form_id=referencia_id, solicitante_id=solicitante_id)
    return {"status": "error", "message": f"Tipo de documento no soportado: {tipo_documento}"}


# ==============================================================================
# HERRAMIENTA 13 (DEMO 1): consultar_comparativa_pims (2024-2026 / Sedes / CAS / Pre-Post)
# ==============================================================================
@mcp.tool()
def consultar_comparativa_pims(
    anio: Optional[int] = None,
    sede: Optional[str] = None,
    dimension: str = "general",
) -> dict:
    """
    Responde consultas complejas e históricas (2024-2026) comparando Sede Central vs. Filiales
    (Camaná, Mollendo, El Pedregal), Docentes vs. Administrativos/CAS y evolución Pre vs. Post capacitación.
    """
    from brechas import calcular_matriz_brechas
    from radar import calcular_radar_cobertura
    from heatmap import calcular_mapa_calor

    periodo = int(anio or DEFAULT_PERIODO_ANIO)
    mb = calcular_matriz_brechas(anio=periodo, incluir_evolucion=True)
    rad = calcular_radar_cobertura(anio=periodo, incluir_evolucion=False)
    hm = calcular_mapa_calor(anio=periodo, incluir_evolucion=False)

    # Pre vs Post por ciclo 2024-2026
    pre_post_ciclos = []
    por_sede_por_anio: Dict[str, Any] = {}
    for yr in (2024, 2025, 2026):
        b_yr = mb if yr == periodo else calcular_matriz_brechas(anio=yr, incluir_evolucion=False)
        sedes_yr = b_yr.get("por_sede", [])
        if sede:
            sedes_yr = [s for s in sedes_yr if sede.lower() in s["sede"].lower()] or sedes_yr
        por_sede_por_anio[str(yr)] = sedes_yr
        pp = b_yr.get("evolucion_pre_post", {})
        pre_post_ciclos.append({
            "anio": yr,
            "cumplimiento_pct": b_yr["kpis"]["cumplimiento_global_pct"],
            "gap_pct": b_yr["kpis"]["gap_promedio_pct"],
            "pre_promedio": pp.get("pre_promedio"),
            "post_promedio": pp.get("post_promedio"),
            "mejora_pts": pp.get("mejora_pts"),
            "docentes_cumpl_pct": b_yr.get("comparativa_docentes_cas", {}).get("docentes", {}).get("cumplimiento_pct"),
            "admin_cas_cumpl_pct": b_yr.get("comparativa_docentes_cas", {}).get("administrativos_cas", {}).get("cumplimiento_pct"),
        })

    por_sede = mb.get("por_sede", [])
    if sede:
        por_sede = [s for s in por_sede if sede.lower() in s["sede"].lower()] or por_sede

    seg = segmentar_responsables_estatus(anio=periodo, sede=sede)

    return {
        "status": "success",
        "fuente_bd": fuente_bd(),
        "periodo_consultado": periodo,
        "sede_filtro": sede or "Todas",
        "dimension": dimension,
        "evolucion_2024_2026": pre_post_ciclos,
        "por_sede": por_sede,
        "por_sede_por_anio": por_sede_por_anio,
        "radar_sedes": rad.get("sedes", []),
        "heatmap_sedes": hm.get("sedes_riesgo", []),
        "docentes_vs_administrativos_cas": mb.get("comparativa_docentes_cas", {}),
        "evolucion_pre_post": mb.get("evolucion_pre_post", {}),
        "resumen_estatus": seg.get("conteos", {}),
        "muestra_desaprobados_inasistentes": seg["grupos"]["desaprobados_inasistentes"][:10],
    }


# ==============================================================================
# HERRAMIENTA 14 (DEMO 2): segmentar_responsables_estatus
# ==============================================================================
@mcp.tool()
def segmentar_responsables_estatus(
    anio: Optional[int] = None,
    sede: Optional[str] = None,
    curso_id: Optional[str] = None,
) -> dict:
    """
    Segmenta el personal activo en 3 grupos operativos para citaciones diferenciadas:
      1) desaprobados_inasistentes (cursos vencidos, evaluaciones post desaprobadas o ausentes)
      2) en_progreso (cursos pendientes / en_curso sin vencimiento ni reprobación)
      3) al_dia (todos sus módulos obligatorios completados y aprobados)
    """
    from brechas import REQUISITOS_ROL_ISO

    periodo = int(anio or DEFAULT_PERIODO_ANIO)
    with get_db_connection() as conn:
        usuarios = conn.execute(
            f"""
            SELECT id, nombre, email, rol, facultad, COALESCE(sede, 'Sede Central') AS sede,
                   COALESCE(modalidad_contrato, 'Docente') AS modalidad_contrato
            FROM {fuente('usuarios')}
            WHERE activo = 1
            ORDER BY
              CASE
                WHEN LOWER(email) IN ('juliochura68@gmail.com', 'churajulio68@gmail.com', 'jchuraaca@unsa.edu.pe') THEN 0
                WHEN LOWER(email) NOT LIKE '%@unsa.edu.pe' THEN 1
                ELSE 2
              END,
              id
            """
        ).fetchall()
        asigs = conn.execute(
            f"SELECT user_id, formacion_id, estado FROM {fuente('formacion_usuario')} WHERE periodo_anio = ?",
            (periodo,),
        ).fetchall()
        reprob_rows = conn.execute(
            f"""
            SELECT rf.user_id, fc.curso_id, rf.puntaje_obtenido
            FROM {fuente('respuestas_formulario')} rf
            JOIN formularios_capacitacion fc ON rf.form_id = fc.id
            WHERE rf.periodo_anio = ? AND COALESCE(rf.fase_evaluacion, 'post') = 'post' AND rf.aprobado = 0
            """,
            (periodo,),
        ).fetchall()
        aus_rows = conn.execute(
            """
            SELECT ae.user_id, ec.titulo
            FROM asistencias_evento ae
            JOIN eventos_calendario ec ON ae.evento_id = ec.id
            WHERE ec.periodo_anio = ? AND ae.estado = 'ausente'
            """,
            (periodo,),
        ).fetchall()

    asig_map: Dict[tuple[str, str], str] = {(a["user_id"], a["formacion_id"]): a["estado"] for a in asigs}
    reprob_map: Dict[str, List[str]] = {}
    for rr in reprob_rows:
        reprob_map.setdefault(rr["user_id"], []).append(f"{rr['curso_id']} ({rr['puntaje_obtenido']}%)")
    aus_map: Dict[str, List[str]] = {}
    for ar in aus_rows:
        aus_map.setdefault(ar["user_id"], []).append(ar["titulo"])

    grupos: Dict[str, List[Dict[str, Any]]] = {
        "desaprobados_inasistentes": [],
        "en_progreso": [],
        "al_dia": [],
    }

    for u in usuarios:
        if sede and sede.lower() not in (u["sede"] or "").lower():
            continue
        req_ids = [c["id"] for c in REQUISITOS_ROL_ISO.get(u["rol"], {}).get("cursos_obligatorios", [])]
        if curso_id:
            req_ids = [cid for cid in req_ids if cid == curso_id]
        if not req_ids:
            continue

        vencidos = []
        pendientes = []
        sin_asig = []
        completados = 0
        for cid in req_ids:
            st = asig_map.get((u["id"], cid))
            if st == "completado":
                completados += 1
            elif st == "vencido":
                vencidos.append(cid)
            elif st in ("pendiente", "en_curso"):
                pendientes.append(cid)
            else:
                sin_asig.append(cid)

        reprob = reprob_map.get(u["id"], [])
        aus = aus_map.get(u["id"], [])
        item = {
            "id": u["id"],
            "nombre": u["nombre"],
            "email": u["email"],
            "rol": u["rol"],
            "facultad": u["facultad"],
            "sede": u["sede"],
            "modalidad_contrato": u["modalidad_contrato"],
            "vencidos": vencidos,
            "pendientes": pendientes,
            "sin_asignar": sin_asig,
            "reprobados": reprob,
            "ausencias": aus,
        }
        if vencidos or reprob or aus or sin_asig:
            grupos["desaprobados_inasistentes"].append(item)
        elif pendientes:
            grupos["en_progreso"].append(item)
        elif completados == len(req_ids):
            grupos["al_dia"].append(item)

    return {
        "status": "success",
        "fuente_bd": fuente_bd(),
        "periodo_anio": periodo,
        "sede_filtro": sede or "Todas",
        "conteos": {k: len(v) for k, v in grupos.items()},
        "grupos": grupos,
    }

if __name__ == "__main__":
    print("Iniciando servidor FastMCP PIMS-UNSA...")
    if hasattr(mcp, "run"):
        mcp.run()
