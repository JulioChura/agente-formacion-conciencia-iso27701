# Plan Definitivo de Desarrollo: Agente #1 — Formación y Conciencia (PIMS UNSA)

> **Objetivo:** Terminar todos los features y MCPs concebidos en tu sistema (**v1 Standalone**), incorporar el llenado automático de tu plantilla oficial (`09_Plan_de_capacitacion_y_concienciacion_ES.docx`), poblar el histórico de 3 años (`2024–2026`), y dejar expuestos los contratos **JSON de entrada/salida** como una feature visible desde v1 para acoplarse al PIMS unificado de 8 agentes en v2.

---

## 1. Triaje de MCPs y Complejidades (Qué se va vs. Qué se implementa)

### ❌ Qué SE VA / NO se implementa (por complejidad innecesaria o ser de otro agente)
1. **`consultar_pii`** (`backend/mcp_externos/postgres_mock.py`) → **Se elimina / desactiva.** Tiene 3 filas estáticas (`DATOS_LEGADOS_PII`), el inventario de PII pertenece al Agente de Procesos/Riesgos y nuestro agente nunca procesa PII cruda.
2. **OAuth real de Google Forms / Google Calendar API** → **No se implementa.** Se reemplaza por flujo web propio con **link + token único por persona** y archivos **`.ics` estándar** descargables/adjuntables (100% funcional sin credenciales de Google Cloud).
3. **LMS Moodle / SCORM completo** → **No se implementa.** `lms_mock.py` evoluciona para manejar `inscrito → en_curso → completado` automáticamente al aprobar evaluaciones.
4. **Firma electrónica PKI (`firma_mock`)** → **No se implementa.** La integridad documental queda cubierta con **SHA-256** + `audit_log` + confirmación **HITL**.
5. **Las otras 17 plantillas de `knowledge_base/plantillas_base/`** (`00`–`07`, `10`, `11`) → **No las llena tu agente** (son de los otros 7 agentes). Solo lees reglas de `00`/`03` y les envías JSON donde corresponde (`06` SoA, `10` Auditoría, `11` Minutas).
6. **Login (`auth.py`, `LoginView.vue`) y Chat UI completa (`ChatView.vue`)** → **Se quedan en v1** para operar y probar tu sistema completo; en **v2 (integrado)** se apagan con la bandera `AGENT_MODE=orchestrator` porque el Orquestador autentica y expone el chat vía `/chat` SSE.

---

## 2. Cómo se implementa CADA MCP que SÍ se queda y su conexión al PIMS

### 2.1 `crear_formulario_capacitacion` (Formularios + Link con Token por Persona)
* **Base de datos (`backend/db.py`):**
  * Nueva tabla `invitaciones_formulario`: `id`, `form_id`, `user_id`, `email_destino`, `token_acceso` (único), `estado` (`pendiente` | `respondido`), `enviado_at`, `respondido_at`.
  * Nueva tabla `respuestas_formulario`: `id`, `form_id`, `user_id`, `invitacion_id`, `respuestas_json`, `puntaje_obtenido`, `puntaje_minimo` (`70.0`), `aprobado` (`0`/`1`), `indice_percepcion` (escalas 1–5), `periodo_anio`, `hash_sha256`, `submitted_at`.
  * Columnas nuevas en `formularios_capacitacion`: `periodo_anio`, `puntaje_minimo`, `incidente_origen_id`.
* **Flujo completo:**
  1. En `agente.py` (`node_prepare_action`), el LLM/catálogo genera preguntas dinámicas según el tema o curso (no solo 3 fijas).
  2. Tras confirmación HITL (`ModalGoogleForm.vue` o chat), `crear_formulario_capacitacion` crea un `token_acceso` único por destinatario en `invitaciones_formulario`.
  3. El correo (`enviar_correo_masivo`) envía a cada persona su URL nominal: `/evaluacion/{form_id}?token={token_acceso}` (y además aparece en `GET /mis-evaluaciones` dentro del PIMS).
  4. En la nueva vista `EvaluacionView.vue` (`GET /formularios/responder/{form_id}?token=...`), el sistema identifica exactamente a la persona sin enviar `respuesta_correcta` al cliente.
  5. Al enviar (`POST /formularios/responder/{form_id}`): califica, guarda en `respuestas_formulario` con `hash_sha256`, marca la invitación como `respondido`, **y si aprueba (`>= 70%`)**, actualiza `formacion_usuario` a `completado`, actualiza `lms_mock` a `completado` y ejecuta `generar_certificado` automáticamente.
* **Conexión UI:** Pestaña/subpanel **"📋 Evaluaciones y Formularios"** con participación, nota promedio, listado nominal de respondidos vs. pendientes (`GET /formularios/{id}/resultados`) y actualización inmediata de Matriz de Brechas, Heatmap y Radar.

### 2.2 `gestionar_alta_formacion` + `lms_mock.py` (LMS UNSA)
* Se amplía `lms_mock.py` con actualización de estado (`inscrito` → `en_curso` → `completado` al aprobar evaluación).
* En `agente.py`, se corrige `route_from_classify` para enrutar **`accion_individual`** hacia `prepare_action` (permitiendo *"inscríbeme en f001"* y *"descarga mi certificado de f003"* desde el chat con confirmación HITL).
* En `PanelEstado.vue`, cada curso pendiente muestra acceso directo a su evaluación activa.

### 2.3 `programar_evento_calendario` (Calendario `.ics` + Asistencia Nominal)
* Al confirmarse el evento, además de insertar en `eventos_calendario`, genera un archivo **`.ics` estándar** en `./evidencias/` (descargable vía `/evidencias/{id}/descargar` e incluido como enlace en los correos de invitación).
* Se añade link/token de confirmación de asistencia (`/asistencia/{evento_id}?token=...`) y registro manual/DPO (`POST /eventos/calendario/{id}/asistencia`), alimentando el cronograma de la plantilla `#09` y evidencias Cláusula 7.3.

### 2.4 `enviar_correo_masivo` + `correo_mock.py`
* Sigue enviando correos reales vía Resend API / SMTP con `hash_sha256` y aprobación HITL.
* Se conecta a plantillas en `knowledge_base/plantillas/correos/` permitiendo personalización por destinatario (`{nombre}`, `{enlace_evaluacion}` con token único, `{enlace_ics}`).

### 2.5 `generar_certificado` + `guardar_evidencia` + Exportador Documental (`backend/exportador.py`)
* Usando **`fpdf`** y **`python-docx`** (ya instalados en el entorno):
  * `generar_certificado` emite **PDFs reales** (membrete UNSA PIMS, nombre, curso, control ISO, nota, fecha, código de evidencia y `hash_sha256`), descargables vía `GET /evidencias/{id}/descargar`.
  * `exportar_documento_pims` exporta **Matriz de Brechas (PDF)**, **Registro de Resultados de Formulario (PDF/DOCX)** y el **Plan de Capacitación `#09` (DOCX)**.

---

## 3. Tu Plantilla Oficial (`09_Plan_de_capacitacion_y_concienciacion_ES.docx`): Cómo y Cuándo se llena

Archivo base real: `knowledge_base/plantillas_base/09_Plan_de_capacitacion_y_concienciacion/Plan_de_capacitacion_y_concienciacion_ES.docx`.

### ¿Cómo se llena? (con `python-docx` sin alterar el original)
1. **Header y Footer:** `[nombre de la organización]` → `Universidad Nacional de San Agustín de Arequipa (UNSA) - PIMS`, `[nivel de confidencialidad]` → `Uso Interno / Institucional`, `ver. [versión] del [fecha]` → versión dinámica y fecha actual.
2. **Tuneo normativo:** Corrige `"continuidad del negocio"` en la cabecera de la Tabla 0 a `"protección de datos personales y privacidad (PIMS ISO/IEC 27701)"`; reemplaza `[otros métodos comunes en la organización]` por `formularios diagnósticos interactivos, simulacros de phishing y alertas 24h`.
3. **Tabla 0 (Matriz por Cargo — 6 columnas):** Llena por cada estamento (`Docentes`, `Administrativos`, `Jefaturas`, `DPO/TI`, `Auditores`) con competencias de `REQUISITOS_ROL_ISO`, cursos (`f001`–`f005`), registros reales (`completados/exigidos` y códigos de evidencias del año), cumplimiento de objetivos (`Sí` / `En proceso`) y logros de eficacia desde `respuestas_formulario`.
4. **Tabla 1 (Cronograma Anual Ene–Dic):** Marca los meses reales donde existen eventos de `eventos_calendario`, `formularios_capacitacion` y `correos_enviados` del año elegido.
5. **Responsabilidades:** Reemplaza los 4 `[cargo]`, `[descripción del lugar de archivo]` (`Repositorio Documental PIMS UNSA /evidencias`) y `[cantidad]` (`5` años).

### ¿Cuándo se llena?
1. **Bajo demanda en UI / Chat:** Clic en **"📄 Exportar Plan #09 (DOCX)"** (eligiendo año `2024`, `2025` o `2026`) o por petición en el chat. Se genera con los datos vivos de SQLite en ese instante, se guarda con SHA-256 en `evidencias` y se descarga.
2. **Al cerrar una campaña / hito:** Regeneración con nueva versión (`ver. 1.1`, `1.2`) tras cerrar evaluaciones o campañas derivadas de incidentes.
3. **A petición de otros agentes en Fase 2:** Vía `GET /integracion/plan-capacitacion/descargar?anio=2026`.

---

## 4. Histórico Sintético 2024–2026 (SDD)

* Se añade `periodo_anio` (`2024`, `2025`, `2026`) en `formacion_usuario`, `formularios_capacitacion`, `respuestas_formulario`, `eventos_calendario`, `evaluaciones_control` y `evidencias`.
* `seed_data.py` y `seed_content.py` poblarán 3 años coherentes con evolución real:
  * **2024:** ~48% cumplimiento, 2 formularios cerrados con respuestas, 3 eventos, dictamen 2024.
  * **2025:** ~68% cumplimiento, 3 formularios respondidos, 1 campaña de incidente histórica (`INC-2025-003`), 4 eventos, dictámenes 2025.
  * **2026:** Estado actual (~76–82%), ingresantes sin asignar (`nuevo1`–`nuevo5`), reincidentes en `f004` (`juan.perez`, `carlos.ruiz` vencidos en 2025 y 2026), formularios activos para demo en vivo.
* `brechas.py`, `heatmap.py` y `radar.py` aceptarán filtro `anio` y devolverán `evolucion_historica` (`2024 -> 2025 -> 2026`), con selector de año en `ChatView.vue`.

---

## 5. Puente JSON Inter-Agente (Feature visible desde v1)

* **Entrada (`POST /integracion/evento-pims`):** Recibe JSON **sin PII** de G8 (Incidentes), Auditorías o Riesgos (`referencia_id`, `estamentos_objetivo`, `controles_iso`, `lecciones_aprendidas`). Calcula la brecha real de esos estamentos, crea una campaña en `campanas_incidente`, arma un plan de 3 capacitaciones y deja listo un borrador de formulario en `formularios_capacitacion`, devolviendo JSON estructurado sin PII.
* **Salidas JSON:**
  * `GET /integracion/indicadores?anio=2026` (para **Indicadores** y **Minutas #11**)
  * `GET /integracion/soa/a3-17?anio=2026` (para **SoA #06**)
  * `GET /integracion/campanas/{campana_id}` (para **G8** y **Acciones Correctivas**)
  * `GET /integracion/plan-capacitacion/descargar?anio=2026` (descarga `.docx` de tu plantilla `#09`)
* **Feature visible en tu UI (v1):** Nueva pestaña **"🔗 Integración y Documentos PIMS"** con:
  1. Historial de campañas disparadas por otros agentes y botón para aprobar/enviar su evaluación por HITL.
  2. Botón **"Simular Evento de Agente Externo (G8 / Auditoría)"** para enviar un JSON de prueba en vivo y visualizar el JSON de respuesta.
  3. Inspector de JSON de salida (Indicadores / SoA A.3.17) y descarga de la Plantilla `#09`.

---

## 6. Orden de Ejecución (4 Sprints)

1. **Sprint 1 — Exportador y Plantilla `#09`:** `backend/exportador.py` (`python-docx` + `fpdf`), certificados PDF reales, descarga `/evidencias/{id}/descargar`, fix de `accion_individual` en `agente.py`, y botones de descarga en `ChatView.vue`.
2. **Sprint 2 — Formularios + Link Nominal por Persona:** tablas `invitaciones_formulario` y `respuestas_formulario`, tokens por usuario en `crear_formulario_capacitacion` y correos personalizados, endpoints `/formularios/responder/{id}` y `/resultados`, vista `EvaluacionView.vue` y panel de evaluaciones en `ChatView.vue`.
3. **Sprint 3 — Calendario `.ics` + Asistencia + Histórico 2024–2026 (SDD):** `.ics` descargable, registro de asistencia, seed de 3 años (`2024–2026`), filtro `anio` en `brechas.py`, `heatmap.py`, `radar.py` y selector de año en `ChatView.vue`.
4. **Sprint 4 — Puente JSON Multiagente + Switch `AGENT_MODE`:** `schemas_pims.py`, `integracion.py`, tabla `campanas_incidente`, endpoints `/integracion/*`, desactivar `consultar_pii` en modo integrado (`AGENT_MODE=orchestrator`), y pestaña **"🔗 Integración y Documentos PIMS"** en `ChatView.vue`.
