import json
import uuid
import logging
from datetime import datetime
from typing import Optional, List, Dict, Any
from pathlib import Path
from fastapi import FastAPI, Depends, HTTPException, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, StreamingResponse
from pydantic import BaseModel
from langchain_core.messages import HumanMessage, AIMessage
from langgraph.types import Command

from config import AGENT_MODE, DB_ENGINE, DEFAULT_PERIODO_ANIO, EVIDENCIAS_PATH, JWT_EXPIRATION_HOURS
from db import get_db_connection, init_schema, registrar_audit
from schemas_pims import EventoPIMSInput, RegistrarAsistenciaRequest, ResponderFormularioRequest
from auth import verify_password, create_access_token, get_current_user
from agente import pims_agent_graph
from actions import (
    obtener_accion_pendiente,
    eliminar_accion_pendiente,
    ejecutar_accion_preparada,
    is_approval_text,
    check_approval_semantic
)

# Inicialización de logging
logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(name)s: %(message)s")
logger = logging.getLogger("main")

# Inicializar esquema de Base de Datos al arrancar
init_schema()

app = FastAPI(
    title="PIMS UNSA - Agente #8 Formación y Conciencia",
    description="API Gateway y Backend para Sistema de Gestión de Privacidad ISO 27701:2025 y Ley 29733",
    version="1.0.0"
)

# Habilitar CORS para integración con Frontend Vue 3
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# ==============================================================================
# MODELOS PYDANTIC
# ==============================================================================

class LoginRequest(BaseModel):
    email: str
    password: str

class ChatMessageRequest(BaseModel):
    conversacion_id: str
    mensaje: str

class NuevaConversacionRequest(BaseModel):
    titulo: Optional[str] = "Nueva consulta"

class ApproveRequest(BaseModel):
    conversacion_id: str
    action_id: str
    approved: bool

# ==============================================================================
# ENDPOINTS DE AUTENTICACIÓN
# ==============================================================================

@app.post("/auth/login")
def login(req: LoginRequest):
    """
    Login de usuario (por defecto: admin / admin).
    Devuelve JWT de acceso con expiración de 8 horas.
    """
    with get_db_connection() as conn:
        # Búsqueda por email o por ID directo
        user = conn.execute(
            "SELECT * FROM usuarios WHERE (email = ? OR id = ?) AND activo = 1",
            (req.email, req.email)
        ).fetchone()

    if not user or not verify_password(req.password, user["password_hash"]):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Credenciales incorrectas. Verifique su usuario y contraseña."
        )

    token_data = {
        "sub": user["id"],
        "email": user["email"],
        "rol": user["rol"],
        "facultad": user["facultad"],
        "departamento": user["departamento"],
        "nombre": user["nombre"]
    }
    token = create_access_token(token_data)

    registrar_audit(user["id"], "login", {"email": user["email"], "rol": user["rol"]})

    return {
        "access_token": token,
        "token_type": "bearer",
        "user": {
            "id": user["id"],
            "email": user["email"],
            "nombre": user["nombre"],
            "rol": user["rol"],
            "facultad": user["facultad"],
            "departamento": user["departamento"]
        }
    }

@app.get("/auth/me")
def get_me(user: dict = Depends(get_current_user)):
    return {
        "id": user["id"],
        "email": user["email"],
        "nombre": user["nombre"],
        "rol": user["rol"],
        "facultad": user["facultad"],
        "departamento": user["departamento"]
    }

# ==============================================================================
# ENDPOINTS DE CONVERSACIONES Y CHAT
# ==============================================================================

@app.get("/chat/conversaciones")
def listar_conversaciones(user: dict = Depends(get_current_user)):
    """
    Devuelve la lista de conversaciones del usuario autenticado.
    """
    with get_db_connection() as conn:
        convs = conn.execute(
            "SELECT * FROM conversaciones WHERE user_id = ? ORDER BY updated_at DESC",
            (user["id"],)
        ).fetchall()
    return convs

@app.post("/chat/conversaciones")
def crear_conversacion(req: NuevaConversacionRequest, user: dict = Depends(get_current_user)):
    """
    Crea una nueva conversación independiente para el usuario.
    """
    conv_id = str(uuid.uuid4())
    now = datetime.now().isoformat()
    with get_db_connection() as conn:
        conn.execute(
            "INSERT INTO conversaciones (id, user_id, titulo, created_at, updated_at) VALUES (?, ?, ?, ?, ?)",
            (conv_id, user["id"], req.titulo or "Nueva consulta", now, now)
        )
    return {"id": conv_id, "titulo": req.titulo, "created_at": now, "updated_at": now}

@app.get("/chat/conversaciones/{conversacion_id}")
def obtener_conversacion(conversacion_id: str, user: dict = Depends(get_current_user)):
    """
    Carga todos los mensajes de una conversación histórica.
    """
    with get_db_connection() as conn:
        conv = conn.execute(
            "SELECT * FROM conversaciones WHERE id = ? AND user_id = ?",
            (conversacion_id, user["id"])
        ).fetchone()
        if not conv:
            raise HTTPException(status_code=404, detail="Conversación no encontrada")

        mensajes = conn.execute(
            "SELECT * FROM mensajes WHERE conversacion_id = ? ORDER BY id ASC",
            (conversacion_id,)
        ).fetchall()

    return {"conversacion": conv, "mensajes": mensajes}

# ==============================================================================
# CHAT PRINCIPAL CON STREAMING SSE & LANGGRAPH
# ==============================================================================

@app.post("/chat")
async def chat_endpoint(req: ChatMessageRequest, user: dict = Depends(get_current_user)):
    """
    Canal de chat con SSE Streaming.
    Orquesta LangGraph, valida entradas, clasifica intenciones y emite approval_required si aplica.
    """
    conversacion_id = req.conversacion_id
    user_msg_text = req.mensaje.strip()
    now = datetime.now().isoformat()

    # Guardar mensaje del usuario en SQLite
    with get_db_connection() as conn:
        conn.execute(
            "INSERT INTO mensajes (conversacion_id, rol, contenido, created_at) VALUES (?, ?, ?, ?)",
            (conversacion_id, "user", user_msg_text, now)
        )
        conn.execute(
            "UPDATE conversaciones SET updated_at = ? WHERE id = ?",
            (now, conversacion_id)
        )

    async def event_generator():
        try:
            pending = obtener_accion_pendiente(conversacion_id)
            approval_choice = await check_approval_semantic(user_msg_text, pending_action=pending) if pending else None

            # 1. Caso: El usuario respondió con texto libre de confirmación ("sí", "ok", "confirmo", etc.)
            if pending and approval_choice is not None:
                if approval_choice is True:
                    yield f"event: token\ndata: {json.dumps({'content': '✅ Confirmación recibida. Ejecutando acción en el sistema...\\n\\n'})}\n\n"
                    resultado = await ejecutar_accion_preparada(pending, user_id=user["id"])
                    eliminar_accion_pendiente(conversacion_id)

                    respuesta_final = (
                        f"{resultado.get('mensaje', 'Acción completada.')}\n\n"
                        f"Operación registrada bajo la supervisión del control **A.3.17 de ISO/IEC 27701 (Formación y Conciencia)**."
                    )
                else:
                    eliminar_accion_pendiente(conversacion_id)
                    respuesta_final = "❌ Operación cancelada a solicitud del usuario. No se aplicó ningún cambio."

                yield f"event: token\ndata: {json.dumps({'content': respuesta_final})}\n\n"

                # Persistir respuesta del asistente en SQLite
                with get_db_connection() as conn:
                    conn.execute(
                        "INSERT INTO mensajes (conversacion_id, rol, contenido, created_at) VALUES (?, ?, ?, ?)",
                        (conversacion_id, "assistant", respuesta_final, datetime.now().isoformat())
                    )
                yield f"event: done\ndata: {json.dumps({'status': 'completed'})}\n\n"
                return

            # Si había una acción pendiente pero el usuario NO respondió con confirmación
            # (hizo una nueva pregunta), se descarta la acción pendiente anterior.
            if pending and approval_choice is None:
                eliminar_accion_pendiente(conversacion_id)
                pending = None

            # 2. Caso normal: cargar historial reciente y ejecutar el grafo de LangGraph
            from langchain_core.messages import AIMessage as _LCAIMessage
            with get_db_connection() as conn:
                hist_rows = conn.execute(
                    "SELECT rol, contenido FROM mensajes WHERE conversacion_id = ? ORDER BY id DESC LIMIT 6",
                    (conversacion_id,),
                ).fetchall()
            hist_msgs = []
            for hr in reversed(hist_rows):
                if hr["rol"] == "user":
                    hist_msgs.append(HumanMessage(content=hr["contenido"]))
                else:
                    hist_msgs.append(_LCAIMessage(content=hr["contenido"]))
            if not hist_msgs:
                hist_msgs = [HumanMessage(content=user_msg_text)]

            initial_state = {
                "messages": hist_msgs,
                "user_id": user["id"],
                "user_rol": user["rol"],
                "user_facultad": user.get("facultad"),
                "conversacion_id": conversacion_id,
                "intent": "consulta_estado",
                "nodo_destino": None,
                "rag_context": [],
                "tool_name": None,
                "tool_args": None,
                "tool_result": None,
                "pending_action": None,
                "requires_approval": False,
                "approved": None
            }

            config = {"configurable": {"thread_id": conversacion_id}}

            # Ejecutar grafo
            final_output = await pims_agent_graph.ainvoke(initial_state, config=config)

            # Comprobar si quedó una acción pendiente que requiera aprobación humana de este turno
            if final_output.get("requires_approval") is True:
                action_pending = final_output.get("pending_action") or obtener_accion_pendiente(conversacion_id)
                if action_pending:
                    approval_payload = {
                        "action_id": action_pending.get("action_id"),
                        "tipo": action_pending.get("tipo"),
                        "preview": action_pending.get("preview", {})
                    }
                    yield f"event: approval_required\ndata: {json.dumps(approval_payload, ensure_ascii=False)}\n\n"
            else:
                eliminar_accion_pendiente(conversacion_id)

            # Transmitir mensaje final
            assistant_messages = [m for m in final_output.get("messages", []) if isinstance(m, AIMessage)]
            final_text = assistant_messages[-1].content if assistant_messages else "Consulta procesada con éxito."

            # Streaming de tokens al frontend
            for chunk in final_text.split(" "):
                yield f"event: token\ndata: {json.dumps({'content': chunk + ' '})}\n\n"

            # Persistir en SQLite
            with get_db_connection() as conn:
                conn.execute(
                    "INSERT INTO mensajes (conversacion_id, rol, contenido, created_at) VALUES (?, ?, ?, ?)",
                    (conversacion_id, "assistant", final_text, datetime.now().isoformat())
                )

            yield f"event: done\ndata: {json.dumps({'status': 'completed'})}\n\n"

        except Exception as e:
            logger.error(f"Error procesando SSE Chat: {e}", exc_info=True)
            yield f"event: error\ndata: {json.dumps({'error': str(e)})}\n\n"

    return StreamingResponse(event_generator(), media_type="text/event-stream")

# ==============================================================================
# ENDPOINT DE APROBACIÓN HUMANA (POST /chat/approve)
# ==============================================================================

@app.post("/chat/approve")
async def approve_endpoint(req: ApproveRequest, user: dict = Depends(get_current_user)):
    """
    Endpoint para reanudar el grafo tras confirmación por botón en la UI:
    {conversacion_id, action_id, approved: bool}
    Reanuda el grafo con Command(resume={'approved': req.approved}) o ejecuta directamente la acción.
    """
    conversacion_id = req.conversacion_id
    action_id = req.action_id
    approved = req.approved

    pending = obtener_accion_pendiente(conversacion_id)
    if not pending or pending.get("action_id") != action_id:
        # Intentar ejecutar con la que esté registrada si coincide
        if not pending:
            raise HTTPException(status_code=400, detail="No existe ninguna acción pendiente para esta conversación.")

    config = {"configurable": {"thread_id": conversacion_id}}

    try:
        if approved:
            resultado = await ejecutar_accion_preparada(pending, user_id=user["id"])
            response_text = resultado.get("mensaje", "Acción ejecutada con éxito.")
        else:
            response_text = "❌ Acción cancelada por el usuario. No se realizaron cambios."

        eliminar_accion_pendiente(conversacion_id)

        # Guardar en historial de chat
        now = datetime.now().isoformat()
        with get_db_connection() as conn:
            conn.execute(
                "INSERT INTO mensajes (conversacion_id, rol, contenido, created_at) VALUES (?, ?, ?, ?)",
                (conversacion_id, "user", "Confirmar" if approved else "Cancelar", now)
            )
            conn.execute(
                "INSERT INTO mensajes (conversacion_id, rol, contenido, created_at) VALUES (?, ?, ?, ?)",
                (conversacion_id, "assistant", response_text, now)
            )

        return {
            "status": "success",
            "approved": approved,
            "response": response_text
        }

    except Exception as e:
        logger.error(f"Error procesando aprobación: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail=str(e))

# ==============================================================================
# ENDPOINTS DE ESTADO Y PANEL LATERAL
# ==============================================================================

@app.get("/dashboard/estado")
def obtener_estado_dashboard(anio: Optional[int] = None, user: dict = Depends(get_current_user)):
    """
    Datos de cumplimiento formativo del usuario y métricas institucionales (Control A.3.17).
    """
    user_id = user["id"]
    periodo = int(anio or DEFAULT_PERIODO_ANIO)
    with get_db_connection() as conn:
        cursos = conn.execute(
            """
            SELECT fu.*, f.titulo, f.control_iso
            FROM formacion_usuario fu
            JOIN formaciones f ON fu.formacion_id = f.id
            WHERE fu.user_id = ? AND fu.periodo_anio = ?
            """,
            (user_id, periodo)
        ).fetchall()

        total_f = len(cursos)
        completadas = [c for c in cursos if c["estado"] == "completado"]
        pendientes_f = [c for c in cursos if c["estado"] in ("pendiente", "en_curso")]
        vencidas_f = [c for c in cursos if c["estado"] == "vencido"]
        certificados = [c for c in cursos if c.get("certificado_url")]

        cumplimiento_pct = int((len(completadas) / total_f * 100)) if total_f > 0 else 0

        # Métricas adicionales si el usuario es Admin
        admin_metrics = {}
        if user["rol"] == "admin":
            total_usuarios = conn.execute("SELECT count(*) as count FROM usuarios WHERE activo = 1").fetchone()["count"]
            hoy = datetime.now().strftime("%Y-%m-%d")
            correos_hoy = conn.execute(
                "SELECT count(*) as count FROM correos_enviados WHERE enviado_at LIKE ?",
                (f"{hoy}%",)
            ).fetchone()["count"]
            formaciones_activas = conn.execute("SELECT count(*) as count FROM formaciones").fetchone()["count"]

            admin_metrics = {
                "total_usuarios": total_usuarios,
                "correos_enviados_hoy": correos_hoy,
                "formaciones_activas": formaciones_activas
            }

    return {
        "periodo_anio": periodo,
        "usuario": {
            "id": user["id"],
            "nombre": user["nombre"],
            "rol": user["rol"]
        },
        "cumplimiento_pct": cumplimiento_pct,
        "formaciones_pendientes": len(pendientes_f),
        "formaciones_vencidas": len(vencidas_f),
        "certificados_vigentes": len(certificados),
        "detalle_formaciones": cursos,
        "admin_metrics": admin_metrics
    }

@app.get("/admin/correos")
def listar_correos_admin(user: dict = Depends(get_current_user)):
    """
    Permite consultar los correos enviados en SQLite (para auditar flujos de correo masivo).
    """
    if user["rol"] not in ("admin", "jefe", "auditor"):
        raise HTTPException(status_code=403, detail="Acceso denegado")

    with get_db_connection() as conn:
        correos = conn.execute(
            "SELECT * FROM correos_enviados ORDER BY enviado_at DESC LIMIT 50"
        ).fetchall()
    return correos

# ==============================================================================
# ENDPOINTS DE MATRIZ DE BRECHAS (SKILL GAP ANALYSIS ISO 27701)
# ==============================================================================

@app.get("/dashboard/brechas")
async def obtener_matriz_brechas_endpoint(
    rol: Optional[str] = None,
    anio: Optional[int] = None,
    sede: Optional[str] = None,
    user: dict = Depends(get_current_user)
):
    """
    Devuelve la Matriz de Brechas de Competencia por Rol (Skill Gap Analysis)
    conforme a ISO/IEC 27701:2025 Cláusula 7.2, 7.3, Control A.3.17 y Ley 29733.
    """
    from brechas import obtener_o_generar_diagnostico_ia, calcular_matriz_brechas
    try:
        if rol or (sede and sede.strip().lower() not in ("", "todas")):
            return calcular_matriz_brechas(rol_filtro=rol, anio=anio, sede_filtro=sede)
        data = await obtener_o_generar_diagnostico_ia(force_refresh=False, solicitante_id=user["id"], anio=anio)
        return data
    except Exception as e:
        logger.error(f"Error obteniendo matriz de brechas: {e}", exc_info=True)
        return calcular_matriz_brechas(rol_filtro=rol, anio=anio, sede_filtro=sede)

@app.post("/dashboard/brechas/diagnosticar")
async def forzar_diagnostico_brechas_ia(anio: Optional[int] = None, user: dict = Depends(get_current_user)):
    """
    Fuerza la ejecución en vivo del diagnóstico por parte del Agente Copiloto IA
    y persiste la evaluación como evidencia documental exigida por ISO 27701 Cláusula 7.2.
    """
    from brechas import obtener_o_generar_diagnostico_ia
    try:
        data = await obtener_o_generar_diagnostico_ia(force_refresh=True, solicitante_id=user["id"], anio=anio)
        return data
    except Exception as e:
        logger.error(f"Error forzando diagnóstico IA de brechas: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail=f"Error en diagnóstico IA: {str(e)}")

# ==============================================================================
# ENDPOINTS DE MAPA DE CALOR DE RIESGOS PII (HEATMAP ISO 27701)
# ==============================================================================

@app.get("/dashboard/heatmap")
async def obtener_mapa_calor_endpoint(
    facultad: Optional[str] = None,
    anio: Optional[int] = None,
    user: dict = Depends(get_current_user)
):
    """
    Devuelve el Mapa de Calor (Heatmap) de Vulnerabilidad y Sensibilización sobre Riesgos PII
    conforme a ISO/IEC 27701:2025 Control A.3.17, Control A.3.11 y Ley 29733.
    """
    from heatmap import obtener_o_generar_diagnostico_ia_heatmap, calcular_mapa_calor
    try:
        if facultad:
            return calcular_mapa_calor(facultad_filtro=facultad, anio=anio)
        data = await obtener_o_generar_diagnostico_ia_heatmap(force_refresh=False, solicitante_id=user["id"], anio=anio)
        return data
    except Exception as e:
        logger.error(f"Error obteniendo mapa de calor: {e}", exc_info=True)
        return calcular_mapa_calor(facultad_filtro=facultad, anio=anio)

@app.post("/dashboard/heatmap/diagnosticar")
async def forzar_diagnostico_heatmap_ia(anio: Optional[int] = None, user: dict = Depends(get_current_user)):
    """
    Fuerza el diagnóstico termográfico en vivo con el Copiloto IA y guarda la evaluación
    en evaluaciones_control para trazabilidad y auditoría.
    """
    from heatmap import obtener_o_generar_diagnostico_ia_heatmap
    try:
        data = await obtener_o_generar_diagnostico_ia_heatmap(force_refresh=True, solicitante_id=user["id"], anio=anio)
        return data
    except Exception as e:
        logger.error(f"Error forzando diagnóstico IA de heatmap: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail=f"Error en diagnóstico IA de heatmap: {str(e)}")

# ==============================================================================
# ENDPOINTS DE RADAR DE COBERTURA FORMATIVA (CONTROL A.3.17 & CLÁUSULA 7.2 ISO 27701)
# ==============================================================================

@app.get("/dashboard/radar")
async def obtener_radar_cobertura_endpoint(
    estamento: Optional[str] = None,
    facultad: Optional[str] = None,
    anio: Optional[int] = None,
    user: dict = Depends(get_current_user)
):
    """
    Devuelve las métricas multiaxiales del Radar de Cobertura por Estamento Universitario
    (Control A.3.17 y Cláusula 7.2 ISO/IEC 27701:2025).
    """
    from radar import obtener_o_generar_diagnostico_ia_radar, calcular_radar_cobertura
    try:
        if estamento or facultad:
            return calcular_radar_cobertura(estamento_filtro=estamento, facultad_filtro=facultad, anio=anio)
        data = await obtener_o_generar_diagnostico_ia_radar(force_refresh=False, solicitante_id=user["id"], anio=anio)
        return data
    except Exception as e:
        logger.error(f"Error obteniendo radar de cobertura: {e}", exc_info=True)
        return calcular_radar_cobertura(estamento_filtro=estamento, facultad_filtro=facultad, anio=anio)

@app.post("/dashboard/radar/diagnosticar")
async def forzar_diagnostico_radar_ia(anio: Optional[int] = None, user: dict = Depends(get_current_user)):
    """
    Fuerza el diagnóstico multiaxial en vivo con el Copiloto IA y guarda la evaluación
    en evaluaciones_control para trazabilidad y auditoría PIMS.
    """
    from radar import obtener_o_generar_diagnostico_ia_radar
    try:
        data = await obtener_o_generar_diagnostico_ia_radar(force_refresh=True, solicitante_id=user["id"], anio=anio)
        return data
    except Exception as e:
        logger.error(f"Error forzando diagnóstico IA de radar: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail=f"Error en diagnóstico IA de radar: {str(e)}")

# ==============================================================================
# ENDPOINTS DE FORMULARIOS (INVITACIONES TOKENIZADAS, RESPUESTAS Y RESULTADOS)
# ==============================================================================

@app.get("/formularios")
async def listar_formularios_capacitacion(anio: Optional[int] = None, user: dict = Depends(get_current_user)):
    """Lista todos los formularios de evaluación interactiva con conteos de participación."""
    with get_db_connection() as conn:
        if anio:
            forms = conn.execute(
                "SELECT * FROM formularios_capacitacion WHERE periodo_anio = ? ORDER BY created_at DESC",
                (anio,)
            ).fetchall()
        else:
            forms = conn.execute(
                "SELECT * FROM formularios_capacitacion ORDER BY periodo_anio DESC, created_at DESC"
            ).fetchall()

        for f in forms:
            f["preguntas"] = json.loads(f["preguntas_json"]) if f.get("preguntas_json") else []
            f["destinatarios"] = json.loads(f["destinatarios_json"]) if f.get("destinatarios_json") else []
            inv_count = conn.execute(
                "SELECT count(*) AS c FROM invitaciones_formulario WHERE form_id = ?", (f["id"],)
            ).fetchone()["c"]
            resps = conn.execute(
                "SELECT puntaje_obtenido, aprobado FROM respuestas_formulario WHERE form_id = ? AND id NOT LIKE 'resp_pre_%'",
                (f["id"],)
            ).fetchall()
            f["total_invitados"] = inv_count
            f["total_respondidos"] = len(resps)
            f["aprobados"] = sum(1 for r in resps if r["aprobado"] == 1)
            f["puntaje_promedio"] = round(sum(r["puntaje_obtenido"] for r in resps) / len(resps), 1) if resps else 0.0
    return {"status": "success", "total": len(forms), "formularios": forms}


@app.get("/mis-evaluaciones")
async def obtener_mis_evaluaciones(user: dict = Depends(get_current_user)):
    """Lista los formularios asignados al usuario autenticado."""
    from formularios_service import listar_mis_evaluaciones
    items = listar_mis_evaluaciones(user["id"])
    return {"status": "success", "total": len(items), "evaluaciones": items}


@app.get("/formularios/responder/{form_id}")
async def obtener_formulario_para_llenado(form_id: str, token: Optional[str] = None):
    """
    Endpoint público/tokenizado para abrir una evaluación identificando a la persona
    por su token nominal único (o vía endpoint autenticado).
    """
    from formularios_service import obtener_formulario_para_responder
    try:
        return obtener_formulario_para_responder(form_id=form_id, token=token)
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))
    except PermissionError as e:
        raise HTTPException(status_code=403, detail=str(e))


@app.get("/formularios/responder-sesion/{form_id}")
async def obtener_formulario_autenticado(form_id: str, user: dict = Depends(get_current_user)):
    """Permite abrir una evaluación usando la sesión JWT del usuario logueado."""
    from formularios_service import obtener_formulario_para_responder
    try:
        return obtener_formulario_para_responder(form_id=form_id, user_id=user["id"])
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))
    except PermissionError as e:
        raise HTTPException(status_code=403, detail=str(e))


@app.post("/formularios/responder/{form_id}")
async def enviar_respuesta_formulario(form_id: str, req: ResponderFormularioRequest):
    """Registra la respuesta nominal por token, califica y emite certificado si aprueba."""
    from formularios_service import registrar_respuesta_formulario
    try:
        return registrar_respuesta_formulario(
            form_id=form_id,
            respuestas_usuario=req.respuestas,
            token=req.token,
        )
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))
    except PermissionError as e:
        raise HTTPException(status_code=403, detail=str(e))


@app.post("/formularios/responder-sesion/{form_id}")
async def enviar_respuesta_formulario_autenticado(
    form_id: str,
    req: ResponderFormularioRequest,
    user: dict = Depends(get_current_user),
):
    """Registra la respuesta usando el usuario autenticado por JWT."""
    from formularios_service import registrar_respuesta_formulario
    try:
        return registrar_respuesta_formulario(
            form_id=form_id,
            respuestas_usuario=req.respuestas,
            token=req.token,
            user_id=user["id"],
        )
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))
    except PermissionError as e:
        raise HTTPException(status_code=403, detail=str(e))


@app.get("/formularios/{form_id}/resultados")
async def ver_resultados_formulario(form_id: str, user: dict = Depends(get_current_user)):
    """Devuelve estadísticas y listado nominal de respondidos/pendientes de un formulario."""
    if user["rol"] not in ("admin", "jefe", "auditor"):
        raise HTTPException(status_code=403, detail="Solo DPO, Jefaturas o Auditores pueden consultar resultados nominales.")
    from formularios_service import obtener_resultados_formulario
    try:
        return obtener_resultados_formulario(form_id)
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))


@app.post("/formularios/{form_id}/nivelacion/{target_user_id}")
async def crear_evaluacion_nivelacion_usuario(
    form_id: str,
    target_user_id: str,
    user: dict = Depends(get_current_user),
):
    """Genera una evaluación adaptativa cubriendo los temas/controles fallados por el usuario."""
    if user["rol"] not in ("admin", "jefe", "auditor"):
        raise HTTPException(status_code=403, detail="Solo DPO o Jefaturas pueden generar evaluaciones de nivelación.")
    from formularios_service import generar_nivelacion_por_fallos
    try:
        return generar_nivelacion_por_fallos(
            form_id=form_id,
            user_id=target_user_id,
            solicitante_id=user["id"],
        )
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))


# ==============================================================================
# ENDPOINTS DE CALENDARIO (.ICS + ASISTENCIA NOMINAL)
# ==============================================================================

@app.get("/eventos/calendario")
async def listar_eventos_calendario(anio: Optional[int] = None, user: dict = Depends(get_current_user)):
    """Lista los eventos y recordatorios de capacitación agendados en el calendario institucional."""
    from datetime import timedelta
    from urllib.parse import quote

    with get_db_connection() as conn:
        if anio:
            eventos = conn.execute(
                "SELECT * FROM eventos_calendario WHERE periodo_anio = ? ORDER BY fecha_inicio DESC",
                (anio,)
            ).fetchall()
        else:
            eventos = conn.execute(
                "SELECT * FROM eventos_calendario ORDER BY fecha_inicio DESC"
            ).fetchall()
        for ev in eventos:
            ev["asistentes"] = json.loads(ev["asistentes_json"]) if ev.get("asistentes_json") else []
            # Normalizar enlaces de sala ficticios heredados a sala Jitsi real
            if not ev.get("enlace_reunion") or "meet.google.com/unsa-" in str(ev.get("enlace_reunion")):
                ev["enlace_reunion"] = f"https://meet.jit.si/UNSA-PIMS-{ev['id']}"

            try:
                dt_start = datetime.fromisoformat(str(ev["fecha_inicio"]).replace(" ", "T"))
            except Exception:
                dt_start = datetime.now()
            dt_end = dt_start + timedelta(minutes=int(ev.get("duracion_minutos") or 60))
            g_dates = f"{dt_start.strftime('%Y%m%dT%H%M%S')}/{dt_end.strftime('%Y%m%dT%H%M%S')}"
            details_txt = f"{ev.get('descripcion') or ''}\nEnlace: {ev['enlace_reunion']}".strip()
            ev["google_calendar_url"] = (
                "https://calendar.google.com/calendar/render?action=TEMPLATE"
                f"&text={quote(ev['titulo'])}"
                f"&dates={g_dates}"
                f"&details={quote(details_txt)}"
                f"&location={quote(ev.get('ubicacion') or 'Virtual')}"
            )
            ev["outlook_calendar_url"] = (
                "https://outlook.live.com/calendar/0/deeplink/compose?path=/calendar/action/compose&rru=addevent"
                f"&subject={quote(ev['titulo'])}"
                f"&startdt={quote(dt_start.strftime('%Y-%m-%dT%H:%M:%S'))}"
                f"&enddt={quote(dt_end.strftime('%Y-%m-%dT%H:%M:%S'))}"
                f"&body={quote(details_txt)}"
                f"&location={quote(ev.get('ubicacion') or 'Virtual')}"
            )

            att_rows = conn.execute(
                "SELECT estado, count(*) AS c FROM asistencias_evento WHERE evento_id = ? GROUP BY estado",
                (ev["id"],)
            ).fetchall()
            att_summary = {r["estado"]: r["c"] for r in att_rows}
            ev["asistencias_resumen"] = {
                "asistio": att_summary.get("asistio", 0),
                "convocado": att_summary.get("convocado", 0),
                "ausente": att_summary.get("ausente", 0),
            }
            ev["ics_download_url"] = (
                f"/evidencias/{ev['ics_evidencia_id']}/descargar" if ev.get("ics_evidencia_id") else None
            )
    return {"status": "success", "total": len(eventos), "eventos": eventos}


@app.post("/eventos/calendario/{evento_id}/asistencia")
async def registrar_asistencia_evento(
    evento_id: str,
    req: RegistrarAsistenciaRequest,
    user: dict = Depends(get_current_user),
):
    """Permite confirmar asistencia nominal a un evento formativo (creando el registro si el usuario no estaba en la lista inicial)."""
    import hashlib
    now = datetime.now().isoformat()
    target_uid = req.user_id or user["id"]
    with get_db_connection() as conn:
        ev = conn.execute("SELECT id FROM eventos_calendario WHERE id = ?", (evento_id,)).fetchone()
        if not ev:
            raise HTTPException(status_code=404, detail="Evento no encontrado.")

        if req.token:
            att = conn.execute(
                "SELECT * FROM asistencias_evento WHERE evento_id = ? AND token_acceso = ?",
                (evento_id, req.token)
            ).fetchone()
            if not att:
                raise HTTPException(status_code=404, detail="Token de asistencia inválido para ese evento.")
            att_uid = att["user_id"]
            att_id = att["id"]
        else:
            att = conn.execute(
                "SELECT * FROM asistencias_evento WHERE evento_id = ? AND user_id = ?",
                (evento_id, target_uid)
            ).fetchone()
            if att:
                att_uid = att["user_id"]
                att_id = att["id"]
            else:
                # Upsert limpio para cualquier usuario autenticado (ej. admin/DPO participando en taller)
                u_row = conn.execute("SELECT id, email FROM usuarios WHERE id = ?", (target_uid,)).fetchone()
                if not u_row:
                    raise HTTPException(status_code=404, detail="Usuario no encontrado.")
                att_id = f"att_{uuid.uuid4().hex[:10]}"
                att_uid = u_row["id"]
                conn.execute(
                    """
                    INSERT INTO asistencias_evento (
                        id, evento_id, user_id, email_asistente, token_acceso, estado
                    ) VALUES (?, ?, ?, ?, ?, 'convocado')
                    """,
                    (att_id, evento_id, att_uid, u_row["email"], uuid.uuid4().hex[:20]),
                )

        h = hashlib.sha256(f"ATT|{evento_id}|{att_uid}|{req.estado}|{now}".encode("utf-8")).hexdigest()
        conn.execute(
            "UPDATE asistencias_evento SET estado = ?, confirmado_at = ?, hash_sha256 = ? WHERE id = ?",
            (req.estado, now, h, att_id)
        )
    registrar_audit(att_uid, "confirmar_asistencia_evento", {"evento_id": evento_id, "estado": req.estado})
    return {"status": "success", "evento_id": evento_id, "user_id": att_uid, "estado": req.estado, "hash_sha256": h}


@app.get("/eventos/calendario/{evento_id}/ics")
async def generar_y_descargar_ics(evento_id: str, user: dict = Depends(get_current_user)):
    """Genera (si no existe) y descarga el archivo .ics estándar de un evento."""
    from exportador import generar_evento_ics
    with get_db_connection() as conn:
        ev = conn.execute("SELECT * FROM eventos_calendario WHERE id = ?", (evento_id,)).fetchone()
        if not ev:
            raise HTTPException(status_code=404, detail="Evento no encontrado")
        evi_id = ev.get("ics_evidencia_id")
        if not evi_id:
            res = generar_evento_ics(ev, solicitante_id=user["id"])
            evi_id = res["evidencia_id"]
        evi = conn.execute("SELECT archivo_url FROM evidencias WHERE id = ?", (evi_id,)).fetchone()
    if not evi or not Path(evi["archivo_url"]).exists():
        raise HTTPException(status_code=404, detail="Archivo .ics no encontrado en disco")
    return FileResponse(evi["archivo_url"], media_type="text/calendar", filename=f"Evento_{evento_id}.ics")


# ==============================================================================
# ENDPOINTS DE EXPORTACIÓN DOCUMENTAL (DOCX PLANTILLA #09 + PDF REALES)
# ==============================================================================

@app.get("/exportar/plan-capacitacion")
async def exportar_plan_capacitacion_endpoint(
    anio: Optional[int] = None,
    version: str = "1.0",
    user: dict = Depends(get_current_user),
):
    """Rellena y descarga la plantilla oficial 09_Plan_de_capacitacion_y_concienciacion_ES.docx."""
    from exportador import exportar_plan_capacitacion_docx
    res = exportar_plan_capacitacion_docx(anio=anio, version=version, solicitante_id=user["id"])
    return FileResponse(
        res["archivo_url"],
        media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        filename=res["archivo"],
    )


@app.get("/exportar/muestra-registro")
async def exportar_muestra_registro_endpoint(
    anio: Optional[int] = None,
    user: dict = Depends(get_current_user),
):
    """Exporta 1 muestra de Registro de Capacitación y Evaluaciones con cabecera + 3 filas coherentes (Issue #6)."""
    from exportador import exportar_muestra_registro_docx
    res = exportar_muestra_registro_docx(anio=anio, solicitante_id=user["id"])
    return FileResponse(
        res["archivo_url"],
        media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        filename=res["archivo"],
    )


@app.get("/dashboard/comparativa")
async def obtener_comparativa_pims_endpoint(
    anio: Optional[int] = None,
    sede: Optional[str] = None,
    user: dict = Depends(get_current_user),
):
    """Endpoint comparativo 2024-2026: Sedes/Filiales, Docentes vs CAS y Pre vs Post capacitación."""
    from mcp_server import consultar_comparativa_pims
    return consultar_comparativa_pims(anio=anio, sede=sede)


@app.get("/exportar/brechas")
async def exportar_brechas_pdf_endpoint(anio: Optional[int] = None, user: dict = Depends(get_current_user)):
    """Genera y descarga el Informe Ejecutivo PDF de la Matriz de Brechas."""
    from exportador import exportar_informe_brechas_pdf
    res = exportar_informe_brechas_pdf(anio=anio, solicitante_id=user["id"])
    return FileResponse(res["archivo_url"], media_type="application/pdf", filename=res["archivo"])


@app.get("/exportar/formulario/{form_id}")
async def exportar_registro_formulario_endpoint(form_id: str, user: dict = Depends(get_current_user)):
    """Genera y descarga el Registro de Eficacia de Evaluación (REG-PIMS-7.2-02) en PDF."""
    from exportador import exportar_registro_formulario_pdf
    try:
        res = exportar_registro_formulario_pdf(form_id=form_id, solicitante_id=user["id"])
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))
    return FileResponse(res["archivo_url"], media_type="application/pdf", filename=res["archivo"])


@app.get("/evidencias/{evidencia_id}/descargar")
async def descargar_evidencia_archivo(evidencia_id: str):
    """Descarga un archivo de evidencia generado en ./evidencias/ (PDF, DOCX o ICS)."""
    with get_db_connection() as conn:
        ev = conn.execute("SELECT * FROM evidencias WHERE id = ?", (evidencia_id,)).fetchone()
    if not ev:
        raise HTTPException(status_code=404, detail="Evidencia no encontrada")
    path = Path(ev["archivo_url"])
    if not path.exists():
        raise HTTPException(status_code=404, detail="Archivo físico de evidencia aún no generado en disco")
    suffix = path.suffix.lower()
    media = (
        "application/pdf"
        if suffix == ".pdf"
        else "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
        if suffix == ".docx"
        else "text/calendar"
        if suffix == ".ics"
        else "application/octet-stream"
    )
    return FileResponse(str(path), media_type=media, filename=path.name)


# ==============================================================================
# ENDPOINTS DE INTEGRACIÓN MULTIAGENTE PIMS (JSON ENTRADA / SALIDA)
# ==============================================================================

@app.get("/health")
async def health_check():
    from rag import estado_rag
    return {
        "status": "ok",
        "agente": "G1_formacion_conciencia",
        "agent_mode": AGENT_MODE,
        "db_engine": DB_ENGINE,
        "rag": estado_rag(),
        "timestamp": datetime.now().isoformat(),
    }


@app.post("/integracion/evento-pims")
async def recibir_evento_pims_endpoint(payload: EventoPIMSInput, user: dict = Depends(get_current_user)):
    """Recibe JSON sin PII desde G8 (Incidentes), Auditorías o Riesgos y retorna plan estructurado."""
    from integracion import procesar_evento_pims
    return await procesar_evento_pims(payload, solicitante_id=user["id"])


@app.post("/integracion/campanas/{campana_id}/despachar")
async def despachar_campana_endpoint(campana_id: str, user: dict = Depends(get_current_user)):
    """Activa el formulario de una campaña inter-agente y despacha enlaces nominales."""
    from integracion import despachar_campana_incidente
    try:
        return despachar_campana_incidente(campana_id, solicitante_id=user["id"])
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))


@app.get("/integracion/campanas")
async def listar_campanas_endpoint(user: dict = Depends(get_current_user)):
    from integracion import listar_campanas_pims
    return {"status": "success", "campanas": listar_campanas_pims()}


@app.get("/integracion/campanas/{campana_id}")
async def obtener_campana_endpoint(campana_id: str, user: dict = Depends(get_current_user)):
    from integracion import obtener_estado_campana
    try:
        return obtener_estado_campana(campana_id)
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))


@app.get("/integracion/indicadores")
async def obtener_indicadores_integracion(anio: Optional[int] = None, user: dict = Depends(get_current_user)):
    from integracion import obtener_indicadores_pims
    return obtener_indicadores_pims(anio=anio)


@app.get("/integracion/soa/a3-17")
async def obtener_soa_integracion(anio: Optional[int] = None, user: dict = Depends(get_current_user)):
    from integracion import obtener_soa_control_a3_17
    return obtener_soa_control_a3_17(anio=anio)


@app.get("/integracion/plan-capacitacion/descargar")
async def descargar_plan_integracion(anio: Optional[int] = None, user: dict = Depends(get_current_user)):
    from exportador import exportar_plan_capacitacion_docx
    res = exportar_plan_capacitacion_docx(anio=anio, solicitante_id=user["id"])
    return FileResponse(
        res["archivo_url"],
        media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        filename=res["archivo"],
    )

if __name__ == "__main__":
    import uvicorn
    uvicorn.run("main:app", host="0.0.0.0", port=8000, reload=True)

