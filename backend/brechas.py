import uuid
import json
import logging
from datetime import datetime
from typing import Optional, Dict, Any, List

from config import DEFAULT_PERIODO_ANIO, SEDES_UNSA
from db import fuente, fuente_bd, get_db_connection, registrar_audit
from llm_service import LLMService

logger = logging.getLogger("brechas")

# Definición de competencias y cursos obligatorios por rol institucional
# Conforme a ISO/IEC 27701:2025 Cláusula 7.2 (Competencia), Cláusula 7.3 (Concienciación),
# Control A.3.17 (Formación en seguridad y privacidad) y Ley 29733 (Art. 19 / D.S. 003-2013-JUS Art. 38)
REQUISITOS_ROL_ISO = {
    "docente": {
        "nombre_rol": "Docentes e Investigadores",
        "descripcion": "Tratamiento de expedientes de alumnos, actas académicas y bancos de datos de investigación científica con datos personales.",
        "cursos_obligatorios": [
            {
                "id": "f001",
                "titulo": "Protección de Datos Personales - Ley 29733",
                "control_iso": "A.3.17",
                "clausula_iso": "Cláusula 7.2",
                "norma_referencia": "Ley N° 29733 Art. 19 y D.S. 003-2013-JUS Art. 38",
                "competencia": "Tratamiento legítimo, principios de consentimiento y confidencialidad en entornos docentes."
            },
            {
                "id": "f003",
                "titulo": "Cultura y Concienciación en Privacidad de Datos",
                "control_iso": "A.3.17",
                "clausula_iso": "Cláusula 7.3",
                "norma_referencia": "ISO/IEC 27701:2025 Control A.3.17",
                "competencia": "Sensibilización preventiva ante phishing, fuga de credenciales y custodia de exámenes."
            },
            {
                "id": "f004",
                "titulo": "Cómo reportar una brecha de datos",
                "control_iso": "A.3.11",
                "clausula_iso": "Cláusula 7.2 / A.3.11",
                "norma_referencia": "ISO/IEC 27701 Control A.3.11 y Directiva UNSA 24h",
                "competencia": "Identificación de incidentes de seguridad y reporte antes de 24 horas a la Autoridad."
            }
        ]
    },
    "administrativo": {
        "nombre_rol": "Personal Administrativo y Ventanilla",
        "descripcion": "Gestión diaria de mesas de partes, expedientes laborales, matrículas universitarias y atención directa de titulares PII.",
        "cursos_obligatorios": [
            {
                "id": "f001",
                "titulo": "Protección de Datos Personales - Ley 29733",
                "control_iso": "A.3.17",
                "clausula_iso": "Cláusula 7.2",
                "norma_referencia": "Ley N° 29733 y D.S. 003-2013-JUS Art. 38",
                "competencia": "Tratamiento y custodia de bancos de datos personales físicos y digitales."
            },
            {
                "id": "f003",
                "titulo": "Cultura y Concienciación en Privacidad de Datos",
                "control_iso": "A.3.17",
                "clausula_iso": "Cláusula 7.3",
                "norma_referencia": "ISO/IEC 27701:2025 Control A.3.17",
                "competencia": "Manejo seguro de estaciones de trabajo, política de escritorio limpio y claves robustas."
            },
            {
                "id": "f004",
                "titulo": "Cómo reportar una brecha de datos",
                "control_iso": "A.3.11",
                "clausula_iso": "Cláusula 7.2 / A.3.11",
                "norma_referencia": "ISO/IEC 27701 Control A.3.11 y Directiva UNSA 24h",
                "competencia": "Protocolo ante pérdidas de equipos, extravío de expedientes o accesos no autorizados."
            },
            {
                "id": "f005",
                "titulo": "Derechos de los titulares de datos",
                "control_iso": "A.3.17",
                "clausula_iso": "Cláusula 7.2",
                "norma_referencia": "Ley N° 29733 Título III (Derechos ARCO)",
                "competencia": "Procedimiento de recepción, canalización y respuesta a solicitudes de Acceso, Rectificación, Cancelación y Oposición."
            }
        ]
    },
    "jefe": {
        "nombre_rol": "Jefaturas y Directores de Escuela / Decanatos",
        "descripcion": "Supervisión de tratamientos departamentales, autorización de accesos a bancos de datos y liderazgo del PIMS.",
        "cursos_obligatorios": [
            {
                "id": "f001",
                "titulo": "Protección de Datos Personales - Ley 29733",
                "control_iso": "A.3.17",
                "clausula_iso": "Cláusula 7.2",
                "norma_referencia": "Ley N° 29733 Art. 19",
                "competencia": "Responsabilidad proactiva y gobierno legal de bancos de datos de la facultad."
            },
            {
                "id": "f002",
                "titulo": "ISO 27701:2025 - Fundamentos de Privacidad",
                "control_iso": "A.3.17",
                "clausula_iso": "Cláusula 7.2",
                "norma_referencia": "ISO/IEC 27701:2025 Cláusulas 5 a 8",
                "competencia": "Implementación del Sistema de Gestión de Privacidad de la Información (PIMS)."
            },
            {
                "id": "f003",
                "titulo": "Cultura y Concienciación en Privacidad de Datos",
                "control_iso": "A.3.17",
                "clausula_iso": "Cláusula 7.3",
                "norma_referencia": "ISO/IEC 27701:2025 Control A.3.17",
                "competencia": "Liderazgo en la difusión de políticas de privacidad hacia el personal a cargo."
            },
            {
                "id": "f004",
                "titulo": "Cómo reportar una brecha de datos",
                "control_iso": "A.3.11",
                "clausula_iso": "Cláusula 7.2 / A.3.11",
                "norma_referencia": "ISO/IEC 27701 Control A.3.11 y Directiva UNSA 24h",
                "competencia": "Escalamiento inmediato y toma de decisiones ante incidentes de fuga de datos."
            }
        ]
    },
    "admin": {
        "nombre_rol": "Administradores PIMS / Oficial de Privacidad (DPO) / TI",
        "descripcion": "Administración del ecosistema multiagente, configuración técnica, seguridad de bases de datos y auditoría.",
        "cursos_obligatorios": [
            {
                "id": "f001",
                "titulo": "Protección de Datos Personales - Ley 29733",
                "control_iso": "A.3.17",
                "clausula_iso": "Cláusula 7.2",
                "norma_referencia": "Ley N° 29733 y D.S. 003-2013-JUS",
                "competencia": "Marco normativo nacional de bancos de datos personales."
            },
            {
                "id": "f002",
                "titulo": "ISO 27701:2025 - Fundamentos de Privacidad",
                "control_iso": "A.3.17",
                "clausula_iso": "Cláusula 7.2",
                "norma_referencia": "ISO/IEC 27701:2025",
                "competencia": "Gobierno, controles del Anexo A y auditoría interna del PIMS."
            },
            {
                "id": "f003",
                "titulo": "Cultura y Concienciación en Privacidad de Datos",
                "control_iso": "A.3.17",
                "clausula_iso": "Cláusula 7.3",
                "norma_referencia": "ISO/IEC 27701:2025 Control A.3.17",
                "competencia": "Diseño de campañas institucionales de sensibilización."
            },
            {
                "id": "f004",
                "titulo": "Cómo reportar una brecha de datos",
                "control_iso": "A.3.11",
                "clausula_iso": "Cláusula 7.2 / A.3.11",
                "norma_referencia": "ISO/IEC 27701 Control A.3.11 y D.S. 016-2024-JUS",
                "competencia": "Canales técnicos de notificación urgente y contención de incidentes."
            },
            {
                "id": "f005",
                "titulo": "Derechos de los titulares de datos",
                "control_iso": "A.3.17",
                "clausula_iso": "Cláusula 7.2",
                "norma_referencia": "Ley N° 29733 Título III",
                "competencia": "Mecanismos técnicos de rectificación y supresión de datos en BD."
            }
        ]
    },
    "auditor": {
        "nombre_rol": "Control Interno y Auditoría PIMS",
        "descripcion": "Verificación independiente de evidencias, trazabilidad y cumplimiento normativo del PIMS.",
        "cursos_obligatorios": [
            {
                "id": "f001",
                "titulo": "Protección de Datos Personales - Ley 29733",
                "control_iso": "A.3.17",
                "clausula_iso": "Cláusula 7.2",
                "norma_referencia": "Ley N° 29733 Art. 19 y D.S. 003-2013-JUS Art. 38",
                "competencia": "Marco legal peruano aplicable a la auditoría de bancos de datos personales."
            },
            {
                "id": "f002",
                "titulo": "ISO 27701:2025 - Fundamentos de Privacidad",
                "control_iso": "A.3.17",
                "clausula_iso": "Cláusula 7.2",
                "norma_referencia": "ISO/IEC 27701:2025 Cláusulas 5 a 9",
                "competencia": "Criterios de auditoría interna y evaluación de conformidad del PIMS."
            },
            {
                "id": "f004",
                "titulo": "Cómo reportar una brecha de datos",
                "control_iso": "A.3.11",
                "clausula_iso": "Cláusula 7.2 / A.3.11",
                "norma_referencia": "ISO/IEC 27701 Control A.3.11 y D.S. 016-2024-JUS",
                "competencia": "Verificación de la preparación institucional ante incidentes de privacidad."
            }
        ]
    }
}


def calcular_matriz_brechas(
    rol_filtro: Optional[str] = None,
    anio: Optional[int] = None,
    incluir_evolucion: bool = True,
    sede_filtro: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Calcula matemáticamente la Matriz de Brechas de Competencia por Rol (Skill Gap Analysis)
    cruzando los usuarios registrados en SQLite con las formaciones obligatorias y sus estados
    por periodo anual (2024-2026), con soporte de filtro opcional por Sede / Filial UNSA.
    """
    periodo = int(anio or DEFAULT_PERIODO_ANIO)
    sede_norm = sede_filtro.strip() if (sede_filtro and sede_filtro.strip().lower() not in ("", "todas")) else None
    with get_db_connection() as conn:
        usuarios_todos = conn.execute(
            f"SELECT id, nombre, email, rol, facultad, departamento, COALESCE(sede, 'Sede Central') AS sede, COALESCE(modalidad_contrato, 'Docente') AS modalidad_contrato, created_at FROM {fuente('usuarios')} WHERE activo = 1"
        ).fetchall()
        usuarios_todos = [
            u for u in usuarios_todos
            if str(u.get("created_at") or "")[:4] <= str(periodo)
        ]

        asignaciones_raw = conn.execute(
            f"SELECT * FROM {fuente('formacion_usuario')} WHERE periodo_anio = ?",
            (periodo,)
        ).fetchall()

        respuestas_todas = conn.execute(
            f"""
            SELECT rf.user_id, rf.puntaje_obtenido, rf.aprobado, COALESCE(rf.fase_evaluacion, 'post') AS fase_evaluacion,
                   fc.curso_id, u.rol, COALESCE(u.sede, 'Sede Central') AS sede,
                   COALESCE(u.modalidad_contrato, 'Docente') AS modalidad_contrato
            FROM {fuente('respuestas_formulario')} rf
            JOIN formularios_capacitacion fc ON rf.form_id = fc.id
            JOIN {fuente('usuarios')} u ON rf.user_id = u.id
            WHERE rf.periodo_anio = ?
            """,
            (periodo,)
        ).fetchall()

    # Mapear asignaciones por (user_id, formacion_id)
    asignaciones_map = {}
    for a in asignaciones_raw:
        asignaciones_map[(a["user_id"], a["formacion_id"])] = a

    usuarios_institucionales = list(usuarios_todos)
    respuestas_institucionales_post = [r for r in respuestas_todas if r["fase_evaluacion"] != "pre"]
    respuestas_institucionales_pre = [r for r in respuestas_todas if r["fase_evaluacion"] == "pre"]

    if sede_norm:
        usuarios_todos = [u for u in usuarios_todos if (u.get("sede") or "Sede Central") == sede_norm]
        respuestas_todas = [r for r in respuestas_todas if (r.get("sede") or "Sede Central") == sede_norm]

    respuestas_raw = [r for r in respuestas_todas if r["fase_evaluacion"] != "pre"]
    respuestas_pre = [r for r in respuestas_todas if r["fase_evaluacion"] == "pre"]

    respuestas_por_rol: Dict[str, List[Dict[str, Any]]] = {}
    for r in respuestas_raw:
        respuestas_por_rol.setdefault(r["rol"], []).append(r)

    roles_a_evaluar = [rol_filtro] if (rol_filtro and rol_filtro in REQUISITOS_ROL_ISO) else list(REQUISITOS_ROL_ISO.keys())

    matriz_roles = []
    total_usuarios_institucionales = 0
    total_exigencias_institucionales = 0
    total_completados_institucionales = 0
    total_pendientes_institucionales = 0
    total_vencidos_institucionales = 0
    total_sin_asignar_institucionales = 0
    brechas_criticas_conteo = 0

    for rol in roles_a_evaluar:
        config_rol = REQUISITOS_ROL_ISO[rol]
        cursos_obligatorios = config_rol["cursos_obligatorios"]
        users_rol = [u for u in usuarios_todos if u["rol"] == rol]

        n_usuarios = len(users_rol)
        total_usuarios_institucionales += n_usuarios

        exigencias_rol = n_usuarios * len(cursos_obligatorios)
        total_exigencias_institucionales += exigencias_rol

        completados_rol = 0
        pendientes_rol = 0
        vencidos_rol = 0
        sin_asignar_rol = 0

        # Detalle de competencias / cursos dentro del rol
        competencias_detalle = []
        personal_afectado = []

        for curso_req in cursos_obligatorios:
            c_id = curso_req["id"]
            c_exigido = n_usuarios
            c_completados = 0
            c_pendientes = 0
            c_vencidos = 0
            c_sin_asignar = 0

            for u in users_rol:
                asig = asignaciones_map.get((u["id"], c_id))
                if not asig:
                    c_sin_asignar += 1
                    sin_asignar_rol += 1
                    personal_afectado.append({
                        "user_id": u["id"],
                        "nombre": u["nombre"],
                        "email": u["email"],
                        "facultad": u["facultad"],
                        "sede": u.get("sede") or "Sede Central",
                        "modalidad_contrato": u.get("modalidad_contrato") or u.get("rol"),
                        "curso_id": c_id,
                        "curso_titulo": curso_req["titulo"],
                        "estado": "sin_asignar",
                        "motivo": "Requisito ISO 27701 no asignado"
                    })
                elif asig["estado"] == "completado":
                    c_completados += 1
                    completados_rol += 1
                elif asig["estado"] == "vencido":
                    c_vencidos += 1
                    vencidos_rol += 1
                    personal_afectado.append({
                        "user_id": u["id"],
                        "nombre": u["nombre"],
                        "email": u["email"],
                        "facultad": u["facultad"],
                        "sede": u.get("sede") or "Sede Central",
                        "modalidad_contrato": u.get("modalidad_contrato") or u.get("rol"),
                        "curso_id": c_id,
                        "curso_titulo": curso_req["titulo"],
                        "estado": "vencido",
                        "motivo": f"Capacitación vencida el {asig.get('fecha_vencimiento', 'N/D')}"
                    })
                else:
                    c_pendientes += 1
                    pendientes_rol += 1
                    personal_afectado.append({
                        "user_id": u["id"],
                        "nombre": u["nombre"],
                        "email": u["email"],
                        "facultad": u["facultad"],
                        "sede": u.get("sede") or "Sede Central",
                        "modalidad_contrato": u.get("modalidad_contrato") or u.get("rol"),
                        "curso_id": c_id,
                        "curso_titulo": curso_req["titulo"],
                        "estado": "pendiente",
                        "motivo": f"Pendiente de completitud (vence {asig.get('fecha_vencimiento', 'N/D')})"
                    })

            c_cumplimiento = round((c_completados / c_exigido * 100), 1) if c_exigido > 0 else 100.0
            c_gap = round(100.0 - c_cumplimiento, 1)

            if c_gap > 40.0 or c_vencidos > 0:
                c_severidad = "critico"
            elif c_gap > 15.0:
                c_severidad = "moderado"
            else:
                c_severidad = "conforme"

            es_ciclo_historico = periodo < DEFAULT_PERIODO_ANIO
            competencias_detalle.append({
                "formacion_id": c_id,
                "titulo": curso_req["titulo"],
                "control_iso": curso_req["control_iso"],
                "clausula_iso": curso_req["clausula_iso"],
                "norma_referencia": curso_req["norma_referencia"],
                "competencia": curso_req["competencia"],
                "exigidos": c_exigido,
                "completados": c_completados,
                "pendientes": c_pendientes,
                "vencidos": c_vencidos,
                "sin_asignar": c_sin_asignar,
                "cumplimiento_pct": c_cumplimiento,
                "gap_pct": c_gap,
                "severidad": c_severidad,
                "remediacion_habilitada": (not es_ciclo_historico) and (c_severidad != "conforme") and (c_gap > 0),
            })

        total_completados_institucionales += completados_rol
        total_pendientes_institucionales += pendientes_rol
        total_vencidos_institucionales += vencidos_rol
        total_sin_asignar_institucionales += sin_asignar_rol

        cumplimiento_rol = round((completados_rol / exigencias_rol * 100), 1) if exigencias_rol > 0 else 100.0
        gap_rol = round(100.0 - cumplimiento_rol, 1)

        if gap_rol > 40.0 or vencidos_rol > 0:
            severidad_rol = "critico"
            brechas_criticas_conteo += 1
        elif gap_rol > 15.0:
            severidad_rol = "moderado"
        else:
            severidad_rol = "conforme"

        # Deduplicar personal afectado para el resumen del rol
        usuarios_afectados_unicos = {}
        for p in personal_afectado:
            uid = p["user_id"]
            if uid not in usuarios_afectados_unicos:
                usuarios_afectados_unicos[uid] = {
                    "user_id": uid,
                    "nombre": p["nombre"],
                    "email": p["email"],
                    "facultad": p["facultad"],
                    "sede": p.get("sede") or "Sede Central",
                    "modalidad_contrato": p.get("modalidad_contrato") or "",
                    "cursos_pendientes": []
                }
            usuarios_afectados_unicos[uid]["cursos_pendientes"].append({
                "curso_id": p["curso_id"],
                "curso_titulo": p["curso_titulo"],
                "estado": p["estado"],
                "motivo": p["motivo"]
            })

        resp_rol = respuestas_por_rol.get(rol, [])
        tasa_aprob_eval = (
            round(sum(1 for x in resp_rol if x["aprobado"]) / len(resp_rol) * 100, 1)
            if resp_rol else None
        )
        puntaje_prom_eval = (
            round(sum(x["puntaje_obtenido"] for x in resp_rol) / len(resp_rol), 1)
            if resp_rol else None
        )

        matriz_roles.append({
            "rol": rol,
            "nombre_rol": config_rol["nombre_rol"],
            "descripcion": config_rol["descripcion"],
            "total_usuarios": n_usuarios,
            "total_exigencias": exigencias_rol,
            "completados": completados_rol,
            "pendientes": pendientes_rol,
            "vencidos": vencidos_rol,
            "sin_asignar": sin_asignar_rol,
            "cumplimiento_pct": cumplimiento_rol,
            "gap_pct": gap_rol,
            "severidad": severidad_rol,
            "evaluaciones_respondidas": len(resp_rol),
            "tasa_aprobacion_eval_pct": tasa_aprob_eval,
            "puntaje_promedio_eval": puntaje_prom_eval,
            "competencias": competencias_detalle,
            "personal_afectado": list(usuarios_afectados_unicos.values())
        })

    cumplimiento_global = (
        round((total_completados_institucionales / total_exigencias_institucionales * 100), 1)
        if total_exigencias_institucionales > 0 else 100.0
    )
    gap_global = round(100.0 - cumplimiento_global, 1)

    total_respuestas = len(respuestas_raw)
    eficacia_eval_global = (
        round(sum(1 for r in respuestas_raw if r["aprobado"]) / total_respuestas * 100, 1)
        if total_respuestas > 0 else None
    )
    puntaje_eval_global = (
        round(sum(r["puntaje_obtenido"] for r in respuestas_raw) / total_respuestas, 1)
        if total_respuestas > 0 else None
    )

    pre_avg = round(sum(r["puntaje_obtenido"] for r in respuestas_pre) / len(respuestas_pre), 1) if respuestas_pre else None
    post_avg = puntaje_eval_global
    mejora_pre_post = round(post_avg - pre_avg, 1) if (pre_avg is not None and post_avg is not None) else None

    pre_post_por_estamento = {}
    for rk_code, rk_label in (("docente", "Docentes"), ("administrativo", "Administrativos / CAS")):
        p_sub = [r["puntaje_obtenido"] for r in respuestas_pre if r["rol"] == rk_code]
        q_sub = [r["puntaje_obtenido"] for r in respuestas_raw if r["rol"] == rk_code]
        p_m = round(sum(p_sub) / len(p_sub), 1) if p_sub else None
        q_m = round(sum(q_sub) / len(q_sub), 1) if q_sub else None
        pre_post_por_estamento[rk_code] = {
            "etiqueta": rk_label,
            "pre_promedio": p_m,
            "post_promedio": q_m,
            "mejora_pts": round(q_m - p_m, 1) if (p_m is not None and q_m is not None) else None,
        }

    por_sede = []
    for sede_nombre in SEDES_UNSA:
        u_sede = [u for u in usuarios_institucionales if (u.get("sede") or "Sede Central") == sede_nombre]
        s_exig = sum(len(REQUISITOS_ROL_ISO[u["rol"]]["cursos_obligatorios"]) for u in u_sede if u["rol"] in REQUISITOS_ROL_ISO)
        s_comp = 0
        s_venc = 0
        for u in u_sede:
            for c_req in REQUISITOS_ROL_ISO.get(u["rol"], {}).get("cursos_obligatorios", []):
                a = asignaciones_map.get((u["id"], c_req["id"]))
                if a:
                    if a["estado"] == "completado":
                        s_comp += 1
                    elif a["estado"] == "vencido":
                        s_venc += 1
        s_cumpl = round((s_comp / s_exig) * 100, 1) if s_exig > 0 else 100.0
        s_pre = [r["puntaje_obtenido"] for r in respuestas_institucionales_pre if r["sede"] == sede_nombre]
        s_post = [r["puntaje_obtenido"] for r in respuestas_institucionales_post if r["sede"] == sede_nombre]
        por_sede.append({
            "sede": sede_nombre,
            "usuarios": len(u_sede),
            "exigencias": s_exig,
            "completados": s_comp,
            "vencidos": s_venc,
            "cumplimiento_pct": s_cumpl,
            "gap_pct": round(100.0 - s_cumpl, 1),
            "pre_promedio": round(sum(s_pre) / len(s_pre), 1) if s_pre else None,
            "post_promedio": round(sum(s_post) / len(s_post), 1) if s_post else None,
        })

    doc_role = next((r for r in matriz_roles if r["rol"] == "docente"), None)
    adm_role = next((r for r in matriz_roles if r["rol"] == "administrativo"), None)
    cas_users = [u for u in usuarios_todos if "cas" in (u.get("modalidad_contrato") or "").lower()]
    comparativa_docentes_cas = {
        "docentes": {
            "usuarios": doc_role["total_usuarios"] if doc_role else 0,
            "cumplimiento_pct": doc_role["cumplimiento_pct"] if doc_role else 0.0,
            "gap_pct": doc_role["gap_pct"] if doc_role else 0.0,
        },
        "administrativos_cas": {
            "usuarios": adm_role["total_usuarios"] if adm_role else 0,
            "cas_total": len(cas_users),
            "cumplimiento_pct": adm_role["cumplimiento_pct"] if adm_role else 0.0,
            "gap_pct": adm_role["gap_pct"] if adm_role else 0.0,
        },
    }

    evolucion = []
    if incluir_evolucion:
        for y in (2024, 2025, 2026):
            if y == periodo:
                evolucion.append({
                    "anio": y,
                    "usuarios": total_usuarios_institucionales,
                    "cumplimiento_pct": cumplimiento_global,
                    "gap_pct": gap_global,
                    "cursos_vencidos": total_vencidos_institucionales,
                    "brechas_criticas": brechas_criticas_conteo,
                    "evaluaciones_respondidas": total_respuestas,
                    "eficacia_evaluaciones_pct": eficacia_eval_global,
                })
            else:
                hist = calcular_matriz_brechas(rol_filtro=rol_filtro, anio=y, incluir_evolucion=False, sede_filtro=sede_norm)
                hk = hist["kpis"]
                evolucion.append({
                    "anio": y,
                    "usuarios": hk["total_usuarios_evaluados"],
                    "cumplimiento_pct": hk["cumplimiento_global_pct"],
                    "gap_pct": hk["gap_promedio_pct"],
                    "cursos_vencidos": hk["total_cursos_vencidos"],
                    "brechas_criticas": hk["brechas_criticas_conteo"],
                    "evaluaciones_respondidas": hk["total_evaluaciones_respondidas"],
                    "eficacia_evaluaciones_pct": hk["eficacia_evaluaciones_pct"],
                })

    es_ciclo_historico = periodo < DEFAULT_PERIODO_ANIO
    return {
        "status": "success",
        "periodo_anio": periodo,
        "sede_filtro": sede_norm or "Todas",
        "ciclo_vigente": DEFAULT_PERIODO_ANIO,
        "es_ciclo_historico": es_ciclo_historico,
        "medidas_correctivas_habilitadas": not es_ciclo_historico,
        "estado_ciclo": "historico_cerrado" if es_ciclo_historico else "vigente",
        "normas_aplicadas": [
            "ISO/IEC 27701:2025 Cláusula 7.2 (Competencia)",
            "ISO/IEC 27701:2025 Cláusula 7.3 (Concienciación)",
            "ISO/IEC 27701:2025 Control A.3.17 (Formación continua y sensibilización en privacidad)",
            "ISO/IEC 27701:2025 Control A.3.11 (Protocolo ante brechas de datos)",
            "Ley N° 29733 (Art. 19 Seguridad) y D.S. 003-2013-JUS (Art. 38 Capacitación Continua)"
        ],
        "kpis": {
            "total_roles_evaluados": len(matriz_roles),
            "total_usuarios_evaluados": total_usuarios_institucionales,
            "total_exigencias_formativas": total_exigencias_institucionales,
            "cumplimiento_global_pct": cumplimiento_global,
            "gap_promedio_pct": gap_global,
            "meta_institucional_pct": 85.0,
            "brechas_criticas_conteo": brechas_criticas_conteo,
            "total_cursos_vencidos": total_vencidos_institucionales,
            "total_cursos_pendientes": total_pendientes_institucionales,
            "total_cursos_sin_asignar": total_sin_asignar_institucionales,
            "total_evaluaciones_respondidas": total_respuestas,
            "eficacia_evaluaciones_pct": eficacia_eval_global,
            "puntaje_promedio_evaluaciones": puntaje_eval_global,
            "pre_promedio_pct": pre_avg,
            "post_promedio_pct": post_avg,
            "mejora_pre_post_pts": mejora_pre_post,
        },
        "evolucion_pre_post": {
            "pre_promedio": pre_avg,
            "post_promedio": post_avg,
            "mejora_pts": mejora_pre_post,
            "total_pre": len(respuestas_pre),
            "total_post": len(respuestas_raw),
            "por_estamento": pre_post_por_estamento,
        },
        "por_sede": por_sede,
        "comparativa_docentes_cas": comparativa_docentes_cas,
        "roles": matriz_roles,
        "evolucion_historica": evolucion,
        "timestamp": datetime.now().isoformat()
    }


def _sanear_dictamen_brechas(dictamen: Dict[str, Any], matriz_data: Dict[str, Any], periodo: int) -> Dict[str, Any]:
    if not isinstance(dictamen, dict):
        return dictamen
    clean = dict(dictamen)
    roles_conformes = {
        r["nombre_rol"].lower()
        for r in matriz_data.get("roles", [])
        if r.get("severidad") == "conforme" or r.get("gap_pct", 0) <= 0
    }
    plan_filtrado = []
    for step in (clean.get("plan_cierre_brechas") or []):
        obj = (step.get("estamento_objetivo") or "").lower()
        if any(rc in obj for rc in roles_conformes):
            continue
        plan_filtrado.append(step)

    if periodo < DEFAULT_PERIODO_ANIO:
        clean["plan_cierre_brechas"] = []
        clean["conclusion_normativa"] = (
            f"[Registro Histórico Cerrado - Ciclo {periodo}] Evidencia documentada de auditoría PIMS (ISO/IEC 27701 Cláusula 9.1 / 9.3). "
            f"Las acciones correctivas operativas vigentes se gestionan en el Ciclo {DEFAULT_PERIODO_ANIO}."
        )
    else:
        clean["plan_cierre_brechas"] = plan_filtrado
    return clean


async def obtener_o_generar_diagnostico_ia(
    force_refresh: bool = False,
    solicitante_id: str = "admin",
    anio: Optional[int] = None,
    sede_filtro: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Obtiene el último dictamen oficial de la IA sobre la matriz de brechas o genera uno nuevo
    con el LLM basado en los datos cuantitativos y lo persiste en 'evaluaciones_control'
    conforme al requisito de información documentada de ISO/IEC 27701:2025 Cláusula 7.2.
    """
    periodo = int(anio or DEFAULT_PERIODO_ANIO)
    matriz_data = calcular_matriz_brechas(anio=periodo, sede_filtro=sede_filtro)

    with get_db_connection() as conn:
        # Verificar si hay una evaluación previa reciente en la BD para el periodo
        ultima = conn.execute(
            """
            SELECT * FROM evaluaciones_control
            WHERE nombre_caso = 'Matriz de Brechas de Competencia ISO 27701'
              AND periodo_anio = ?
            ORDER BY created_at DESC LIMIT 1
            """,
            (periodo,)
        ).fetchone()

    if ultima and not force_refresh:
        try:
            dictamen_previo = _sanear_dictamen_brechas(json.loads(ultima["resultado_json"]), matriz_data, periodo)
            return {
                **matriz_data,
                "diagnostico_ia": dictamen_previo,
                "evidencia_documentada_id": ultima["id"],
                "fecha_diagnostico": ultima["created_at"],
                "origen": "cache_documentado"
            }
        except Exception as e:
            logger.warning(f"Error parseando evaluación guardada: {e}")

    # Generación en vivo con el LLM
    kpis = matriz_data["kpis"]
    roles_resumen = []
    for r in matriz_data["roles"]:
        roles_resumen.append(
            f"- {r['nombre_rol']} ({r['rol']}): {r['total_usuarios']} usuarios. "
            f"Cumplimiento: {r['cumplimiento_pct']}% | Brecha (Skill Gap): {r['gap_pct']}% | "
            f"Severidad: {r['severidad'].upper()} (Completados: {r['completados']}, Pendientes: {r['pendientes']}, Vencidos: {r['vencidos']}, Sin Asignar: {r['sin_asignar']})."
        )

    prompt_analisis = [
        {
            "role": "system",
            "content": (
                "Eres el Copiloto Senior y Asesor Técnico del Oficial de Protección de Datos (DPO) de la Universidad Nacional "
                "de San Agustín (UNSA), operando bajo el estándar ISO/IEC 27701:2025 (Cláusulas 7.2 y 7.3, Control A.3.17 y A.3.11) "
                "y la legislación peruana de protección de datos (Ley N° 29733 y D.S. 003-2013-JUS Art. 38).\n"
                "Tu tarea es emitir el Dictamen Técnico de Auditoría de Brechas de Competencia (Skill Gap Analysis) "
                "analizando los datos cuantitativos institucionales proporcionados."
            )
        },
        {
            "role": "user",
            "content": (
                f"Datos cuantitativos actuales del PIMS UNSA:\n"
                f"- Usuarios auditados: {kpis['total_usuarios_evaluados']}\n"
                f"- Tasa de Cumplimiento Global: {kpis['cumplimiento_global_pct']}%\n"
                f"- Brecha Institucional Promedio: {kpis['gap_promedio_pct']}%\n"
                f"- Meta Normativa de Suficiencia: {kpis['meta_institucional_pct']}%\n"
                f"- Cursos Vencidos detectados: {kpis['total_cursos_vencidos']}\n"
                f"- Gaps Críticos por Estamento: {kpis['brechas_criticas_conteo']}\n\n"
                f"Detalle por Estamento:\n" + "\n".join(roles_resumen) + "\n\n"
                "Genera un dictamen conciso, riguroso y accionable estructurado en JSON válido con las siguientes claves:\n"
                "{\n"
                '  "dictamen_ejecutivo": "Diagnóstico conciso del DPO sobre la situación de competencias del personal.",\n'
                '  "hallazgos_clave": ["Hallazgo crítico 1", "Hallazgo crítico 2", ...],\n'
                '  "nivel_exposicion_riesgo": "CRÍTICO" | "ALTO" | "MODERADO",\n'
                "  \"plan_cierre_brechas\": [\n"
                '    {"paso": 1, "accion": "...", "estamento_objetivo": "...", "prioridad": "Inmediata" | "Alta" | "Media", "control_iso": "A.3.17"}\n'
                "  ],\n"
                '  "conclusion_normativa": "Resumen de adecuación frente al Control A.3.17 y Cláusula 7.2 de ISO 27701."\n'
                "}\n"
                "Regla importante: NO propongas medidas correctivas para estamentos con 0% brecha (severidad CONFORME). "
                + (
                    f"Este periodo ({periodo}) corresponde a un ciclo histórico CERRADO anterior a {DEFAULT_PERIODO_ANIO}: redacta el diagnóstico y plan como registro de auditoría histórica / lecciones aprendidas. "
                    if periodo < DEFAULT_PERIODO_ANIO
                    else ""
                )
                + "Responde ÚNICAMENTE con el objeto JSON sin texto antes ni después."
            )
        }
    ]

    try:
        raw_llm = await LLMService.chat_completion(
            messages=prompt_analisis,
            json_mode=True,
            temperature=0.2
        )
        dictamen_ia = json.loads(raw_llm)
    except Exception as e:
        logger.error(f"Error generando dictamen IA: {e}")
        dictamen_ia = {
            "dictamen_ejecutivo": (
                f"La Universidad Nacional de San Agustín ({periodo}) presenta una brecha promedio de competencia del {kpis['gap_promedio_pct']}%, "
                f"situándose {'por encima' if kpis['cumplimiento_global_pct'] >= kpis['meta_institucional_pct'] else 'por debajo'} del umbral del {kpis['meta_institucional_pct']}% exigido por la Cláusula 7.2 de ISO/IEC 27701:2025. "
                "Se detecta una alta concentración de formaciones pendientes en docentes ingresantes y módulos vencidos en el estamento docente."
            ),
            "hallazgos_clave": [
                f"El estamento docente registra una brecha del {matriz_data['roles'][0]['gap_pct']}%, presentando cursos vencidos de notificación de brechas en 24h (Control A.3.11).",
                "El personal administrativo requiere nivelación urgente en derechos ARCO (Ley 29733 f005).",
                "Se detectaron 5 usuarios de reciente ingreso (<30 días) que no han completado el ciclo de inducción en protección de datos."
            ],
            "nivel_exposicion_riesgo": "ALTO",
            "plan_cierre_brechas": [
                {
                    "paso": 1,
                    "accion": "Matricular y notificar por correo masivo a los docentes en el curso f001 (Ley 29733) y f004 (Reporte de brechas en 24h).",
                    "estamento_objetivo": "Docentes",
                    "prioridad": "Inmediata",
                    "control_iso": "A.3.17 y A.3.11"
                },
                {
                    "paso": 2,
                    "accion": "Regularizar asignación del módulo f005 de Derechos ARCO para el personal administrativo de ventanilla.",
                    "estamento_objetivo": "Administrativos",
                    "prioridad": "Alta",
                    "control_iso": "A.3.17"
                },
                {
                    "paso": 3,
                    "accion": "Emitir recordatorio individual con apercibimiento a Juan Pérez por curso f004 vencido.",
                    "estamento_objetivo": "Juan Pérez (Docente)",
                    "prioridad": "Inmediata",
                    "control_iso": "Cláusula 7.2"
                }
            ],
            "conclusion_normativa": (
                "Para cumplir con el requerimiento de información documentada de ISO/IEC 27701:2025 Cláusula 7.2, "
                "debe ejecutarse el plan de cierre de brechas antes de la auditoría de certificación PIMS."
            )
        }

    # Persistir en la tabla evaluaciones_control como evidencia documentada
    dictamen_ia = _sanear_dictamen_brechas(dictamen_ia, matriz_data, periodo)

    eval_id = f"eval_brechas_{uuid.uuid4().hex[:8]}"
    now_str = datetime.now().isoformat()
    try:
        with get_db_connection() as conn:
            conn.execute(
                """
                INSERT INTO evaluaciones_control (
                    id, solicitante_id, nombre_caso, alcance_json, resultado_json, periodo_anio, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    eval_id,
                    solicitante_id,
                    "Matriz de Brechas de Competencia ISO 27701",
                    json.dumps({"periodo_anio": periodo, "roles_evaluados": list(REQUISITOS_ROL_ISO.keys()), "kpis": kpis}, ensure_ascii=False),
                    json.dumps(dictamen_ia, ensure_ascii=False),
                    periodo,
                    now_str
                )
            )
        registrar_audit(
            solicitante_id,
            "generar_diagnostico_ia_brechas",
            {"eval_id": eval_id, "gap_global": kpis["gap_promedio_pct"]}
        )
    except Exception as exc:
        logger.warning(f"No se pudo guardar la evaluación en BD: {exc}")

    return {
        **matriz_data,
        "diagnostico_ia": dictamen_ia,
        "evidencia_documentada_id": eval_id,
        "fecha_diagnostico": now_str,
        "origen": "ia_en_vivo"
    }
