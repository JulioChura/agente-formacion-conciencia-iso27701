# Estado Actual del Sistema — Agente #8: Formación y Conciencia (PIMS UNSA)

**Normativa cubierta:** ISO/IEC 27701:2025 (Cláusulas 7.2, 7.3, Control A.3.17, A.3.11) · Ley N° 29733 · D.S. 003-2013-JUS Art. 38 · D.S. 016-2024-JUS  
**Stack técnico:** FastAPI + LangGraph (9 nodos) + FastMCP + ChromaDB + SQLite (`backend/agente.db`) + Vue 3 / Pinia / Vite

---

## 1. Arquitectura y Flujo del Agente

El núcleo conversacional (`backend/agente.py`, `backend/prompts.py`, `backend/state.py`, `backend/main.py`) opera mediante un grafo de **9 nodos en LangGraph**:
`entry` → `classify_intent` → [`prepare_action` | `tool_call` | `rag_search` | `derive_response` | `generate_response`] → (`human_approval` → `execute_action` → `generate_response`).

- **Contexto completo por turno:** `POST /chat` recupera los últimos 6 mensajes desde SQLite (`hist_msgs`), y `node_entry` carga dinámicamente `.agents/skills/formacion-conciencia-iso27701/SKILL.md` en `state["skill_content"]`.
- **Enrutamiento 100% LLM:** `node_classify_intent` envía al LLM (`INTENT_CLASSIFICATION_PROMPT`) el contexto de `SKILL.md`, el historial reciente, el rol del usuario autenticado y el mensaje actual. El LLM clasifica el **`intent`**, extrae las **`entidades`** y decide el **`nodo_destino`** del grafo LangGraph.
- **Resolución estricta de personas (`_resolver_usuarios_especificos`):** Aplica precedencia de coincidencia exacta por `user_id` o correo electrónico completo con `@` (Nivel 1) antes de coincidencia por nombre (Nivel 2), respetando RBAC por rol/facultad.
- **Human-in-the-Loop (HITL) (`backend/actions.py`):** Toda operación de escritura, matrícula, creación de formulario, programación de calendario o envío de correo genera vista previa de confirmación en `TarjetaConfirmacion.vue` antes de ejecutarse.

---

## 2. Servicios y Catálogo de Herramientas MCP (`backend/mcp_server.py`)

El servidor MCP expone **14 herramientas (`@mcp.tool`)** orquestadas desde `backend/mcp_client.py`, apoyadas por conectores externos en `backend/mcp_externos/` (`correo_mock.py` con soporte SMTP/Resend real + auditoría SQLite, y `lms_mock.py` para matrículas Moodle UNSA):

| Herramienta MCP | Función principal |
| :--- | :--- |
| `gestionar_alta_formacion` | Matricula a un usuario en BD y LMS (`en_curso`) respetando cursos ya `completado`. |
| `consultar_estado_formacion` | Consulta cursos completados, pendientes, vencidos, certificados y perfil individual. |
| `generar_reporte_conciencia` | Consolida tasas de cumplimiento formativo global o por facultad. |
| `evaluar_matriz_brechas` | Calcula KPIs, severidades y brechas competenciales por rol, ciclo y sede. |
| `evaluar_mapa_calor` | Calcula el índice térmico de susceptibilidad en los 6 ejes de riesgos PII. |
| `evaluar_radar_cobertura` | Calcula cobertura y eficacia por estamento universitario y sedes/filiales. |
| `crear_formulario_capacitacion` | Crea evaluaciones nominales con preguntas barajadas e invitaciones tokenizadas. |
| `programar_evento_calendario` | Registra sesiones con sala Jitsi Meet, enlaces Google/Outlook Calendar y archivo `.ics`. |
| `listar_usuarios` | Filtra usuarios respetando RBAC por rol, facultad, antigüedad y estado formativo. |
| `enviar_correo_masivo` | Envía correos masivos o individualizados con cuerpos personalizados (`correo_enviar`). |
| `generar_certificado` | Emite certificados PDF con sello SHA-256 y los registra en `evidencias`. |
| `exportar_documento_pims` | Genera Plan #09 DOCX, Muestra 3 Filas REG-PIMS-7.2 DOCX, Informe Brechas PDF o REG-7.2 PDF. |
| `consultar_comparativa_pims` | Compara evolución histórica 2024–2026 por Sedes/Filiales, Docentes vs. CAS y Pre vs. Post. |
| `segmentar_responsables_estatus` | Clasifica personal en BD por estatus (`desaprobados_inasistentes`, `en_progreso`, `al_dia`) con filtro por sede. |

---

## 3. Servicios y Endpoints REST (`backend/main.py`)

- **Autenticación y Sesión:** `POST /auth/login`, `GET /auth/me` (JWT con RBAC: `admin`, `jefe`, `auditor`, `docente`, `administrativo`).
- **Chat y HITL:** `GET/POST /chat/conversaciones`, `GET /chat/conversaciones/{id}`, `POST /chat` (SSE), `POST /chat/approve`.
- **Dashboards e IA:**
  - `GET /dashboard/estado` · `GET /admin/correos` · `GET /dashboard/comparativa`
  - `GET /dashboard/brechas` (soporta `rol`, `anio`, `sede`) · `POST /dashboard/brechas/diagnosticar`
  - `GET /dashboard/heatmap` · `POST /dashboard/heatmap/diagnosticar`
  - `GET /dashboard/radar` · `POST /dashboard/radar/diagnosticar`
- **Evaluaciones Nominales:**
  - `GET /formularios` · `GET /mis-evaluaciones`
  - `GET/POST /formularios/responder/{form_id}` (por token nominal) · `GET/POST /formularios/responder-sesion/{form_id}` (por sesión JWT)
  - `GET /formularios/{form_id}/resultados` · `POST /formularios/{form_id}/nivelacion/{target_user_id}`
- **Calendario `.ics` y Asistencia:** `GET /eventos/calendario`, `POST /eventos/calendario/{evento_id}/asistencia`, `GET /eventos/calendario/{evento_id}/ics`.
- **Exportación y Evidencias:** `GET /exportar/plan-capacitacion`, `GET /exportar/muestra-registro`, `GET /exportar/brechas`, `GET /exportar/formulario/{form_id}`, `GET /evidencias/{evidencia_id}/descargar`.
- **Integración PIMS (JSON):** `POST /integracion/evento-pims`, `POST /integracion/campanas/{campana_id}/despachar`, `GET /integracion/campanas`, `GET /integracion/campanas/{campana_id}`, `GET /integracion/indicadores`, `GET /integracion/soa/a3-17`, `GET /integracion/plan-capacitacion/descargar`, `GET /health`.

---

## 4. Features Implementadas en el Frontend (`Vue 3`)

1. **Copiloto Conversacional (`ChatView.vue`):** Consultas normativas (RAG), perfil individual de usuarios, comparativas 2024–2026 por sede/CAS/Pre-Post, citación diferenciada por estatus y aprobación HITL (`TarjetaConfirmacion.vue`, `ModalGoogleForm.vue`).
2. **Matriz de Brechas (`Skill Gap Analysis`):**
   - Selector de ciclo histórico **2024 / 2025 / 2026** (los ciclos históricos bloquean acciones correctivas en modo auditoría solo lectura).
   - **Comparativa Institucional UNSA + Filtro por Sede:** Tarjetas clicables y píldoras para `Todas las Sedes`, `Sede Central`, `Filial Camaná`, `Filial Mollendo`, `Filial El Pedregal`, además de `Pre → Post` y `Docentes vs. Administrativos/CAS`.
   - **Personal con Brechas:** Muestra `sede` y `modalidad_contrato`, botón **Asignar cursos** (cuando hay módulos `sin_asignar`) y botón **Enviar correo individual**.
   - **Exportables:** `Plan #09 (DOCX)`, `Muestra Registro 3 Filas (DOCX)` e `Informe (PDF)`.
3. **Mapa de Calor de Riesgos PII:** 6 ejes de privacidad con filtro por facultad, diagnóstico IA y botón **Iniciar campaña preventiva** (crea campaña, formulario nominal y envía correos).
4. **Radar de Cobertura:** Gráfico multiaxial SVG, métricas por sede/filial y botones **Nivelar** (deshabilitado cuando el estamento está al 100%, caso contrario prepara `nivelacion_estamento`), **Google Form** y **Calendario**.
5. **Evaluaciones y Calendario:**
   - **Bandeja personal** (*Mis Evaluaciones Asignadas*) y **tabla institucional** (*Formularios de Capacitación*).
   - Modal **Resultados** con columna `Sede / Modalidad`, `Nota`, enlace nominal `Abrir como <user_id>` y botón **Generar Refuerzo** para desaprobados (crea evaluación adaptativa cubriendo los controles/temas fallados).
   - Banco de preguntas verificado (`backend/question_bank.py`) con opciones barajadas y actualización automática de métricas entre pestañas al enviar respuestas (`EvaluacionView.vue`).
   - Cronograma con enlaces Google Calendar, Outlook, sala Jitsi, `.ics`, confirmación de asistencia y envío de convocatoria por correo.
6. **Integración PIMS (JSON):** Simulación de incidentes (G8), despacho de campañas (activa formulario, asigna cursos faltantes y envía correos), seguimiento de cierre y acceso directo a **Ver Resultados**.

---

## 5. Documentación y Plantillas Utilizadas (`knowledge_base/`)

| Recurso | Función en el sistema |
| :--- | :--- |
| `knowledge_base/plantillas_base/09_Plan_de_capacitacion_y_concienciacion/Plan_de_capacitacion_y_concienciacion_ES.docx` | Plantilla DOCX base utilizada por `exportador.py` para generar el **Plan #09**. |
| `knowledge_base/plantillas/correos/invitacion_formulario.txt` | Plantilla de correo nominal con token usada al despachar formularios (`actions.py`). |
| `knowledge_base/plantillas/correos/invitacion_evento_calendario.txt` | Plantilla de correo usada al programar eventos en calendario (`actions.py`). |
| `knowledge_base/normativas/iso/` (`27001`, `27002`, `27701`, `29100`) | Estándares internacionales indexados en `normas_iso` (`ingesta.py` / `rag.py`). |
| `knowledge_base/normativas/peru/` (`ley_29733`, `ley_29733_reglamento`, `ds_016_2024_jus_completo`, `gdpr_ready`) | Marco legal nacional y de referencia indexado en `normas_iso`. |
| `knowledge_base/normativas/reglamentos_unsa/` (`estatuto_unsa`, `mof_unsa`, `rof_organigrama_unsa`, `csirt_unsa`, `directiva_001_2025`, `backup_control_accesos`, `plan_control_institucional`, `rcu_0422_2026`, `reglamento_proteccion_datos_estudiantes`) | Reglamentos internos UNSA indexados en `politicas_negocio`. |
| `knowledge_base/politicas/seguridad_informacion/formulario_arco.pdf` | Política y formato ARCO indexado en `politicas_negocio`. |

---

## 6. Cuentas Demo Trazables (`backend/init_db.py`) y Arranque

La BD inicializa `69` usuarios (`65` activos) con trazabilidad explícita por sede y modalidad:
- **Admin / DPO:** `admin` / `admin` · `juliochura68` / `admin` (`Sede Central · Gestión TI / DPO`)
- **Docentes:** `usuario.docente.camana` / `demo123` (`Filial Camaná`), `churajulio68` / `admin` (`Filial Mollendo`), `usuario.docente.pedregal` / `demo123` (`Filial El Pedregal`), `juan.perez` / `juan123` (`Filial El Pedregal`), `ana.gomez` / `ana123` (`Sede Central`)
- **Administrativos CAS:** `usuario.cas.camana` / `demo123` (`Filial Camaná`), `usuario.cas.mollendo` / `demo123` (`Filial Mollendo`), `usuario.cas.central` / `demo123` (`Sede Central`)
- **Jefatura y Auditoría:** `usuario.jefe.mollendo` / `demo123` (`Filial Mollendo`), `jchuraaca` / `admin` (`Sede Central`), `elena.vargas` / `elena123` (`Control Interno`)

**Comandos principales:**
- Re-poblar BD: `$env:PYTHONPATH='backend'; .\env\Scripts\python.exe backend\init_db.py`
- Iniciar Backend: `iniciar_backend.bat` (o `uvicorn main:app --reload` en `backend/`)
- Iniciar / Compilar Frontend: `cd frontend && npm run dev` · `npm run build`
