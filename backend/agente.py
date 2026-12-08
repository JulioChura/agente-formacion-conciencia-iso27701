import json
import logging
import re
import uuid
from datetime import datetime, timedelta
from typing import Dict, Any, List, Optional
from langchain_core.messages import BaseMessage, HumanMessage, AIMessage, SystemMessage
from langgraph.graph import StateGraph, END
from langgraph.types import interrupt, Command

from config import DB_PATH, DEFAULT_PERIODO_ANIO
from state import PIMSState
from prompts import SYSTEM_PROMPT, INTENT_CLASSIFICATION_PROMPT
from rag import buscar_normativa_iso, buscar_politica_negocio
from mcp_client import MCPClient
from db import fuente, get_db_connection
from actions import registrar_accion_pendiente, ejecutar_accion_preparada, is_approval_text, check_approval_semantic
from llm_service import LLMService
from skill_loader import cargar_skill_definicion

logger = logging.getLogger("agente")

# Checkpointer en memoria para persistencia de estado de LangGraph
from langgraph.checkpoint.memory import MemorySaver

checkpointer = MemorySaver()
logger.info("Checkpointer MemorySaver configurado para LangGraph.")


_SEDES_CLAVE = (("caman", "Filial Camaná"), ("mollendo", "Filial Mollendo"), ("pedregal", "Filial El Pedregal"),
                ("central", "Sede Central"))


def _normalizar_sede(raw_sede: Optional[str], texto: str = "") -> Optional[str]:
    # Una pregunta comparativa que nombra varias sedes (o «por sede», «filiales») abarca todas: sin filtro.
    for cand in (raw_sede or "", texto or ""):
        low = cand.strip().lower()
        if sum(1 for clave, _ in _SEDES_CLAVE if clave in low) >= 2 or any(
                w in low for w in ("por sede", "sedes", "filiales", "todas las sedes")):
            return None
    for cand in (raw_sede or "", texto or ""):
        low = cand.strip().lower()
        if not low:
            continue
        if "caman" in low:
            return "Filial Camaná"
        if "mollendo" in low:
            return "Filial Mollendo"
        if "pedregal" in low:
            return "Filial El Pedregal"
        if "sede central" in low or "central" in low:
            return "Sede Central"
    return None


def _normalizar_facultad(raw_fac: Optional[str], texto: str = "") -> Optional[str]:
    for candidate in (raw_fac or "", texto or ""):
        low = candidate.strip().lower()
        if not low:
            continue
        if "administraci" in low and ("central" in low or "facultad" in low or raw_fac):
            return "Administración Central"
        if "social" in low:
            return "Sociales"
        if "ingenier" in low:
            return "Ingeniería"
        if "medicina" in low:
            return "Medicina"
        if "derecho" in low:
            return "Derecho"
    if raw_fac:
        cleaned = re.sub(r"^(?:facultad|área|area)\s+de\s+", "", raw_fac.strip(), flags=re.IGNORECASE)
        return cleaned or None
    return None


def _detectar_campana_heatmap(texto: str):
    t_low = (texto or "").lower()
    if not any(w in t_low for w in ("campañ", "campan", "sensibiliz", "eje", "comunicado preventivo")):
        return None
    from heatmap import EJES_RIESGO_PII

    for eje_id, meta in EJES_RIESGO_PII.items():
        if eje_id in t_low or meta["nombre"].lower() in t_low:
            return eje_id, meta
    keyword_map = {
        "phishing_social": ("phishing", "ingeniería social", "ingenieria social"),
        "fuga_investigacion": ("fuga de pii", "investigación y docencia", "investigacion y docencia"),
        "derechos_arco": ("derechos arco", "trámite de derechos", "tramite de derechos"),
        "retencion_custodia": ("retención indebida", "retencion indebida", "custodia de archivos"),
        "consentimiento_digital": ("consentimiento digital", "transparencia web"),
        "respuesta_brechas": ("respuesta tardía", "respuesta tardia", "reporte de brechas", "24h"),
    }
    for eje_id, kws in keyword_map.items():
        if any(k in t_low for k in kws):
            return eje_id, EJES_RIESGO_PII[eje_id]
    return None


def _prioridad_real_sql() -> str:
    return (
        "CASE "
        "WHEN LOWER(email) IN ('juliochura68@gmail.com', 'churajulio68@gmail.com', 'jchuraaca@unsa.edu.pe') THEN 0 "
        "WHEN LOWER(email) NOT LIKE '%@unsa.edu.pe' THEN 1 "
        "ELSE 2 END"
    )


def _resolver_usuarios_especificos(
    last_text: str,
    entidades: Dict[str, Any],
    user_rol: str,
    user_facultad: Optional[str],
    user_id: Optional[str],
    conn,
):
    """
    Resuelve usuarios concretos mencionados por ID exacto, email con '@' o nombre respetando RBAC.
    Prioriza coincidencia exacta por user_id/email sobre coincidencia difusa por nombre para evitar
    homónimos o palabras genéricas como 'central'.
    """
    email_mencionado = (entidades.get("email_destinatario") or "").strip().lower()
    uid_entidad = (entidades.get("user_id_destinatario") or "").strip().lower()
    email_regex = [e.lower() for e in re.findall(r'[\w\.-]+@[\w\.-]+\.\w+', last_text or "")]
    target_emails = []
    for e in ([email_mencionado] if "@" in email_mencionado else []) + email_regex:
        if e and e not in target_emails:
            target_emails.append(e)

    tokens_texto = set(re.findall(r'[\w\.-]+', (last_text or "").lower()))
    nombre_entidad = (entidades.get("nombre_destinatario") or "").strip().lower()
    palabras_genericas = {
        "nuevo", "nuevos", "usuario", "usuarios", "docente", "docentes", "profe", "profesores",
        "administrativo", "administrativos", "jefe", "jefes", "jefaturas", "auditor", "auditores",
        "admin", "admins", "estamento", "facultad", "personal", "todos", "unidad", "unidades",
        "curso", "cursos", "correo", "meet", "reunion", "reunión", "privacidad", "central",
        "sede", "filial", "mollendo", "camana", "camaná", "pedregal", "dpo", "pendientes",
        "convocatoria", "control", "normativa", "reglamento",
    }

    todos_users = conn.execute(
        f"""
        SELECT id, nombre, email, rol, facultad, departamento,
               COALESCE(sede, 'Sede Central') AS sede,
               COALESCE(modalidad_contrato, rol) AS modalidad_contrato
        FROM usuarios WHERE activo = 1 ORDER BY {_prioridad_real_sql()}, id
        """
    ).fetchall()

    permitidos = []
    for u in todos_users:
        if user_rol in ("docente", "administrativo", "estudiante") and u["id"] != user_id:
            continue
        if user_rol == "jefe" and user_facultad and u["facultad"] != user_facultad and u["id"] != user_id:
            continue
        permitidos.append(u)

    # Nivel 1: Coincidencia exacta por user_id o email completo (elimina ambigüedad entre homónimos)
    exact_matches = []
    seen_exact = set()
    for u in permitidos:
        u_id = u["id"].lower()
        u_id_compact = u_id.replace(".", "")
        u_em = u["email"].lower()

        id_coincide = (
            (u_id in tokens_texto)
            or (u_id_compact in tokens_texto)
            or (uid_entidad and (u_id == uid_entidad or u_id_compact == uid_entidad))
            or (nombre_entidad and u_id == nombre_entidad)
        )
        email_coincide = any(em == u_em for em in target_emails)
        if id_coincide or email_coincide:
            if u["id"] not in seen_exact:
                seen_exact.add(u["id"])
                exact_matches.append(dict(u))

    if exact_matches:
        matched_emails = {m["email"].lower() for m in exact_matches}
        external_emails = [em for em in target_emails if em not in matched_emails]
        return exact_matches, external_emails

    # Nivel 2: Coincidencia por nombre extraído o token de alias explícito (ej. 'UsuarioDocenteCamana')
    matched = []
    seen_ids = set()
    for u in permitidos:
        u_nom = u["nombre"].lower()
        u_nom_compact = u_nom.replace(" ", "")
        u_em = u["email"].lower()

        email_parcial = any(em in u_em for em in target_emails)
        nom_token_coincide = any(
            len(tok) >= 8 and tok not in palabras_genericas and u_nom_compact.startswith(tok)
            for tok in tokens_texto
        )
        nom_coincide = (
            (
                bool(nombre_entidad)
                and len(nombre_entidad) >= 4
                and nombre_entidad not in palabras_genericas
                and (nombre_entidad in u_nom or nombre_entidad.replace(" ", "") in u_nom_compact)
            )
            or nom_token_coincide
        )
        if email_parcial or nom_coincide:
            if u["id"] not in seen_ids:
                seen_ids.add(u["id"])
                matched.append(dict(u))

    matched_emails = {m["email"].lower() for m in matched}
    external_emails = [em for em in target_emails if em not in matched_emails]
    return matched, external_emails


def _normalizar_rol_entidad(texto, entidades):
    texto_lower = (texto or "").lower()
    if re.search(r"\badministrativ", texto_lower):
        entidades["rol"] = "administrativo"
    elif re.search(r"\bdocente|\bprofe", texto_lower):
        entidades["rol"] = "docente"
    elif re.search(r"\bjefe|\bjefatur|\bdirecci", texto_lower):
        entidades["rol"] = "jefe"
    elif re.search(r"\bauditor", texto_lower):
        entidades["rol"] = "auditor"
    elif re.search(r"\badministrador|\badmins?\b", texto_lower):
        entidades["rol"] = "admin"
    else:
        entidades.pop("rol", None)
    return entidades


def _agrupar_usuarios(usuarios):
    grupos = {}
    vistos = set()
    ordenados = sorted(
        usuarios,
        key=lambda item: (
            (item.get("facultad") or "Sin facultad"),
            (item.get("departamento") or "Sin departamento"),
            (item.get("nombre") or ""),
        ),
    )
    for usuario in ordenados:
        user_id = usuario.get("id")
        if not user_id or user_id in vistos:
            continue
        vistos.add(user_id)
        facultad = usuario.get("facultad") or "Sin facultad"
        departamento = usuario.get("departamento") or "Sin departamento"
        grupos.setdefault(facultad, {}).setdefault(departamento, []).append({
            "id": user_id,
            "nombre": usuario.get("nombre") or user_id,
            "rol": usuario.get("rol") or "",
            "email": usuario.get("email") or "",
        })

    return [
        {
            "facultad": facultad,
            "total": sum(len(items) for items in departamentos.values()),
            "departamentos": [
                {
                    "nombre": departamento,
                    "total": len(items),
                    "personal": items,
                }
                for departamento, items in departamentos.items()
            ],
        }
        for facultad, departamentos in grupos.items()
    ]


def _render_usuarios_agrupados(tool_result):
    agrupado = tool_result.get("agrupado_por_facultad") or []
    if not agrupado:
        return "No se encontraron usuarios con los filtros solicitados."

    lineas = [
        "### Personal por facultad y departamento",
        "**Total de usuarios: " + str(tool_result.get("total", 0)) + "**",
        "",
    ]
    for facultad in agrupado:
        lineas.append("#### " + facultad["facultad"] + " (" + str(facultad["total"]) + ")")
        for departamento in facultad["departamentos"]:
            lineas.append("**" + departamento["nombre"] + "** (" + str(departamento["total"]) + ")")
            for persona in departamento["personal"]:
                lineas.append("- `" + persona["id"] + "` — " + persona["nombre"] + " (" + persona["rol"] + ")")
            lineas.append("")
    return "\n".join(lineas).strip()


# ==============================================================================
# NODOS DEL GRAFO LANGGRAPH (9 Nodos)
# ==============================================================================

# 1. Nodo: entry
async def node_entry(state: PIMSState) -> Dict[str, Any]:
    """
    Recibe el input, asegura estado inicializado y carga activamente el archivo SKILL.md.
    """
    skill_text = cargar_skill_definicion()
    logger.info(f"[LangGraph Flow: node_entry] SKILL.md cargado en el estado ({len(skill_text)} bytes) para usuario: {state.get('user_id')}")
    return {
        "rag_context": state.get("rag_context", []),
        "requires_approval": False,
        "tool_result": None,
        "skill_content": skill_text
    }

# 2. Nodo: classify_intent
async def node_classify_intent(state: PIMSState) -> Dict[str, Any]:
    """
    Clasifica CUALQUIER petición del usuario directamente mediante el LLM,
    inyectando el contexto dinámico de SKILL.md y los mensajes recientes para que el LLM
    determine la intención, las entidades y el nodo destino del grafo LangGraph.
    """
    messages = state.get("messages", [])
    last_text = messages[-1].content if messages else ""
    user_rol = state.get("user_rol", "docente")
    skill_context = (state.get("skill_content") or "").strip()

    # Detección de aprobación previa si el usuario está respondiendo a una acción HITL pendiente
    if state.get("pending_action"):
        approval_check = await check_approval_semantic(last_text, pending_action=state.get("pending_action"))
        if approval_check is not None:
            return {
                "intent": "confirmacion_flujo",
                "approved": approval_check
            }

    history_lines = []
    for msg in messages[-6:-1]:
        role_label = "Usuario" if isinstance(msg, HumanMessage) else "Asistente"
        history_lines.append(f"{role_label}: {str(msg.content)[:300]}")
    history_block = "\n".join(history_lines) if history_lines else "Sin historial previo."
    skill_block = skill_context[:3000] if skill_context else "No especificado."

    prompt_clasificacion = [
        {
            "role": "user",
            "content": (
                f"Contexto de SKILL / Capacidades del Agente:\n{skill_block}\n\n"
                f"Historial reciente:\n{history_block}\n\n"
                f"Rol del usuario autenticado: {user_rol}\n"
                f"Mensaje actual a clasificar: {last_text}"
            ),
        }
    ]

    nodo_destino = None
    try:
        raw_res = await LLMService.chat_completion(
            messages=prompt_clasificacion,
            system_prompt=INTENT_CLASSIFICATION_PROMPT,
            json_mode=True
        )
        parsed = json.loads(raw_res)
        intent = parsed.get("intent", "consulta_estado")
        nodo_llm = parsed.get("nodo_destino")
        if nodo_llm in ("prepare_action", "tool_call", "rag_search", "derive_response", "generate_response"):
            nodo_destino = nodo_llm
        entidades = _normalizar_rol_entidad(last_text, parsed.get("entidades", {}))
    except Exception as e:
        logger.warning(f"Error clasificando con LLM (fallo de proveedor/JSON), usando fallback de emergencia: {e}")
        t = last_text.lower()
        if any(w in t for w in ["formulario", "google form", "forms", "encuesta", "cuestionario"]):
            intent, nodo_destino = "formulario_capacitacion", "prepare_action"
        elif any(w in t for w in ["calendario", "recordatorio", "calendar", "agendar", "agenda", "evento", "meet"]):
            intent, nodo_destino = "agendar_calendario", "prepare_action"
        elif any(w in t for w in ["correo", "enviar", "masiv", "inscribe", "matricular"]):
            intent, nodo_destino = "accion_masiva", "prepare_action"
        elif any(w in t for w in ["usuarios", "quiénes", "quienes", "nuevos", "lista", "personal", "agrupado"]):
            intent, nodo_destino = "consulta_usuarios", "tool_call"
        elif any(w in t for w in ["brecha", "gap", "skill", "competencia"]):
            intent, nodo_destino = "analisis_brechas", "rag_search"
        elif any(w in t for w in ["mapa de calor", "heatmap", "sensibilizaci", "calor", "riesgo de pii", "riesgos pii"]):
            intent, nodo_destino = "mapa_calor_riesgos", "rag_search"
        elif any(w in t for w in ["radar", "cobertura", "estamento"]):
            intent, nodo_destino = "radar_cobertura", "rag_search"
        elif any(w in t for w in ["iso", "ley", "29733", "27701", "a.3.17", "norma", "articulo"]):
            intent, nodo_destino = "consulta_normativa", "rag_search"
        elif any(w in t for w in ["inscrib", "firmar", "certificado"]):
            intent, nodo_destino = "accion_individual", "prepare_action"
        elif any(w in t for w in ["comedor", "partido", "matricula carrera", "nota", "clima"]):
            intent, nodo_destino = "fuera_de_alcance", "derive_response"
        else:
            intent, nodo_destino = "consulta_estado", "tool_call"
        entidades = {}

    # Sólo adjuntar contexto de eje Heatmap si corresponde a campaña preventiva o consulta heatmap
    campana_hm = _detectar_campana_heatmap(last_text)
    if campana_hm and intent == "accion_masiva":
        entidades["tipo_accion"] = "correo"
        entidades["heatmap_eje_id"] = campana_hm[0]

    logger.info(f"[LLM Router] intent={intent} | nodo={nodo_destino} | entidades={entidades}")

    return {
        "intent": intent,
        "nodo_destino": nodo_destino,
        "tool_args": entidades
    }

# 3. Nodo: rag_search
async def node_rag_search(state: PIMSState) -> Dict[str, Any]:
    """
    Consulta las colecciones ChromaDB (normas_iso y politicas_negocio).
    """
    last_msg = state["messages"][-1].content
    iso_docs = buscar_normativa_iso(last_msg, n_results=3)
    pol_docs = buscar_politica_negocio(last_msg, n_results=2)
    
    context_snippets = []
    for d in iso_docs:
        context_snippets.append(f"[Normativa ISO / Ley 29733 - {d.get('fuente')}] {d.get('texto')}")
    for d in pol_docs:
        context_snippets.append(f"[Política UNSA - {d.get('fuente')}] {d.get('texto')}")

    return {"rag_context": context_snippets}

# 4. Nodo: tool_call
async def node_tool_call(state: PIMSState) -> Dict[str, Any]:
    """
    Ejecuta herramientas de lectura o no críticas vía MCP Client.
    Utiliza las entidades semánticas extraídas por el LLM.
    """
    intent = state.get("intent")
    user_id = state.get("user_id")
    user_rol = state.get("user_rol", "docente")
    user_facultad = state.get("user_facultad")
    entidades = state.get("tool_args") or {}
    last_text = state["messages"][-1].content.lower()

    if intent == "analisis_comparativo":
        sede_norm = _normalizar_sede(entidades.get("sede"), last_text)
        m_yr = re.search(r"\b(2024|2025|2026)\b", last_text)
        anio_q = int(m_yr.group(1)) if m_yr and not any(w in last_text for w in ("2024-2026", "evoluci", "compar", "entre ")) else None
        res = await MCPClient.call_tool("consultar_comparativa_pims", {
            "anio": anio_q,
            "sede": sede_norm,
            "dimension": "comparativa_unificada",
        })
        return {"tool_name": "consultar_comparativa_pims", "tool_result": res}

    if intent == "consulta_estado":
        target_uid = user_id
        if user_rol in ("admin", "jefe", "auditor"):
            with get_db_connection() as conn:
                matched_u, _ = _resolver_usuarios_especificos(
                    state["messages"][-1].content, entidades, user_rol, user_facultad, user_id, conn
                )
            if len(matched_u) == 1:
                target_uid = matched_u[0]["id"]
            elif len(matched_u) > 1:
                perfiles = []
                for mu in matched_u[:5]:
                    perfiles.append(await MCPClient.call_tool("consultar_estado_formacion", {"user_id": mu["id"]}))
                return {"tool_name": "consultar_estado_formacion", "tool_result": {"status": "success", "perfiles": perfiles}}

        res = await MCPClient.call_tool("consultar_estado_formacion", {"user_id": target_uid})
        return {"tool_name": "consultar_estado_formacion", "tool_result": res}

    elif intent == "consulta_usuarios":
        with get_db_connection() as conn:
            matched_u, _ = _resolver_usuarios_especificos(
                state["messages"][-1].content, entidades, user_rol, user_facultad, user_id, conn
            )
        if matched_u and not any(w in last_text for w in ("todos", "lista", "agrup", "facultad", "nuevos", "ingresantes")):
            if len(matched_u) == 1:
                res = await MCPClient.call_tool("consultar_estado_formacion", {"user_id": matched_u[0]["id"]})
                return {"tool_name": "consultar_estado_formacion", "tool_result": res}
            return {
                "tool_name": "listar_usuarios",
                "tool_result": {
                    "status": "success",
                    "total": len(matched_u),
                    "usuarios": matched_u,
                    "agrupado_por_facultad": _agrupar_usuarios(matched_u),
                },
            }

        filtros = {}
        if entidades.get("antiguedad_dias"):
            filtros["antiguedad_dias"] = int(entidades["antiguedad_dias"])
        elif "nuevo" in last_text or "reciente" in last_text or "ingresante" in last_text:
            filtros["antiguedad_dias"] = 30

        if entidades.get("rol"):
            filtros["rol"] = entidades["rol"]
        elif "docente" in last_text or "profe" in last_text:
            filtros["rol"] = "docente"
        elif "administrativo" in last_text:
            filtros["rol"] = "administrativo"

        fac_norm = _normalizar_facultad(entidades.get("facultad"), last_text)
        if fac_norm:
            filtros["facultad"] = fac_norm

        res = await MCPClient.call_tool("listar_usuarios", {
            "filtros": filtros,
            "solicitante_rol": user_rol,
            "solicitante_facultad": user_facultad,
            "solicitante_id": user_id
        })
        res["agrupado_por_facultad"] = _agrupar_usuarios(res.get("usuarios", []))
        return {"tool_name": "listar_usuarios", "tool_result": res}

    return {"tool_result": None}

# 5. Nodo: prepare_action
async def node_prepare_action(state: PIMSState) -> Dict[str, Any]:
    """
    Prepara el borrador de una acción de escritura (ej. correo o inscripción)
    extrayendo semánticamente destinatarios y redactando dinámicamente el mensaje.
    """
    last_text = state["messages"][-1].content
    user_id = state.get("user_id")
    user_rol = state.get("user_rol", "admin")
    user_facultad = state.get("user_facultad")
    conversacion_id = state.get("conversacion_id") or "conv_current"
    entidades = state.get("tool_args") or {}
    intent = state.get("intent")

    if intent == "asignar_cursos_faltantes":
        from brechas import REQUISITOS_ROL_ISO
        with get_db_connection() as conn:
            matched_u, _ = _resolver_usuarios_especificos(
                last_text, entidades, user_rol, user_facultad, user_id, conn
            )
            if not matched_u:
                return {"pending_action": None, "requires_approval": False}
            u_one = matched_u[0]
            reqs = REQUISITOS_ROL_ISO.get(u_one["rol"], {}).get("cursos_obligatorios", [])
            ex_rows = conn.execute(
                "SELECT formacion_id FROM formacion_usuario WHERE user_id = ? AND periodo_anio = ?",
                (u_one["id"], DEFAULT_PERIODO_ANIO),
            ).fetchall()
            ex_ids = {r["formacion_id"] for r in ex_rows}
        faltantes = [c["id"] for c in reqs if c["id"] not in ex_ids]
        if not faltantes:
            faltantes = [c["id"] for c in reqs[:1]] or ["f001"]
        faltantes_txt = ", ".join(
            f"{c['titulo']} ({c['id']})" for c in reqs if c["id"] in faltantes
        ) or ", ".join(faltantes)
        payload = {
            "user_id": u_one["id"],
            "cursos_faltantes": faltantes,
            "preview": {
                "destinatarios": [f"{u_one['nombre']} ({u_one['email']} · {u_one.get('sede', 'Sede Central')} · {u_one.get('modalidad_contrato', u_one['rol'])})"],
                "total": 1,
                "curso": faltantes_txt,
                "accion": "Asignar en BD PIMS + Matricular en LMS Moodle + Notificar por correo",
            },
        }
        accion_rec = registrar_accion_pendiente(conversacion_id, "asignar_cursos_faltantes", payload)
        return {"pending_action": accion_rec, "requires_approval": True}

    if intent == "nivelacion_estamento":
        from brechas import REQUISITOS_ROL_ISO
        from question_bank import generar_preguntas_nivelacion, obtener_preguntas_para_formulario

        est_norm = entidades.get("rol")
        t_low_niv = last_text.lower()
        if not est_norm:
            if "docent" in t_low_niv or "docencia" in t_low_niv or "profe" in t_low_niv:
                est_norm = "docente"
            elif "administrativ" in t_low_niv or "ventanilla" in t_low_niv:
                est_norm = "administrativo"
            elif "jef" in t_low_niv or "direcci" in t_low_niv:
                est_norm = "jefe"
            elif "auditor" in t_low_niv or "control" in t_low_niv:
                est_norm = "auditor"
            elif re.search(r"\bti\b|gobierno|\badmin", t_low_niv):
                est_norm = "admin"
            else:
                est_norm = "docente"

        reqs_est = REQUISITOS_ROL_ISO.get(est_norm, REQUISITOS_ROL_ISO["docente"])
        cursos_est = reqs_est["cursos_obligatorios"]
        cursos_ids_est = [c["id"] for c in cursos_est]

        with get_db_connection() as conn:
            u_est = conn.execute(
                f"""
                SELECT id, nombre, email, rol, facultad,
                       COALESCE(sede, 'Sede Central') AS sede,
                       COALESCE(modalidad_contrato, rol) AS modalidad_contrato
                FROM {fuente('usuarios')} WHERE activo = 1 AND rol = ? ORDER BY {_prioridad_real_sql()}, id
                """,
                (est_norm,),
            ).fetchall()
            asig_est = conn.execute(
                f"SELECT user_id, formacion_id, estado FROM {fuente('formacion_usuario')} WHERE periodo_anio = ?",
                (DEFAULT_PERIODO_ANIO,),
            ).fetchall()
            low_resps = conn.execute(
                f"""
                SELECT rf.user_id, rf.puntaje_obtenido, rf.respuestas_json
                FROM {fuente('respuestas_formulario')} rf
                JOIN {fuente('usuarios')} u ON rf.user_id = u.id
                WHERE u.rol = ? AND rf.periodo_anio = ? AND COALESCE(rf.fase_evaluacion, 'post') != 'pre' AND rf.aprobado = 0
                """,
                (est_norm, DEFAULT_PERIODO_ANIO),
            ).fetchall()

        asig_map = {(a["user_id"], a["formacion_id"]): a["estado"] for a in asig_est}
        low_ids = {r["user_id"] for r in low_resps}
        fallos_agg = []
        for lr in low_resps:
            try:
                fallos_agg.extend(json.loads(lr["respuestas_json"] or "[]"))
            except Exception:
                pass

        matriculas = []
        objetivo_ids = []
        nombres_prev = []
        for u in u_est:
            if user_rol == "jefe" and user_facultad and u["facultad"] != user_facultad:
                continue
            falt_u = [cid for cid in cursos_ids_est if (u["id"], cid) not in asig_map]
            tiene_brecha = any(asig_map.get((u["id"], cid)) in ("vencido", "pendiente", "en_curso") for cid in cursos_ids_est)
            en_baja_calif = u["id"] in low_ids
            if falt_u:
                matriculas.append({"user_id": u["id"], "cursos": falt_u})
            if falt_u or tiene_brecha or en_baja_calif:
                objetivo_ids.append(u["id"])
                motivo_tag = "Sin asignar" if falt_u else ("Baja calif." if en_baja_calif else "Vencido/Pend.")
                nombres_prev.append(f"[{motivo_tag} · {u['sede']}] {u['nombre']} ({u['email']})")

        if fallos_agg:
            plan_q = generar_preguntas_nivelacion(
                fallos_agg, estamento=est_norm, curso_id=cursos_ids_est[0], seed_key=f"niv|{est_norm}|{last_text}"
            )
            preg_niv = plan_q["preguntas"]
            temas_info = ", ".join(plan_q["controles_reforzados"])
        else:
            preg_niv = obtener_preguntas_para_formulario(
                estamento=est_norm, curso_id=cursos_ids_est[0], seed_key=f"niv|{est_norm}|{last_text}"
            )
            temas_info = ", ".join({q.get("control_iso", "A.3.17") for q in preg_niv if q.get("control_iso")})

        titulo_niv = f"Evaluación de Nivelación: {reqs_est['nombre_rol']}"
        payload = {
            "estamento": est_norm,
            "matriculas": matriculas,
            "objetivo_ids": objetivo_ids,
            "curso_id": cursos_ids_est[0],
            "titulo": titulo_niv,
            "descripcion": f"Nivelación operativa: matrícula automática de sin asignar + refuerzo en {temas_info}.",
            "preguntas": preg_niv,
            "preview": {
                "destinatarios": nombres_prev or ["Sin usuarios con brecha en este estamento"],
                "total": len(objetivo_ids),
                "curso": f"Matrícula de {sum(len(m['cursos']) for m in matriculas)} curso(s) faltante(s) + Form ({temas_info})",
                "asunto": f"🎯 Nivelación Obligatoria PIMS: {titulo_niv}",
                "cuerpo": (
                    f"Se matriculará a {len(matriculas)} usuario(s) sin asignar, se creará la evaluación '{titulo_niv}' "
                    f"(controles: {temas_info}) y se enviará enlace nominal por correo a {len(objetivo_ids)} usuario(s) con brecha o baja calificación."
                ),
            },
        }
        accion_rec = registrar_accion_pendiente(conversacion_id, "nivelacion_estamento", payload)
        return {"pending_action": accion_rec, "requires_approval": True}

    # Caso Demo 2: Citación diferenciada por estatus (desaprobados/inasistentes, en progreso, al día)
    if intent == "citar_por_estatus":
        sede_citar = _normalizar_sede(entidades.get("sede"), last_text)
        seg_res = await MCPClient.call_tool("segmentar_responsables_estatus", {
            "anio": DEFAULT_PERIODO_ANIO,
            "sede": sede_citar,
        })
        grupos_raw = seg_res.get("grupos", {})
        t_low_c = last_text.lower()
        incluir_al_dia = any(w in t_low_c for w in ("al día", "al dia", "diferenciad", "todos"))

        grupos_envio = []
        todos_nombres_preview = []
        segmentos_resumen = []

        # Grupo 1: Desaprobados / Inasistentes / Vencidos
        g1 = grupos_raw.get("desaprobados_inasistentes", [])
        if g1:
            cuerpos_g1 = {}
            for u in g1:
                motivos = []
                if u["vencidos"]:
                    motivos.append(f"cursos vencidos ({', '.join(u['vencidos'])})")
                if u["reprobados"]:
                    motivos.append(f"evaluaciones desaprobadas ({', '.join(u['reprobados'])})")
                if u["ausencias"]:
                    motivos.append(f"inasistencia a taller ({', '.join(u['ausencias'])})")
                if u["sin_asignar"]:
                    motivos.append(f"módulos sin asignar ({', '.join(u['sin_asignar'])})")
                cuerpo_u = (
                    f"Estimado/a {u['nombre']} ({u['sede']} - {u['modalidad_contrato']}),\n\n"
                    f"CITACIÓN OBLIGATORIA DE RECUPERACIÓN (ISO/IEC 27701:2025 Cláusula 7.2 / Control A.3.17):\n"
                    f"El monitoreo de BD PIMS UNSA detectó observaciones pendientes en su legajo: {'; '.join(motivos)}.\n\n"
                    f"Acción requerida en 48 horas:\n"
                    f"1. Regularizar su evaluación nominal en el Portal PIMS UNSA (`/evaluaciones`).\n"
                    f"2. Confirmar asistencia a la sesión de recuperación programada.\n\n"
                    f"Atentamente,\nOficial de Protección de Datos (DPO) - PIMS UNSA"
                )
                cuerpos_g1[u["id"]] = cuerpo_u
                cuerpos_g1[u["email"]] = cuerpo_u

            grupos_envio.append({
                "segmento": "Desaprobados / Inasistentes / Vencidos",
                "codigo": "desaprobados_inasistentes",
                "user_ids": [u["id"] for u in g1],
                "asunto": "⚠️ Citación Obligatoria PIMS: Regularización de módulos vencidos/desaprobados",
                "cuerpo": "Estimado/a {nombre}, tiene módulos vencidos, desaprobados o inasistencias registradas en PIMS UNSA. Regularice su evaluación en 48 horas.",
                "cuerpos_personalizados": cuerpos_g1,
            })
            segmentos_resumen.append(f"Desaprobados/Inasistentes ({len(g1)})")
            g1_sorted = sorted(g1, key=lambda x: (0 if x["id"].startswith("usuario.") or "chura" in x["id"] else 1, x["nombre"]))
            todos_nombres_preview.extend(
                f"[CRÍTICO · {u['sede']} · {u['modalidad_contrato']}] {u['nombre']} ({u['email']})" for u in g1_sorted[:4]
            )

        # Grupo 2: En progreso / A medias
        g2 = grupos_raw.get("en_progreso", [])
        if g2:
            cuerpos_g2 = {}
            for u in g2:
                cuerpo_u = (
                    f"Estimado/a {u['nombre']} ({u['sede']} - {u['modalidad_contrato']}),\n\n"
                    f"RECORDATORIO PREVENTIVO DE AVANCE FORMATIVO (Ley N° 29733 Art. 38):\n"
                    f"Su capacitación registra cursos en progreso/pendientes ({', '.join(u['pendientes'])}).\n"
                    f"Complete sus módulos antes de la fecha límite en el LMS Moodle UNSA para evitar vencimientos.\n\n"
                    f"Atentamente,\nOficina PIMS - Privacidad y Formación UNSA"
                )
                cuerpos_g2[u["id"]] = cuerpo_u
                cuerpos_g2[u["email"]] = cuerpo_u

            grupos_envio.append({
                "segmento": "En Progreso / A Medias",
                "codigo": "en_progreso",
                "user_ids": [u["id"] for u in g2],
                "asunto": "📌 Recordatorio Preventivo PIMS: Complete sus cursos pendientes",
                "cuerpo": "Estimado/a {nombre}, su capacitación en privacidad está en progreso. Por favor complete los módulos pendientes antes del vencimiento.",
                "cuerpos_personalizados": cuerpos_g2,
            })
            segmentos_resumen.append(f"En progreso/A medias ({len(g2)})")
            g2_sorted = sorted(g2, key=lambda x: (0 if x["id"].startswith("usuario.") or "chura" in x["id"] else 1, x["nombre"]))
            todos_nombres_preview.extend(
                f"[EN PROGRESO · {u['sede']} · {u['modalidad_contrato']}] {u['nombre']} ({u['email']})" for u in g2_sorted[:3]
            )

        # Grupo 3: Al día (constancia diferenciada si aplica)
        g3 = grupos_raw.get("al_dia", [])
        if g3 and incluir_al_dia:
            cuerpos_g3 = {}
            for u in g3:
                cuerpo_u = (
                    f"Estimado/a {u['nombre']} ({u['sede']} - {u['modalidad_contrato']}),\n\n"
                    f"RECONOCIMIENTO DE CUMPLIMIENTO PIMS UNSA (Ciclo {DEFAULT_PERIODO_ANIO}):\n"
                    f"Confirmamos que usted se encuentra AL DÍA con todos sus módulos obligatorios y evaluaciones aprobadas "
                    f"bajo ISO/IEC 27701:2025 Control A.3.17.\n\n"
                    f"Atentamente,\nOficina PIMS - Privacidad y Formación UNSA"
                )
                cuerpos_g3[u["id"]] = cuerpo_u
                cuerpos_g3[u["email"]] = cuerpo_u

            grupos_envio.append({
                "segmento": "Al Día (Cumplimiento Conforme)",
                "codigo": "al_dia",
                "user_ids": [u["id"] for u in g3],
                "asunto": "✅ Constancia de Cumplimiento PIMS UNSA: Capacitación al día",
                "cuerpo": "Estimado/a {nombre}, confirmamos que completó satisfactoriamente sus capacitaciones obligatorias del PIMS UNSA.",
                "cuerpos_personalizados": cuerpos_g3,
            })
            segmentos_resumen.append(f"Al día ({len(g3)})")
            g3_sorted = sorted(g3, key=lambda x: (0 if x["id"].startswith("usuario.") or "chura" in x["id"] else 1, x["nombre"]))
            todos_nombres_preview.extend(
                f"[AL DÍA · {u['sede']} · {u['modalidad_contrato']}] {u['nombre']} ({u['email']})" for u in g3_sorted[:3]
            )

        total_citar = sum(len(g["user_ids"]) for g in grupos_envio)
        payload = {
            "grupos": grupos_envio,
            "sede": sede_citar or "Todas",
            "preview": {
                "destinatarios": todos_nombres_preview or ["Sin usuarios en los criterios"],
                "total": total_citar,
                "segmentos": [{"segmento": g["segmento"], "total": len(g["user_ids"]), "asunto": g["asunto"]} for g in grupos_envio],
                "asunto": f"Citación Diferenciada por Estatus ({' · '.join(segmentos_resumen)})",
                "cuerpo": "\n\n".join(f"• {g['segmento']} ({len(g['user_ids'])} pers.): {g['asunto']}" for g in grupos_envio),
            },
        }
        accion_rec = registrar_accion_pendiente(conversacion_id, "citar_por_estatus", payload)
        return {"pending_action": accion_rec, "requires_approval": True}

    # Caso Acción Individual (Certificado o Matrícula personal / usuario específico)
    if intent == "accion_individual":
        t_low = last_text.lower()
        m_curso = re.search(r"\bf00[1-5]\b", t_low)
        fid = entidades.get("formacion_id") or (m_curso.group(0) if m_curso else None)
        target_uid = user_id
        if user_rol in ("admin", "jefe"):
            with get_db_connection() as conn:
                matched_u, _ = _resolver_usuarios_especificos(last_text, entidades, user_rol, user_facultad, user_id, conn)
            if len(matched_u) == 1:
                target_uid = matched_u[0]["id"]

        if any(w in t_low for w in ["certificado", "constancia", "diploma", "descargar"]):
            with get_db_connection() as conn:
                if fid:
                    row = conn.execute(
                        """
                        SELECT fu.formacion_id, fu.estado, f.titulo
                        FROM formacion_usuario fu
                        JOIN formaciones f ON fu.formacion_id = f.id
                        WHERE fu.user_id = ? AND fu.formacion_id = ? AND fu.estado = 'completado'
                        ORDER BY fu.periodo_anio DESC LIMIT 1
                        """,
                        (target_uid, fid),
                    ).fetchone()
                else:
                    row = conn.execute(
                        """
                        SELECT fu.formacion_id, fu.estado, f.titulo
                        FROM formacion_usuario fu
                        JOIN formaciones f ON fu.formacion_id = f.id
                        WHERE fu.user_id = ? AND fu.estado = 'completado'
                        ORDER BY fu.periodo_anio DESC, fu.fecha_completado DESC LIMIT 1
                        """,
                        (target_uid,),
                    ).fetchone()

            if not row:
                return {
                    "pending_action": None,
                    "requires_approval": False,
                    "tool_result": {
                        "status": "info",
                        "message": f"El usuario '{target_uid}' aún no registra ese curso como completado para emitir certificado.",
                    },
                }

            payload = {
                "user_id": target_uid,
                "formacion_id": row["formacion_id"],
                "preview": {
                    "destinatarios": [target_uid],
                    "total": 1,
                    "curso": f"{row['titulo']} ({row['formacion_id']})",
                    "accion": "Generar Certificado PDF oficial con hash SHA-256",
                },
            }
            accion_rec = registrar_accion_pendiente(conversacion_id, "generar_certificado", payload)
            return {"pending_action": accion_rec, "requires_approval": True}

        fid = fid or "f001"
        with get_db_connection() as conn:
            curso = conn.execute("SELECT id, titulo FROM formaciones WHERE id = ?", (fid,)).fetchone()
        curso_nombre = f"{curso['titulo']} ({fid})" if curso else fid
        payload = {
            "user_id": target_uid,
            "formacion_id": fid,
            "preview": {
                "destinatarios": [target_uid],
                "total": 1,
                "curso": curso_nombre,
                "accion": "Matrícula individual en LMS Moodle UNSA",
            },
        }
        accion_rec = registrar_accion_pendiente(conversacion_id, "inscribir_individual", payload)
        return {"pending_action": accion_rec, "requires_approval": True}

    # Caso Formulario Google Forms
    if intent == "formulario_capacitacion" or any(w in last_text.lower() for w in ["formulario", "google form", "forms", "encuesta", "cuestionario"]):
        titulo = entidades.get("titulo_evento_o_form") or "Diagnóstico y Evaluación Formativa de Conciencia en Privacidad"
        descripcion = "Formulario interactivo con enlaces nominales para evaluar competencias en la Ley 29733 e ISO/IEC 27701 (Control A.3.17)."
        m_curso = re.search(r"\bf00[1-5]\b", last_text.lower())
        curso_id = entidades.get("formacion_id") or (m_curso.group(0) if m_curso else "f003")

        destinatarios = []
        nombres = []
        t_low_form = last_text.lower()
        fac_form = _normalizar_facultad(entidades.get("facultad"), t_low_form)
        with get_db_connection() as conn:
            matched_u, ext_emails = _resolver_usuarios_especificos(
                last_text, entidades, user_rol, user_facultad, user_id, conn
            )
            if matched_u or ext_emails:
                destinatarios = [u["id"] for u in matched_u] + ext_emails
                nombres = [f"{u['nombre']} ({u['email']})" for u in matched_u] + ext_emails
            else:
                rol_form = entidades.get("rol")
                if not rol_form:
                    if "docente" in t_low_form or "profe" in t_low_form:
                        rol_form = "docente"
                    elif "administrativo" in t_low_form:
                        rol_form = "administrativo"
                    elif any(w in t_low_form for w in ["jefe", "jefatura", "direcci"]):
                        rol_form = "jefe"
                    elif "auditor" in t_low_form:
                        rol_form = "auditor"

                if rol_form or fac_form:
                    q_f = "SELECT id, email, nombre FROM usuarios WHERE activo = 1"
                    p_f = []
                    if rol_form:
                        q_f += " AND rol = ?"
                        p_f.append(rol_form)
                    if fac_form:
                        q_f += " AND facultad LIKE ?"
                        p_f.append(f"%{fac_form}%")
                    q_f += f" ORDER BY {_prioridad_real_sql()}, id"
                    u_rows = conn.execute(q_f, p_f).fetchall()
                else:
                    u_rows = conn.execute(
                        f"SELECT id, email, nombre FROM usuarios WHERE activo = 1 ORDER BY {_prioridad_real_sql()}, id LIMIT 8"
                    ).fetchall()

                destinatarios = [u["id"] for u in u_rows]
                nombres = [f"{u['nombre']} ({u['email']})" for u in u_rows]

        from question_bank import mezclar_opciones_preguntas, obtener_preguntas_para_formulario
        rol_eval = entidades.get("rol")
        preguntas = obtener_preguntas_para_formulario(
            estamento=rol_eval,
            curso_id=curso_id,
            seed_key=f"{titulo}|{last_text}",
            total_gradables=4,
            incluir_escala=True,
        )
        try:
            raw_q = await LLMService.chat_completion(
                messages=[{
                    "role": "user",
                    "content": (
                        f"Genera exactamente 3 preguntas de evaluación en español para el formulario '{titulo}' "
                        f"(curso {curso_id}, ISO 27701 A.3.17 / A.3.11 / Ley 29733). "
                        'Devuelve JSON {"preguntas": [{"id":"p1","tipo":"opcion_multiple","pregunta":"...","opciones":["...","...","...","..."],"respuesta_correcta":"...","control_iso":"A.3.17"}, ... , {"id":"p3","tipo":"escala","pregunta":"...","escala_min":1,"escala_max":5,"etiqueta_min":"Muy vulnerable","etiqueta_max":"Totalmente preparado","control_iso":"A.3.17"}]}.'
                    ),
                }],
                json_mode=True,
                temperature=0.2,
            )
            parsed_q = json.loads(raw_q)
            gen_list = parsed_q.get("preguntas") if isinstance(parsed_q, dict) else None
            if (
                isinstance(gen_list, list)
                and len(gen_list) >= 3
                and all(
                    q.get("tipo") != "opcion_multiple"
                    or (isinstance(q.get("opciones"), list) and len(q["opciones"]) >= 3 and q.get("respuesta_correcta") in q["opciones"])
                    for q in gen_list
                )
            ):
                preguntas = mezclar_opciones_preguntas(gen_list, seed_key=f"{titulo}|{last_text}")
        except Exception:
            pass

        payload = {
            "titulo": titulo,
            "descripcion": descripcion,
            "curso_id": curso_id,
            "preguntas": preguntas,
            "destinatarios": destinatarios,
            "preview": {
                "tipo": "formulario_google_forms",
                "titulo": titulo,
                "descripcion": descripcion,
                "preguntas_count": len(preguntas),
                "preguntas": preguntas,
                "destinatarios": nombres,
                "total": len(nombres),
                "modal_google_form": True
            }
        }
        accion_rec = registrar_accion_pendiente(conversacion_id, "formulario_capacitacion", payload)
        return {
            "pending_action": accion_rec,
            "requires_approval": True
        }

    # Caso Calendario / Recordatorio
    elif intent == "agendar_calendario" or any(w in last_text.lower() for w in ["calendario", "recordatorio", "calendar", "agendar", "agenda", "evento"]):
        m_asunto = re.search(r"(?:asunto(?:\s+de)?|motivo(?:\s+de)?|sobre)\s+([^\.\n\?]{5,120})", last_text, re.IGNORECASE)
        titulo_extraido = entidades.get("titulo_evento_o_form") or entidades.get("asunto_sugerido")
        if not titulo_extraido and m_asunto:
            titulo_extraido = m_asunto.group(1).strip().capitalize()
        titulo = titulo_extraido or "Taller Obligatorio: Privacidad de Datos y Control A.3.17"
        fecha_inicio = entidades.get("fecha_evento") or (datetime.now() + timedelta(days=2)).strftime("%Y-%m-%dT10:00:00")
        duracion = 60

        fac_cal = _normalizar_facultad(entidades.get("facultad"), last_text)
        rol_cal = entidades.get("rol")
        with get_db_connection() as conn:
            matched_u, ext_emails = _resolver_usuarios_especificos(
                last_text, entidades, user_rol, user_facultad, user_id, conn
            )
            if matched_u or ext_emails:
                asistentes = [f"{u['nombre']} ({u['email']})" for u in matched_u] + ext_emails
                asistentes_emails = [u["email"] for u in matched_u] + ext_emails
                descripcion_cal = (
                    entidades.get("detalles_mensaje")
                    or f"Reunión individual PIMS UNSA sobre seguimiento formativo: {titulo}."
                )
            elif rol_cal or fac_cal:
                q_c = "SELECT id, email, nombre FROM usuarios WHERE activo = 1"
                p_c = []
                if rol_cal:
                    q_c += " AND rol = ?"
                    p_c.append(rol_cal)
                if fac_cal:
                    q_c += " AND facultad LIKE ?"
                    p_c.append(f"%{fac_cal}%")
                q_c += f" ORDER BY {_prioridad_real_sql()}, id LIMIT 25"
                u_sample = conn.execute(q_c, p_c).fetchall()
                asistentes = [f"{u['nombre']} ({u['email']})" for u in u_sample]
                asistentes_emails = [u["email"] for u in u_sample]
                descripcion_cal = f"Sesión formativa focalizada ({fac_cal or rol_cal}) sobre ISO/IEC 27701 y Ley N° 29733."
            else:
                u_sample = conn.execute(
                    f"SELECT id, email, nombre FROM usuarios WHERE activo = 1 ORDER BY {_prioridad_real_sql()}, id LIMIT 6"
                ).fetchall()
                asistentes = [f"{u['nombre']} ({u['email']})" for u in u_sample]
                asistentes_emails = [u["email"] for u in u_sample]
                descripcion_cal = "Sesión práctica sobre gestión de incidentes y principio de seguridad de la Ley 29733."

        meet_link = f"https://meet.jit.si/UNSA-PIMS-{uuid.uuid4().hex[:8]}"
        payload = {
            "titulo": titulo,
            "fecha_inicio": fecha_inicio,
            "duracion_minutos": duracion,
            "descripcion": descripcion_cal,
            "asistentes": asistentes_emails,
            "ubicacion": "Sala Virtual PIMS UNSA (Jitsi Meet)",
            "enlace_reunion": meet_link,
            "preview": {
                "tipo": "evento_calendario",
                "titulo": titulo,
                "fecha_inicio": fecha_inicio,
                "duracion": f"{duracion} minutos",
                "asistentes": asistentes,
                "total": len(asistentes),
                "ubicacion": "Sala Virtual PIMS UNSA (Jitsi Meet)",
                "enlace_reunion": meet_link,
                "recordatorio": "15 minutos antes por notificación y calendario"
            }
        }
        accion_rec = registrar_accion_pendiente(conversacion_id, "agendar_calendario", payload)
        return {
            "pending_action": accion_rec,
            "requires_approval": True
        }

    tipo_accion = entidades.get("tipo_accion")
    es_correo = (tipo_accion == "correo") or any(w in last_text.lower() for w in ["correo", "mail", "envi", "notifica", "avisa", "escribe", "convocatoria", "campañ", "campan"])

    # Caso 1: Envío de correo (individual, focalizado por eje Heatmap, o masivo por facultad/rol)
    if es_correo:
        user_ids = []
        nombres = []
        campana_hm = _detectar_campana_heatmap(last_text)
        fac_norm = _normalizar_facultad(entidades.get("facultad"), last_text)
        asunto_custom = None
        cuerpo_custom = None

        if campana_hm or entidades.get("heatmap_eje_id"):
            from heatmap import EJES_RIESGO_PII, ROLE_COURSES
            eje_id = entidades.get("heatmap_eje_id") or campana_hm[0]
            eje_meta = EJES_RIESGO_PII.get(eje_id)
            if eje_meta:
                cursos_eje = set(eje_meta["cursos_asociados"])
                with get_db_connection() as conn:
                    u_q = f"SELECT id, nombre, email, rol, facultad FROM {fuente('usuarios')} WHERE activo = 1 ORDER BY {_prioridad_real_sql()}, id"
                    activos = conn.execute(u_q).fetchall()
                    asig_rows = conn.execute(
                        f"SELECT user_id, formacion_id, estado FROM {fuente('formacion_usuario')} WHERE periodo_anio = ?",
                        (DEFAULT_PERIODO_ANIO,),
                    ).fetchall()
                estado_map = {(a["user_id"], a["formacion_id"]): a["estado"] for a in asig_rows}
                for u in activos:
                    if user_rol == "jefe" and user_facultad and u["facultad"] != user_facultad:
                        continue
                    req_eje = cursos_eje & ROLE_COURSES.get(u["rol"], set())
                    if not req_eje:
                        continue
                    pend_o_venc = [
                        cid for cid in sorted(req_eje)
                        if estado_map.get((u["id"], cid)) != "completado"
                    ]
                    if pend_o_venc:
                        user_ids.append(u["id"])
                        nombres.append(f"{u['nombre']} ({u['email']} · {','.join(pend_o_venc)})")

                cursos_str = ", ".join(eje_meta["cursos_asociados"])
                asunto_custom = f"🚨 Campaña Preventiva PIMS: {eje_meta['nombre']} ({eje_meta['control_iso']})"
                cuerpo_custom = (
                    f"Estimado/a miembro de la comunidad UNSA,\n\n"
                    f"El Mapa de Calor de Riesgos PII ha priorizado una campaña focalizada en el eje:\n"
                    f"• Eje de Riesgo: {eje_meta['nombre']} ({eje_meta['control_iso']} - {eje_meta['norma_ref']})\n"
                    f"• Riesgo detectado: {eje_meta['descripcion']}\n"
                    f"• Cursos asociados con brecha o vencimiento en su rol: {cursos_str}\n\n"
                    f"Por favor regularice a la brevedad sus módulos pendientes en el LMS Moodle UNSA o responda la evaluación asignada.\n\n"
                    f"Atentamente,\nOficina PIMS - Privacidad y Formación UNSA"
                )

        if not user_ids and not (campana_hm or entidades.get("heatmap_eje_id")):
            with get_db_connection() as conn:
                matched_u, ext_emails = _resolver_usuarios_especificos(
                    last_text, entidades, user_rol, user_facultad, user_id, conn
                )
            if matched_u or ext_emails:
                user_ids = [u["id"] for u in matched_u] + ext_emails
                nombres = [f"{u['nombre']} ({u['email']} · {u.get('sede', 'Sede Central')} · {u.get('modalidad_contrato', u.get('rol', ''))})" for u in matched_u] + ext_emails

        # Solo si no fue campaña heatmap ni usuario individual, buscar grupos por filtros
        if not user_ids and not (campana_hm or entidades.get("heatmap_eje_id")):
            filtros = {}
            if entidades.get("antiguedad_dias"):
                filtros["antiguedad_dias"] = int(entidades["antiguedad_dias"])
            elif any(w in last_text.lower() for w in ["nuevos", "ingresantes", "recientes"]):
                filtros["antiguedad_dias"] = 30

            if entidades.get("rol"):
                filtros["rol"] = entidades["rol"]
            elif "docente" in last_text.lower() or "profe" in last_text.lower():
                filtros["rol"] = "docente"
            elif "administrativo" in last_text.lower():
                filtros["rol"] = "administrativo"
            elif any(w in last_text.lower() for w in ["jefe", "jefatura", "direcci"]):
                filtros["rol"] = "jefe"

            if fac_norm:
                filtros["facultad"] = fac_norm

            lista_users = await MCPClient.call_tool("listar_usuarios", {
                "filtros": filtros,
                "solicitante_rol": user_rol,
                "solicitante_id": user_id
            })
            destinatarios = lista_users.get("usuarios", [])
            user_ids = [u["id"] for u in destinatarios]
            nombres = [f"{u['nombre']} ({u['email']})" for u in destinatarios]

        # Extraer detalles específicos del mensaje (fechas, horas, instrucciones)
        detalles = entidades.get("detalles_mensaje")
        if not detalles:
            m = re.search(r'(?:el\s+)?(?:lunes|martes|miércoles|miercoles|jueves|viernes|sábado|sabado|domingo|mañana|hoy)[^\.\n]*', last_text, re.IGNORECASE)
            if m:
                detalles = m.group(0).strip()
            elif " que " in last_text.lower():
                partes = last_text.split(" que ", 1)
                if len(partes) > 1 and len(partes[1].strip()) > 5:
                    detalles = partes[1].strip()

        asunto = asunto_custom or entidades.get("asunto_sugerido")
        if not asunto:
            if fac_norm:
                asunto = f"Convocatoria Formativa Urgente PIMS - {fac_norm} (ISO 27701 A.3.17)"
            elif entidades.get("rol"):
                asunto = f"Nivelación de Competencias PIMS - Estamento {entidades['rol']} (Ley 29733)"
            else:
                asunto = "Convocatoria: Capacitación en Privacidad de Datos UNSA (Ley 29733 / ISO 27701)"

        if cuerpo_custom:
            cuerpo = cuerpo_custom
        elif len(user_ids) == 1 and nombres:
            dest_label = nombres[0].split(" (")[0]
            cuerpo = (
                f"Estimado/a {dest_label},\n\n"
                f"La Oficina de Protección de Datos Personales (PIMS UNSA) se comunica directamente con usted "
                f"respecto a su estado formativo en Protección de Datos Personales (Ley N° 29733 e ISO/IEC 27701:2025 A.3.17).\n\n"
                + (f"Detalle: {detalles}\n\n" if detalles else "Por favor revise sus cursos obligatorios pendientes o vencidos en el portal PIMS UNSA.\n\n")
                + "Atentamente,\nOficina PIMS - Privacidad y Formación UNSA"
            )
        elif fac_norm:
            cuerpo = (
                f"Estimado(a) integrante de {fac_norm},\n\n"
                f"En seguimiento al Radar de Cobertura y la Matriz de Brechas del ciclo {DEFAULT_PERIODO_ANIO}, "
                f"se convoca con carácter prioritario al personal de **{fac_norm}** a regularizar sus módulos de "
                f"Protección de Datos Personales (Ley N° 29733 Art. 38 y Control ISO/IEC 27701:2025 A.3.17).\n\n"
                + (f"Indicaciones específicas: {detalles}\n\n" if detalles else "Plataforma disponible: Portal PIMS UNSA y LMS Moodle institucional.\n\n")
                + "Atentamente,\nOficial de Protección de Datos (DPO) - PIMS UNSA"
            )
        elif detalles:
            cuerpo = (
                f"Estimado(a) miembro de la comunidad UNSA,\n\n"
                f"Por medio del presente recordatorio institucional, se le convoca a la actividad formativa "
                f"en Protección de Datos Personales (Ley N° 29733 y control ISO/IEC 27701:2025 A.3.17).\n\n"
                f"Indicaciones: {detalles}\n\n"
                f"Plataforma: Moodle / Teams UNSA.\n\n"
                f"Atentamente,\nOficina PIMS - Privacidad y Formación UNSA"
            )
        else:
            cuerpo = (
                "Estimado(a) miembro de la comunidad UNSA,\n\n"
                "Por medio del presente recordatorio institucional, se le convoca a participar en la sesión "
                "obligatoria de capacitación en Protección de Datos Personales bajo el marco de la Ley N° 29733 "
                "y el control A.3.17 de la norma ISO/IEC 27701:2025.\n\n"
                "Atentamente,\nOficina PIMS - Privacidad y Formación UNSA"
            )

        payload = {
            "user_ids": user_ids,
            "asunto": asunto,
            "cuerpo": cuerpo,
            "campana_heatmap": (
                {
                    "eje_id": entidades.get("heatmap_eje_id") or (campana_hm[0] if campana_hm else "phishing_social"),
                    "nombre": campana_hm[1]["nombre"] if campana_hm else "Sensibilización PII",
                    "control_iso": campana_hm[1]["control_iso"] if campana_hm else "A.3.17",
                    "cursos_eje": campana_hm[1]["cursos_asociados"] if campana_hm else ["f003"],
                    "curso_id": campana_hm[1]["cursos_asociados"][0] if campana_hm else "f003",
                }
                if (campana_hm or entidades.get("heatmap_eje_id"))
                else None
            ),
            "preview": {
                "destinatarios": nombres,
                "total": len(nombres),
                "asunto": asunto,
                "cuerpo": cuerpo
            }
        }
        accion_rec = registrar_accion_pendiente(conversacion_id, "correo_masivo", payload)
        return {
            "pending_action": accion_rec,
            "requires_approval": True
        }

    # Caso 2: Inscripción individual (si menciona usuario concreto) o masiva/grupal a cursos
    else:
        m_curso_ins = re.search(r"\bf00[1-5]\b", last_text.lower())
        formacion_id = entidades.get("formacion_id") or (m_curso_ins.group(0) if m_curso_ins else "f001")
        with get_db_connection() as conn:
            matched_u, _ = _resolver_usuarios_especificos(
                last_text, entidades, user_rol, user_facultad, user_id, conn
            )
            curso_row = conn.execute("SELECT titulo FROM formaciones WHERE id = ?", (formacion_id,)).fetchone()
        curso_desc = f"{curso_row['titulo']} ({formacion_id})" if curso_row else formacion_id

        if len(matched_u) == 1:
            u_one = matched_u[0]
            payload = {
                "user_id": u_one["id"],
                "formacion_id": formacion_id,
                "preview": {
                    "destinatarios": [f"{u_one['nombre']} ({u_one['email']})"],
                    "total": 1,
                    "curso": curso_desc,
                    "accion": "Matrícula individual en LMS Moodle UNSA"
                }
            }
            accion_rec = registrar_accion_pendiente(conversacion_id, "inscripcion_individual", payload)
            return {
                "pending_action": accion_rec,
                "requires_approval": True
            }

        filtros = {}
        if entidades.get("rol"):
            filtros["rol"] = entidades["rol"]
        elif "docente" in last_text.lower():
            filtros["rol"] = "docente"
        elif "administrativo" in last_text.lower():
            filtros["rol"] = "administrativo"
        fac_ins = _normalizar_facultad(entidades.get("facultad"), last_text)
        if fac_ins:
            filtros["facultad"] = fac_ins

        lista_users = await MCPClient.call_tool("listar_usuarios", {
            "filtros": filtros,
            "solicitante_rol": user_rol,
            "solicitante_id": user_id
        })
        destinatarios_raw = lista_users.get("usuarios", [])
        with get_db_connection() as conn:
            completados_rows = conn.execute(
                "SELECT user_id FROM formacion_usuario WHERE formacion_id = ? AND periodo_anio = ? AND estado = 'completado'",
                (formacion_id, DEFAULT_PERIODO_ANIO),
            ).fetchall()
        completados_ids = {r["user_id"] for r in completados_rows}
        destinatarios = [u for u in destinatarios_raw if u["id"] not in completados_ids]
        user_ids = [u["id"] for u in destinatarios]
        nombres = [f"{u['nombre']} ({u['email']} · {u.get('sede', 'Sede Central')})" for u in destinatarios]

        payload = {
            "user_ids": user_ids,
            "formacion_id": formacion_id,
            "preview": {
                "destinatarios": nombres,
                "total": len(nombres),
                "curso": curso_desc,
                "accion": "Matrícula masiva en LMS Moodle UNSA"
            }
        }
        accion_rec = registrar_accion_pendiente(conversacion_id, "inscripcion_masiva", payload)
        return {
            "pending_action": accion_rec,
            "requires_approval": True
        }

# 6. Nodo: human_approval
async def node_human_approval(state: PIMSState) -> Dict[str, Any]:
    """
    Punto de control de aprobación humana (Human-in-the-Loop).
    Evalúa si la acción fue aprobada previamente (True/False) o requiere confirmación en generate_response.
    """
    approved = state.get("approved")
    return {"approved": approved}

# 7. Nodo: execute_action
async def node_execute_action(state: PIMSState) -> Dict[str, Any]:
    """
    Ejecuta físicamente la acción tras la aprobación humana.
    """
    pending = state.get("pending_action")
    if not pending:
        return {"tool_result": {"status": "error", "message": "No hay acción pendiente para ejecutar."}}

    user_id = state.get("user_id", "admin")
    resultado = await ejecutar_accion_preparada(pending, user_id=user_id)
    return {
        "tool_result": resultado,
        "pending_action": None,
        "requires_approval": False
    }

# 8. Nodo: generate_response
async def node_generate_response(state: PIMSState) -> Dict[str, Any]:
    """
    Genera la respuesta final estructurada en Markdown con citas ISO/Ley 29733.
    """
    messages = state.get("messages", [])
    user_id = state.get("user_id")
    user_rol = state.get("user_rol")
    intent = state.get("intent")
    rag = state.get("rag_context", [])
    tool_res = state.get("tool_result")
    pending = state.get("pending_action")
    approved = state.get("approved")

    # Si hay una acción que requiere aprobación y está esperando, informar al usuario
    if state.get("requires_approval") and pending:
        preview = pending.get("preview", {})
        texto_aprobacion = (
            f"He preparado la siguiente acción que requiere tu confirmación antes de ejecutarse:\n\n"
            f"> **📋 Vista Previa de la Acción ({pending.get('tipo')})**\n"
            f"> - **Destinatarios ({preview.get('total', 0)}):** {', '.join(preview.get('destinatarios', []))}\n"
        )
        if "asunto" in preview:
            texto_aprobacion += f"> - **Asunto:** {preview.get('asunto')}\n"
        if "cuerpo" in preview:
            texto_aprobacion += f"> - **Cuerpo:**\n> {preview.get('cuerpo')}\n"
        if "curso" in preview:
            texto_aprobacion += f"> - **Curso a matricular:** {preview.get('curso')}\n"

        texto_aprobacion += "\n¿Confirmas la ejecución de esta acción? Puedes presionar **Confirmar** o responder 'Sí'."
        return {"messages": messages + [AIMessage(content=texto_aprobacion)]}

    # Si fue rechazada
    if approved is False:
        texto_rechazo = "Acción cancelada. No se ha realizado ninguna modificación ni envío en el sistema."
        return {"messages": messages + [AIMessage(content=texto_rechazo)]}

    if intent == "consulta_usuarios" and isinstance(tool_res, dict) and tool_res.get("agrupado_por_facultad") is not None:
        return {"messages": messages + [AIMessage(content=_render_usuarios_agrupados(tool_res))]}

    # Construir prompt enriquecido con contexto
    prompt_context = f"Usuario ID: {user_id} | Rol: {user_rol}\n"
    prompt_context += f"Intención detectada: {intent}\n"
    if intent == "saludo":
        prompt_context += (
            "\nInstrucción: El usuario te ha saludado. Respóndele cordialmente de acuerdo a su rol institucional, "
            "dale la bienvenida y preséntate brevemente como el Agente #8 de Formación y Conciencia UNSA "
            "(PIMS ISO/IEC 27701:2025 Control A.3.17 y Ley N° 29733). Explícale de forma amigable y clara qué consultas "
            "o acciones puede realizar contigo (verificar cumplimiento de capacitaciones, consultar normativas de privacidad, "
            "explorar brechas competenciales, mapas de calor o coordinar convocatorias).\n"
        )
    elif intent == "analisis_brechas":
        try:
            from brechas import calcular_matriz_brechas
            mb = calcular_matriz_brechas()
            ev_hist_txt = "\n".join(
                f"  * Ciclo {ev['anio']}: Cumplimiento {ev['cumplimiento_pct']}% | Gap {ev['gap_pct']}% | Vencidos: {ev['cursos_vencidos']} | Respuestas eval.: {ev['evaluaciones_respondidas']} (Eficacia: {ev.get('eficacia_evaluaciones_pct')}%)"
                for ev in mb.get("evolucion_historica", [])
            )
            with get_db_connection() as conn:
                reincidentes = conn.execute(
                    f"""
                    SELECT u.id, u.nombre, u.rol, a25.formacion_id
                    FROM {fuente('formacion_usuario')} a25
                    JOIN {fuente('formacion_usuario')} a26
                      ON a25.user_id = a26.user_id AND a25.formacion_id = a26.formacion_id
                    JOIN {fuente('usuarios')} u ON u.id = a25.user_id
                    WHERE a25.periodo_anio = 2025 AND a25.estado = 'vencido'
                      AND a26.periodo_anio = 2026 AND a26.estado = 'vencido'
                    """
                ).fetchall()
            reinc_txt = ", ".join(f"{r['nombre']} ({r['rol']}, {r['formacion_id']})" for r in reincidentes) or "Ninguno"
            prompt_context += (
                f"\nInstrucción Prioritaria: El usuario solicita la Matriz de Brechas de Competencia por Rol (Skill Gap Analysis) "
                f"según el Control A.3.17 y Cláusula 7.2 de ISO/IEC 27701:2025 y Ley 29733 (Art. 19 / D.S. 003-2013-JUS Art. 38).\n"
                f"DATOS CUANTITATIVOS REALES DEL SISTEMA (Ciclo 2026):\n"
                f"- Tasa de Cumplimiento Institucional: {mb['kpis']['cumplimiento_global_pct']}%\n"
                f"- Brecha Institucional Promedio (Skill Gap): {mb['kpis']['gap_promedio_pct']}%\n"
                f"- Meta Normativa: {mb['kpis']['meta_institucional_pct']}%\n"
                f"- Gaps Críticos: {mb['kpis']['brechas_criticas_conteo']}\n"
                f"- Cursos Vencidos: {mb['kpis']['total_cursos_vencidos']}\n"
                f"- Reincidentes con curso vencido en 2025 y 2026: {reinc_txt}\n"
                f"- Evolución Histórica (2024-2026):\n{ev_hist_txt}\n"
                f"- Resumen por Estamento (2026):\n"
            )
            for r in mb["roles"]:
                prompt_context += f"  * {r['nombre_rol']}: Cumplimiento {r['cumplimiento_pct']}% | Gap: {r['gap_pct']}% | Severidad: {r['severidad'].upper()} (Completados: {r['completados']}, Pendientes: {r['pendientes']}, Vencidos: {r['vencidos']}, Sin Asignar: {r['sin_asignar']})\n"
        except Exception as e:
            logger.warning(f"Error cargando matriz cuantitativa: {e}")

        prompt_context += (
            "\nPresenta en tu respuesta una tabla Markdown comparativa por rol con: Estamento, Cursos Clave, % Cumplimiento, % Brecha (Skill Gap), Severidad y Acción Inmediata. "
            "Cita expresamente la Cláusula 7.2 (Competencia) y el Control A.3.17 de ISO/IEC 27701:2025, así como el Art. 38 del D.S. 003-2013-JUS. "
            "Explica que los datos se han sincronizado con la Matriz de Brechas institucional e "
            "INCLUYE OBLIGATORIAMENTE al final de tu respuesta el enlace interactivo markdown para abrir la pestaña: "
            "[📊 Abrir Matriz de Brechas de Competencia (Skill Gap)](#tab=brechas)\n"
        )
    elif intent == "mapa_calor_riesgos":
        try:
            from heatmap import calcular_mapa_calor
            hm = calcular_mapa_calor()
            prompt_context += (
                f"\nInstrucción Prioritaria: El usuario solicita el Mapa de Calor (Heatmap): Índice de Sensibilización sobre Riesgos de PII por Tema "
                f"conforme a ISO/IEC 27701:2025 Control A.3.17 (Sensibilización), Control A.3.11 y Ley N° 29733 (Principio de Seguridad Art. 19).\n"
                f"DATOS TERMOGRÁFICOS REALES DEL SISTEMA:\n"
                f"- Índice Global de Sensibilización: {hm['kpis']['indice_global_sensibilizacion']}/100\n"
                f"- Grado de Vulnerabilidad Institucional: {hm['kpis']['vulnerabilidad_promedio_pct']}%\n"
                f"- Zona Térmica Crítica (Máxima alerta): {hm['kpis']['zona_critica'] if 'zona_critica' in hm['kpis'] else hm['kpis']['zona_termica_critica']}\n"
                f"- Ejes en Alerta Roja: {hm['kpis']['ejes_en_alerta_roja']} de 6 dominios\n"
                f"- Desglose por Eje Temático:\n"
            )
            for e in hm["ejes"]:
                prompt_context += f"  * {e['nombre']} ({e['control_iso']}): Temperatura {e['temperatura_vulnerabilidad']}° ({e['etiqueta_termica']}) | Sensibilización {e['indice_sensibilizacion']}/100\n"
        except Exception as e:
            logger.warning(f"Error cargando datos de heatmap en agente: {e}")

        prompt_context += (
            "\nPresenta en tu respuesta una tabla Markdown termográfica con: Eje Temático, Control ISO, Nivel de Vulnerabilidad (°), Nivel Térmico y Medida Preventiva Sugerida. "
            "Cita el Control A.3.17 y el Control A.3.11 de ISO/IEC 27701:2025, así como el D.S. N° 016-2024-JUS (Reporte de brechas en 24h). "
            "Explica que los datos térmicos se han sincronizado con el Mapa de Calor institucional e "
            "INCLUYE OBLIGATORIAMENTE al final de tu respuesta el enlace interactivo markdown para abrir la pestaña: "
            "[🔥 Ver Mapa de Calor de Riesgos PII](#tab=heatmap)\n"
        )
    elif intent == "radar_cobertura":
        try:
            from radar import calcular_radar_cobertura
            r_info = calcular_radar_cobertura()
            rk = r_info["kpis"]
            tabla_estamentos = "| Estamento | Padrón | Inscritos | Aprobados | % Cobertura | Estado Radar |\n| :--- | :--- | :--- | :--- | :--- | :--- |\n"
            for em in r_info["estamentos"]:
                tabla_estamentos += f"| {em['icono']} {em['nombre']} | {em['padron_total']} | {em['inscritos']} | {em['completados']} | **{em['cobertura_pct']}%** | {em['estado_radar']} |\n"

            prompt_context += (
                f"\nDatos cuantitativos del Radar de Cobertura por Estamento (Control A.3.17 ISO 27701 y Cláusula 7.2):\n"
                f"- Cobertura Institucional Ponderada: {rk['cobertura_global_pct']}%\n"
                f"- Eficacia Formativa Global: {rk['eficacia_global_pct']}%\n"
                f"- Meta Institucional de Cobertura: {rk['meta_institucional_pct']}%\n"
                f"- Brecha Global: {rk['brecha_global_pct']}%\n"
                f"- Estamento Líder: {rk['estamento_lider']}\n"
                f"- Estamento Rezagado: {rk['estamento_rezagado']}\n\n"
                f"Tabla de Cobertura Multiaxial por Estamento Universitario:\n{tabla_estamentos}\n"
                "INCLUYE OBLIGATORIAMENTE en tu respuesta la tabla de cobertura estamental Markdown, analiza la simetría del polígono "
                "e INCLUYE al final el enlace interactivo markdown para abrir la pestaña: "
                "[🕸️ Explorar Gráfico de Radar de Cobertura](#tab=radar)\n"
            )
        except Exception as e:
            logger.warning(f"Error cargando radar en agente: {e}")
            prompt_context += (
                "\nInstrucción Prioritaria: El usuario solicita el Gráfico de Radar de Cobertura de Capacitación por Estamento Universitario "
                "(Control A.3.17 de ISO/IEC 27701:2025). Explica cómo se audita el alcance formativo transversal entre Pregrado, Posgrado, "
                "Docentes y Personal Administrativo para garantizar una cobertura superior a la meta institucional. "
                "INCLUYE OBLIGATORIAMENTE al final de tu respuesta el enlace interactivo markdown para abrir la pestaña: "
                "[🕸️ Explorar Gráfico de Radar de Cobertura](#tab=radar)\n"
            )
    elif intent == "formulario_capacitacion":
        prompt_context += (
            "\nInstrucción Prioritaria: Se ha preparado un Formulario de Evaluación y Diagnóstico interactivo estilo Google Forms "
            "con preguntas clave sobre la Ley N° 29733 (Derechos ARCO, Principio de Seguridad) y la norma ISO/IEC 27701:2025 "
            "(Control A.3.11 plazo de 24h para reporte de incidentes y Control A.3.17 toma de conciencia). "
            "Explica al usuario que puede previsualizar el formulario interactivo en pantalla y confirmar el envío a los correos institucionales de los destinatarios.\n"
        )
    elif intent == "agendar_calendario":
        prompt_context += (
            "\nInstrucción Prioritaria: Se ha preparado una convocatoria formal de evento en los calendarios institucionales "
            "(Google Calendar / Outlook mock) con enlace Google Meet y recordatorio automático para la capacitación en privacidad. "
            "Indica al usuario que revise los detalles del evento y confirme para agendar y despachar las invitaciones.\n"
        )
    elif intent == "analisis_comparativo":
        prompt_context += (
            "\nInstrucción Prioritaria (Demo 1 - Consulta Comparativa BD PIMS UNSA 2024-2026):\n"
            "Usa EXCLUSIVAMENTE los datos reales devueltos en `Resultados de Herramientas del Sistema`.\n"
            "Presenta tablas Markdown claras comparando:\n"
            "1. Evolución 2024 → 2025 → 2026 (cumplimiento, brecha y mejora Pre-capacitación vs. Post-capacitación).\n"
            "2. Sede Central vs. Filiales (Filial Camaná, Filial Mollendo, Filial El Pedregal).\n"
            "3. Docentes vs. Administrativos / CAS.\n"
            "4. Resumen de desaprobados/inasistentes detectados si aplica.\n"
            "Cita ISO/IEC 27701:2025 Cláusula 7.2 / Control A.3.17 y Ley N° 29733.\n"
        )
    if rag:
        prompt_context += "\nEvidencias y Normativas Recuperadas (RAG):\n" + "\n".join(rag) + "\n"
    if tool_res:
        prompt_context += f"\nResultados de Herramientas del Sistema:\n{json.dumps(tool_res, ensure_ascii=False, indent=2)}\n"

    last_query = messages[-1].content if messages else "¿En qué me puedes asistir?"

    mensajes_llm = [
        {"role": "user", "content": f"Contexto interno del sistema:\n{prompt_context}\n\nPregunta o instrucción del usuario: {last_query}"}
    ]

    respuesta_llm = await LLMService.chat_completion(
        messages=mensajes_llm,
        system_prompt=SYSTEM_PROMPT,
        temperature=0.2
    )

    return {"messages": messages + [AIMessage(content=respuesta_llm)]}

# 9. Nodo: derive_response
async def node_derive_response(state: PIMSState) -> Dict[str, Any]:
    """
    Responde de forma natural, inteligente y flexible a consultas fuera de alcance o generales,
    orientando amablemente al usuario hacia el propósito del agente (PIMS / Privacidad UNSA).
    """
    messages = state.get("messages", [])
    last_query = messages[-1].content if messages else "¿En qué puedo ayudarte?"
    user_rol = state.get("user_rol", "miembro de la comunidad")

    prompt = [
        {
            "role": "user",
            "content": (
                f"Eres el Agente #8 de Formación y Conciencia en Privacidad de la UNSA (PIMS ISO 27701:2025 / Ley 29733).\n"
                f"El usuario ({user_rol}) ha consultado algo que no corresponde directamente a tu función principal:\n"
                f"\"{last_query}\"\n\n"
                f"Instrucciones para responder:\n"
                f"1. Sé natural, empático, inteligente y conversacional. NUNCA respondas con una plantilla robótica ni digas que vaya a secretaría para cosas que no son trámites.\n"
                f"2. Si la pregunta es sobre la UNSA en general (por ejemplo: historia, fundación en 1828, lema, facultades o cultura agustina), responde con un dato breve, certero y respetuoso (1 o 2 frases interesantes).\n"
                f"3. Si es sobre un trámite ajeno (matrículas de carrera profesional, pagos, comedor, etc.), indícale con cortesía a qué oficina o canal universitario acudir.\n"
                f"4. Luego, recuerda amablemente que tu especialidad en este sistema es la gestión de capacitaciones y concienciación en Privacidad de Datos (Ley N° 29733 e ISO/IEC 27701:2025 A.3.17/A.3.11), e invítalo a consultarte sobre ello si lo necesita."
            )
        }
    ]

    try:
        respuesta = await LLMService.chat_completion(
            messages=prompt,
            temperature=0.3
        )
    except Exception as e:
        logger.warning(f"Error generando derivación con LLM: {e}")
        respuesta = (
            "Comprendo tu consulta, pero como **Agente de Formación y Conciencia de la UNSA**, mi ámbito de competencia "
            "se enfoca en la capacitación sobre **Protección de Datos Personales (Ley N° 29733)** y la norma **ISO/IEC 27701:2025**. "
            "Para ese tema en específico te sugiero consultar en los canales generales de la universidad."
        )

    return {"messages": messages + [AIMessage(content=respuesta)]}


# ==============================================================================
# CONDICIONALES DE ENCAMINAMIENTO
# ==============================================================================

def route_from_classify(state: PIMSState) -> str:
    intent = state.get("intent")
    if intent == "confirmacion_flujo":
        return "human_approval"
    nodo_llm = state.get("nodo_destino")
    if nodo_llm in ("prepare_action", "tool_call", "rag_search", "derive_response", "generate_response"):
        return nodo_llm
    if intent == "fuera_de_alcance":
        return "derive_response"
    elif intent in ("accion_masiva", "accion_individual", "formulario_capacitacion", "agendar_calendario", "citar_por_estatus", "nivelacion_estamento", "asignar_cursos_faltantes"):
        return "prepare_action"
    elif intent in ("consulta_normativa", "analisis_brechas", "mapa_calor_riesgos", "radar_cobertura"):
        return "rag_search"
    elif intent in ("consulta_estado", "consulta_usuarios", "analisis_comparativo"):
        return "tool_call"
    else:
        return "generate_response"

def route_from_approval(state: PIMSState) -> str:
    if state.get("approved") is True:
        return "execute_action"
    return "generate_response"


# ==============================================================================
# CONSTRUCCIÓN DEL GRAFO LANGGRAPH
# ==============================================================================

builder = StateGraph(PIMSState)

# Adición de los 9 nodos
builder.add_node("entry", node_entry)
builder.add_node("classify_intent", node_classify_intent)
builder.add_node("rag_search", node_rag_search)
builder.add_node("tool_call", node_tool_call)
builder.add_node("prepare_action", node_prepare_action)
builder.add_node("human_approval", node_human_approval)
builder.add_node("execute_action", node_execute_action)
builder.add_node("generate_response", node_generate_response)
builder.add_node("derive_response", node_derive_response)

# Definición de Aristas
builder.set_entry_point("entry")
builder.add_edge("entry", "classify_intent")

builder.add_conditional_edges(
    "classify_intent",
    route_from_classify,
    {
        "rag_search": "rag_search",
        "tool_call": "tool_call",
        "prepare_action": "prepare_action",
        "derive_response": "derive_response",
        "generate_response": "generate_response",
        "human_approval": "human_approval"
    }
)

builder.add_edge("rag_search", "generate_response")
builder.add_edge("tool_call", "generate_response")
builder.add_edge("prepare_action", "human_approval")

builder.add_conditional_edges(
    "human_approval",
    route_from_approval,
    {
        "execute_action": "execute_action",
        "generate_response": "generate_response"
    }
)

builder.add_edge("execute_action", "generate_response")
builder.add_edge("generate_response", END)
builder.add_edge("derive_response", END)

# Compilación del grafo ejecutable
pims_agent_graph = builder.compile(checkpointer=checkpointer)
