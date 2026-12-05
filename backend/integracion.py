import json
import logging
import uuid
from datetime import datetime
from typing import Any, Dict, List, Optional

from brechas import calcular_matriz_brechas
from config import DEFAULT_PERIODO_ANIO
from db import get_db_connection, registrar_audit
from heatmap import calcular_mapa_calor
from llm_service import LLMService
from mcp_server import crear_formulario_capacitacion, enviar_correo_masivo
from radar import calcular_radar_cobertura
from schemas_pims import EventoPIMSInput

logger = logging.getLogger("integracion")


async def procesar_evento_pims(payload: EventoPIMSInput, solicitante_id: str = "orquestador") -> Dict[str, Any]:
    """
    Recibe un evento JSON sin PII desde otro agente del PIMS (G8 Incidentes, Auditorías o Riesgos),
    evalúa la brecha real de los estamentos involucrados, genera un plan de 3 capacitaciones,
    prepara un formulario borrador y persiste la campaña para trazabilidad.
    """
    datos = payload.datos
    periodo = int(datos.periodo_anio or DEFAULT_PERIODO_ANIO)
    matriz = calcular_matriz_brechas(anio=periodo, incluir_evolucion=False)

    estamentos_validos = [e for e in datos.estamentos_objetivo if e in {"docente", "administrativo", "jefe", "admin", "auditor"}]
    if not estamentos_validos:
        estamentos_validos = ["administrativo", "docente"]

    roles_filtrados = [r for r in matriz["roles"] if r["rol"] in estamentos_validos]
    total_exig = sum(r["total_exigencias"] for r in roles_filtrados)
    total_comp = sum(r["completados"] for r in roles_filtrados)
    cumplimiento_previo = round((total_comp / total_exig * 100), 1) if total_exig else 0.0
    gap_previo = round(100.0 - cumplimiento_previo, 1)

    usuarios_objetivo_ids: List[str] = []
    with get_db_connection() as conn:
        placeholders = ",".join(["?"] * len(estamentos_validos))
        q_users = f"SELECT id FROM usuarios WHERE activo = 1 AND rol IN ({placeholders})"
        params: List[Any] = list(estamentos_validos)
        if datos.unidad_afectada and datos.unidad_afectada.lower() not in ("toda la unsa", "todas", "global", "unsa"):
            q_users_fac = q_users + " AND facultad LIKE ?"
            u_rows = conn.execute(q_users_fac, params + [f"%{datos.unidad_afectada}%"]).fetchall()
            if not u_rows:
                u_rows = conn.execute(q_users, params).fetchall()
        else:
            u_rows = conn.execute(q_users, params).fetchall()
        usuarios_objetivo_ids = [u["id"] for u in u_rows[:20]]

    plan_capacitacion = [
        {
            "orden": 1,
            "curso_id": "f004",
            "titulo": "Cómo reportar una brecha de datos (D.S. 016-2024-JUS - 24h)",
            "audiencia": ", ".join(estamentos_validos),
            "duracion_minutos": 60,
            "control_iso": "A.3.11",
        },
        {
            "orden": 2,
            "curso_id": "f003",
            "titulo": "Cultura y Concienciación en Privacidad de Datos (Prevención y custodia)",
            "audiencia": ", ".join(estamentos_validos),
            "duracion_minutos": 60,
            "control_iso": "A.3.17",
        },
        {
            "orden": 3,
            "curso_id": "f005" if "administrativo" in estamentos_validos else "f001",
            "titulo": (
                "Derechos de los titulares de datos (ARCO)"
                if "administrativo" in estamentos_validos
                else "Protección de Datos Personales - Ley 29733"
            ),
            "audiencia": "Personal Administrativo" if "administrativo" in estamentos_validos else "Docentes",
            "duracion_minutos": 60,
            "control_iso": "A.3.17",
        },
    ]

    try:
        prompt_plan = [
            {
                "role": "user",
                "content": (
                    f"Origen: {payload.origen_agente} ({payload.tipo_evento}) | Referencia: {datos.referencia_id}\n"
                    f"Lecciones aprendidas (sin PII): {datos.lecciones_aprendidas}\n"
                    f"Estamentos: {estamentos_validos} | Cumplimiento actual: {cumplimiento_previo}%\n"
                    "Adapta los 3 cursos propuestos (manteniendo curso_id entre f001, f002, f003, f004, f005) en JSON: "
                    '{"plan": [{"orden": 1, "curso_id": "f004", "titulo": "...", "audiencia": "...", "duracion_minutos": 60, "control_iso": "A.3.11"}]}'
                ),
            }
        ]
        raw = await LLMService.chat_completion(messages=prompt_plan, json_mode=True, temperature=0.2)
        parsed = json.loads(raw)
        if isinstance(parsed.get("plan"), list) and len(parsed["plan"]) >= 3:
            plan_capacitacion = parsed["plan"][:3]
    except Exception:
        pass

    formulario_id = None
    if payload.solicitud.generar_formulario:
        curso_principal = plan_capacitacion[0].get("curso_id", "f004")
        preguntas_camp = [
            {
                "id": "p1",
                "tipo": "opcion_multiple",
                "pregunta": f"[Ref. {datos.referencia_id}] Ante un incidente similar a '{datos.lecciones_aprendidas[:90]}...', ¿en qué plazo máximo debe reportarse a la Autoridad Nacional?",
                "opciones": ["24 horas", "48 horas", "72 horas", "5 días hábiles"],
                "respuesta_correcta": "24 horas",
                "control_iso": "A.3.11",
            },
            {
                "id": "p2",
                "tipo": "opcion_multiple",
                "pregunta": "Según la Ley N° 29733 e ISO/IEC 27701:2025, ¿qué medida preventiva es obligatoria al transferir listados con datos personales?",
                "opciones": [
                    "Cifrado, control de acceso mínimo y verificación del destinatario",
                    "Envío abierto por correo personal para mayor rapidez",
                    "Publicación temporal en carpeta pública compartida",
                ],
                "respuesta_correcta": "Cifrado, control de acceso mínimo y verificación del destinatario",
                "control_iso": "A.3.17",
            },
            {
                "id": "p3",
                "tipo": "escala",
                "pregunta": "¿Qué tan preparado se considera para aplicar el protocolo de respuesta y prevención tras esta lección aprendida?",
                "escala_min": 1,
                "escala_max": 5,
                "etiqueta_min": "Poco preparado",
                "etiqueta_max": "Totalmente preparado",
                "control_iso": "A.3.17",
            },
        ]
        res_f = crear_formulario_capacitacion(
            titulo=f"Refuerzo PIMS: {datos.referencia_id} ({', '.join(datos.controles_iso)})",
            descripcion=f"Evaluación correctiva derivada de {payload.origen_agente}. Lección: {datos.lecciones_aprendidas}",
            curso_id=curso_principal,
            preguntas=preguntas_camp,
            destinatarios=usuarios_objetivo_ids,
            solicitante_id=solicitante_id,
            incidente_origen_id=datos.referencia_id,
            estado="borrador",
            anio=periodo,
        )
        formulario_id = res_f.get("form_id")

    campana_id = f"camp_{uuid.uuid4().hex[:8]}"
    now = datetime.now().isoformat()
    diag_brecha = {
        "estamentos": estamentos_validos,
        "cumplimiento_actual_pct": cumplimiento_previo,
        "gap_pct": gap_previo,
        "usuarios_objetivo_count": len(usuarios_objetivo_ids),
    }

    with get_db_connection() as conn:
        conn.execute(
            """
            INSERT INTO campanas_incidente (
                id, trace_id, origen_agente, tipo_evento, referencia_id, periodo_anio,
                severidad, riesgo_escala_iso, controles_iso_json, estamentos_json,
                lecciones_aprendidas, plan_capacitacion_json, diagnostico_brecha_json,
                formulario_id, evaluacion_control_id, estado, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                campana_id,
                payload.trace_id,
                payload.origen_agente,
                payload.tipo_evento,
                datos.referencia_id,
                periodo,
                datos.severidad,
                datos.riesgo_escala_iso,
                json.dumps(datos.controles_iso, ensure_ascii=False),
                json.dumps(estamentos_validos, ensure_ascii=False),
                datos.lecciones_aprendidas,
                json.dumps(plan_capacitacion, ensure_ascii=False),
                json.dumps(diag_brecha, ensure_ascii=False),
                formulario_id,
                None,
                "pendiente_despacho",
                now,
            ),
        )

    registrar_audit(
        user_id=solicitante_id,
        accion="integracion_procesar_evento_pims",
        detalle={
            "campana_id": campana_id,
            "origen_agente": payload.origen_agente,
            "referencia_id": datos.referencia_id,
            "formulario_id": formulario_id,
        },
    )

    return {
        "schema_version": "1.0",
        "trace_id": payload.trace_id,
        "agente_emisor": "G1_formacion_conciencia",
        "referencia_id": datos.referencia_id,
        "estado": "plan_generado_pendiente_despacho",
        "diagnostico_brecha_previa": diag_brecha,
        "plan_capacitacion": plan_capacitacion,
        "artefactos": {
            "campana_id": campana_id,
            "formulario_id": formulario_id,
        },
        "privacidad_payload": {
            "contiene_pii": False,
            "cumple_minimizacion": True,
        },
        "timestamp": now,
    }


def despachar_campana_incidente(campana_id: str, solicitante_id: str = "admin") -> Dict[str, Any]:
    """Activa el formulario de una campaña inter-agente y envía correos nominales con HITL confirmado."""
    from formularios_service import crear_invitaciones_y_links

    with get_db_connection() as conn:
        camp = conn.execute("SELECT * FROM campanas_incidente WHERE id = ?", (campana_id,)).fetchone()
        if not camp:
            raise ValueError(f"Campaña no encontrada: {campana_id}")
        form_id = camp.get("formulario_id")
        if not form_id:
            raise ValueError("Esta campaña no tiene formulario asociado.")
        form = conn.execute("SELECT * FROM formularios_capacitacion WHERE id = ?", (form_id,)).fetchone()
        conn.execute("UPDATE formularios_capacitacion SET estado = 'activo' WHERE id = ?", (form_id,))
        conn.execute("UPDATE campanas_incidente SET estado = 'en_ejecucion' WHERE id = ?", (campana_id,))

    destinatarios = json.loads(form["destinatarios_json"]) if form.get("destinatarios_json") else []
    invitaciones = crear_invitaciones_y_links(form_id, destinatarios)

    # Asegurar que el curso asociado quede asignado en BD para los destinatarios sin matrícula previa
    if form.get("curso_id") and invitaciones:
        today = datetime.now().strftime("%Y-%m-%d")
        periodo_c = int(form.get("periodo_anio") or DEFAULT_PERIODO_ANIO)
        with get_db_connection() as conn:
            for inv in invitaciones:
                asig = conn.execute(
                    "SELECT id FROM formacion_usuario WHERE user_id = ? AND formacion_id = ? AND periodo_anio = ?",
                    (inv["user_id"], form["curso_id"], periodo_c),
                ).fetchone()
                if not asig:
                    conn.execute(
                        """
                        INSERT INTO formacion_usuario (
                            id, user_id, formacion_id, estado, fecha_asignacion,
                            fecha_vencimiento, periodo_anio
                        ) VALUES (?, ?, ?, 'pendiente', ?, ?, ?)
                        """,
                        (f"fu_{uuid.uuid4().hex[:8]}", inv["user_id"], form["curso_id"], today, today, periodo_c),
                    )

    cuerpos = {}
    for inv in invitaciones:
        cuerpos[inv["user_id"]] = (
            f"Estimado/a {inv['nombre']},\n\n"
            f"En atención a la campaña preventiva {camp['referencia_id']} ({camp['origen_agente']}), "
            f"le convocamos a completar la siguiente evaluación obligatoria:\n"
            f"{form['titulo']}\n\n"
            f"Enlace personal: {inv['url_personalizada']}\n\n"
            f"PIMS UNSA - ISO/IEC 27701:2025"
        )
        cuerpos[inv["email"]] = cuerpos[inv["user_id"]]

    env_res = enviar_correo_masivo(
        user_ids=destinatarios,
        asunto=f"🚨 Refuerzo PIMS: {form['titulo']}",
        cuerpo=f"Complete la evaluación en el enlace recibido.",
        remitente_id=solicitante_id,
        cuerpos_personalizados=cuerpos,
    )
    return {
        "status": "success",
        "campana_id": campana_id,
        "formulario_id": form_id,
        "estado": "en_ejecucion",
        "correos_enviados": env_res.get("enviados", 0),
    }


def obtener_estado_campana(campana_id: str) -> Dict[str, Any]:
    """Devuelve avance cuantitativo sin PII para G8 y Acciones Correctivas."""
    with get_db_connection() as conn:
        camp = conn.execute("SELECT * FROM campanas_incidente WHERE id = ?", (campana_id,)).fetchone()
        if not camp:
            raise ValueError(f"Campaña no encontrada: {campana_id}")

        form_id = camp.get("formulario_id")
        convocados = 0
        respondidos = 0
        aprobados = 0
        if form_id:
            convocados = conn.execute(
                "SELECT count(*) AS c FROM invitaciones_formulario WHERE form_id = ?",
                (form_id,),
            ).fetchone()["c"]
            resps = conn.execute(
                "SELECT aprobado FROM respuestas_formulario WHERE form_id = ? AND id NOT LIKE 'resp_pre_%'",
                (form_id,),
            ).fetchall()
            respondidos = len(resps)
            aprobados = sum(1 for r in resps if r["aprobado"] == 1)

    tasa_cierre = round((aprobados / convocados * 100), 1) if convocados else 0.0
    return {
        "schema_version": "1.0",
        "campana_id": camp["id"],
        "referencia_id": camp["referencia_id"],
        "origen_agente": camp["origen_agente"],
        "estado": camp["estado"],
        "formulario_id": form_id,
        "metricas_cierre": {
            "convocados": convocados,
            "respondidos": respondidos,
            "aprobados": aprobados,
            "tasa_cierre_pct": tasa_cierre,
        },
        "contiene_pii": False,
    }


def listar_campanas_pims() -> List[Dict[str, Any]]:
    with get_db_connection() as conn:
        rows = conn.execute("SELECT * FROM campanas_incidente ORDER BY created_at DESC").fetchall()
    result = []
    for r in rows:
        estado_det = obtener_estado_campana(r["id"])
        result.append({
            **r,
            "controles_iso": json.loads(r["controles_iso_json"]),
            "estamentos": json.loads(r["estamentos_json"]),
            "plan_capacitacion": json.loads(r["plan_capacitacion_json"]),
            "diagnostico_brecha": json.loads(r["diagnostico_brecha_json"]),
            "metricas_cierre": estado_det["metricas_cierre"],
        })
    return result


def obtener_indicadores_pims(anio: Optional[int] = None) -> Dict[str, Any]:
    """JSON consolidado para el Agente de Indicadores y Doc #11 (Minutas de Dirección)."""
    periodo = int(anio or DEFAULT_PERIODO_ANIO)
    matriz = calcular_matriz_brechas(anio=periodo, incluir_evolucion=True)
    heat = calcular_mapa_calor(anio=periodo, incluir_evolucion=False)
    radar = calcular_radar_cobertura(anio=periodo, incluir_evolucion=False)

    return {
        "schema_version": "1.0",
        "agente_emisor": "G1_formacion_conciencia",
        "documento_destino": "11_Minutas_de_revision_po_parte_de_la_direccion",
        "periodo_anio": periodo,
        "kpis_formacion": matriz["kpis"],
        "kpis_sensibilizacion": heat["kpis"],
        "kpis_cobertura_radar": radar["kpis"],
        "evolucion_2024_2026": matriz["evolucion_historica"],
        "contiene_pii": False,
        "timestamp": datetime.now().isoformat(),
    }


def obtener_soa_control_a3_17(anio: Optional[int] = None) -> Dict[str, Any]:
    """JSON del control A.7.2.2 / A.3.17 para la Declaración de Aplicabilidad (Doc #06)."""
    periodo = int(anio or DEFAULT_PERIODO_ANIO)
    matriz = calcular_matriz_brechas(anio=periodo, incluir_evolucion=False)
    kpis = matriz["kpis"]
    cumpl = kpis["cumplimiento_global_pct"]

    if cumpl >= 85.0 and kpis["total_cursos_vencidos"] == 0:
        estado_impl = "Implementado"
    elif cumpl >= 50.0:
        estado_impl = "Implementado parcialmente"
    else:
        estado_impl = "En proceso"

    with get_db_connection() as conn:
        ev_count = conn.execute(
            "SELECT count(*) AS c FROM evidencias WHERE periodo_anio = ?",
            (periodo,),
        ).fetchone()["c"]

    return {
        "schema_version": "1.0",
        "agente_emisor": "G1_formacion_conciencia",
        "documento_destino": "06_Declaracion_de_aplicabilidad_ES.docx",
        "periodo_anio": periodo,
        "control_iso_27001": "A.7.2.2",
        "control_iso_27701": "A.3.17",
        "nombre_control": "Concienciación, educación y capacitación sobre seguridad de la información y privacidad",
        "aplica": True,
        "estado_implementacion": estado_impl,
        "justificacion": (
            f"Obligatorio por Ley N° 29733 Art. 19, D.S. 003-2013-JUS Art. 38 e ISO/IEC 27701:2025 Cl. 7.2/7.3. "
            f"Ciclo {periodo}: {cumpl}% de cumplimiento ({kpis['total_evaluaciones_respondidas']} evaluaciones registradas, {ev_count} evidencias)."
        ),
        "documentos_evidencia": [
            "Plan_de_capacitacion_y_concienciacion_ES.docx",
            "Registro de Evaluaciones REG-PIMS-7.2-02",
            "Certificados PDF con SHA-256",
        ],
        "contiene_pii": False,
    }
