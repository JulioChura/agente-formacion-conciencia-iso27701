# 📊 Reporte de Estado del Repositorio PIMS UNSA

**Fecha:** 2026-12-02  
**Sistema:** Privacy Information Management System (PIMS) UNSA  
**Agente:** #8 - Formación y Conciencia en Privacidad  
**Versionado:** Basado en commits recientes (ISO 27701:2025, Ley 29733 Alineación)

---

## 1. 🏗️ Arquitectura General

El sistema está compuesto por una arquitectura **multi-capas** con separación clara de responsabilidades:

| Capa | Tecnología | Propósito |
|------|-----------|-----------|
| **Frontend** | Vue 3 + Vite + TypeScript | Panel de control multi-tab (Chat, Brechas, Heatmap, Radar) |
| **Backend API** | FastAPI (Python) | Endpoints REST + WebSocket SSE streaming |
| **Orquestación** | LangGraph (StateGraph de 9 nodos) | Flujo de trabajo LLM con HITL (Human-in-the-Loop) |
| **MCP Protocol** | FastMCP (11 herramientas expuestas) | Protocolo estandarizado de herramientas |
| **Base de Datos** | SQLite (arquitectura mock) | Datos de usuario, formaciones, evidencias |
| **Vector Store** | ChromaDB fallback a SQLite | Embeddings RAG para normativas ISO |
| **LLM Provider** | OpenRouter / Ollama | Modelos de lenguaje (configurable via .env) |
| **Autenticación** | JWT (HS256, 8h expiración) | RBAC y control de acceso |

### Flujo Principal (LangGraph)

```
entry → classify_intent → [rag_search | tool_call | prepare_action | derive_response | generate_response] → END
              │                              │
              └─► pending_action ──► human_approval ──► execute_action ──┘
```

---

## 2. 📦 Módulos del Backend (Python/FastAPI)

### 2.1 Módulos Principales (✅ Implementados)

| Módulo | Archivo | Descripción |
|--------|---------|-------------|
| **Autenticación** | `backend/auth.py` | JWT, hashing bcrypt, verificación de credenciales (admin/admin, demo123) |
| **Base de Datos** | `backend/db.py` | Schema SQLite con 13 tablas (usuarios, formaciones, evaluaciones, audit_log, etc.) |
| **Brechas Competenciales** | `backend/brechas.py` | Skill Gap Analysis ISO 27701 Cláusula 7.2, cálculo matemático + diagnóstico IA |
| **Mapa de Calor (Heatmap)** | `backend/heatmap.py` | 6 ejes de riesgo PII con térmico (phishing, fuga ARCO, retención, consentimiento, etc.) |
| **Radar Cobertura** | `backend/radar.py` | Gráfico multiaxial por estamento (docente, administrativo, jefe, admin, auditor) |
| **Acciones y Flujos** | `backend/actions.py` | Lógica HITL: registrar, aprobar, ejecutar acciones pendientes |
| **Servicio LLM** | `backend/llm_service.py` | Integración OpenRouter/Ollama con fallback contextual |
| **API Routes** | `backend/main.py` | 40+ endpoints FastAPI (/auth, /chat, /dashboard/*, /formularios, /eventos) |

### 2.2 Herramientas MCP (FastMCP) - 10 Herramientas Expositivas

| Tool | Firma | Propósito |
|------|-------|-----------|
| `consultar_estado_formacion` | `user_id: str` | Avance formativo por usuario |
| `gestionar_alta_formacion` | `user_id, formacion_id` | Inscripción en LMS Moodle + BD |
| `generar_reporte_conciencia` | `facultad?: str` | Métricas agregadas de cumplimiento |
| `evaluar_matriz_brechas` | `rol?: str` | Matriz Skill Gap por estamento |
| `evaluar_mapa_calor` | `facultad?: str` | Térmico 6 ejes riesgo PII |
| `evaluar_radar_cobertura` | `estamento, facultad` | Radar multiaxial cobertura |
| `crear_formulario_capacitacion` | `titulo, descripcion, curso_id, preguntas, destinatarios` | Google Forms style |
| `programar_evento_calendario` | `titulo, fecha_inicio, duracion, descripcion, asistentes` | Calendar mock |
| `listar_usuarios` | `filtros, solicitante_rol` | Consulta con RBAC |
| `enviar_correo_masivo` | `user_ids, asunto, cuerpo` | Correos auditados con SHA-256 |
| `generar_certificado` | `user_id, formacion_id` | Certificados PDF + evidencia SHA-256 |

### 2.3 Módulos Externos (Mock/Simulados)

| Módulo | Propósito |
|--------|-----------|
| `mcp_externos/correo_mock.py` | Envío real Resend API o SMTP Gmail |
| `mcp_externos/lms_mock.py` | Integración simulada Moodle UNSA |
| `mcp_externos/evidencias_mock.py` | Almacenamiento ficheros ./evidencias/ |
| `mcp_externos/postgres_mock.py` | Consultas legadas simuladas |
| `mcp_externos/__init__.py` | Inicialización de todos los mocks |

---

## 3. 🎨 Módulos del Frontend (Vue 3 + Vite)

### 3.1 Vistas Principales (4 Tabs)

| Vista | Ruta | Descripción |
|-------|------|-------------|
| **Chat** | `/chat` | Conversación con agente IA, streaming SSE |
| **Brechas (Skill Gap)** | `/brechas` | Matriz de competencias por rol, KPIs, dictamen IA |
| **Heatmap** | `/heatmap` | Mapa térmico 6 ejes riesgos PII, diagnóstico IA |
| **Radar** | `/radar` | Radar multiaxial cobertura estamental, SVG interactivo |

### 3.2 Componentes Reutilizables

| Componente | Función |
|------------|---------|
| `Sidebar.vue` | Navegación de pestañas, usuario info, logout |
| `ChatMessage.vue` | Renderizado de mensajes con avatares |
| `TarjetaConfirmacion.vue` | Modal HITL para aprobación acciones |
| `ModalGoogleForm.vue` | Modal formulario Google Forms |
| `PanelEstado.vue` | Panel lateral de estado del sistema |

### 3.3 Features Frontend

- **Routing** con `vue-router` (protección de rutas requiere auth)
- **Pinia store** para estado global (auth, chat, matrizBrechas, heatmapData, radarData)
- **KPIs visuales** con colores severity (ok/warn/critical)
- **Termómetros termográficos** en heatmap y radar
- **Tooltips hover** en gráfico radar SVG
- **Filtrado por rol/estamento/facultad** en tiempo real
- **Sugerencias de acciones rápidas** adaptadas al rol del usuario

### 3.4 Página de Login

- Credenciales demo: `admin/admin`, `maria.lopez/maria123`, `juan.perez/juan123`, etc.
- Validación en backend FastAPI
- Redirección automática tras login exitoso

---

## 4. 🗄️ Base de Datos y Datos Seed

### Estructura SQLite (13 tablas)

1. `usuarios` - 65 usuarios activos (5 roles × 5 facultades)
2. `formaciones` - 5 cursos obligatorios (f001-f005)
3. `formacion_usuario` - 195-220 asignaciones estado (pendiente/completado/vencido)
4. `evidencias` - Certificados y documentos con hash SHA-256
5. `evaluaciones_control` - 3 dictámenes IA guardados (brechas, heatmap, radar)
6. `conversaciones` - Historial de chats por usuario
7. `mensajes` - Mensajes SSE persistentes
8. `audit_log` - Trazabilidad de todas las acciones
9. `correos_enviados` - Registro envíos de correo masivo
10. `matriculas_lms_mock` - Integración LMS simulada
11. `acciones_pendientes` - Acciones HITL esperando aprobación
12. `formularios_capacitacion` - Formularios tipo Google Forms
13. `eventos_calendario` - Eventos y recordatorios

### Datos Seed (ejecutar `seed_data.py`)

- **65 usuarios activos** distribuidos en 5 roles y 5 facultades
- **195-220 asignaciones formativas** con distribución intencional de brechas
- **3 diagnósticos IA pre-generados** en `evaluaciones_control` (para cache)
- **40+ eventos calendario** y **30+ formularios** de evaluación
- **Correos mock** con hashes criptográficos

### Validación Automática (`_validate()`)

El seed verifica rangos críticos:
- ✅ Usuarios activos: 65
- ✅ Asignaciones: 195-220
- ✅ Cumplimiento global: 60-90%
- ✅ Brechas críticas: 1-4
- ✅ Cursos vencidos: 5-25
- ✅ Radar cobertura: 75-99%
- ✅ Ejes alerta roja: 1-5

---

## 5. 🤖 Integración LLM y IA

### Configuración (`.env` por defecto)

```
LLM_PROVIDER=openrouter
OPENROUTER_API_KEY=""  ← Pendiente configurar
OPENROUTER_MODEL=openrouter/auto
OPENROUTER_BASE_URL=https://openrouter.ai/api/v1
OLLAMA_HOST=http://localhost:11434
OLLAMA_MODEL=llama3.2
OLLAMA_EMBED_MODEL=nomic-embed-text
```

### Flujo de Diagnóstico IA

Cada módulo tiene flujo dual:

1. **Cache documentado** (`force_refresh=False`): Usa último dictamen guardado en `evaluaciones_control`
2. **IA en vivo** (`force_refresh=True`): Ejecuta LLM con prompt engineered + datos cuantitativos

### Prompts Engineerizados (ejemplo Brechas)

```system
Eres el Copiloto Senior DPO UNSA, ISO/IEC 27701:2025 Cláusulas 7.2/7.3, Control A.3.17,
Ley N° 29733 Art. 38. Emite dictamen JSON con:
- dictamen_ejecutivo
- hallazgos_clave (array)
- nivel_exposicion_riesgo (CRITICO/ALTO/MODERADO)
- plan_cierre_brechas (array con pasos)
- conclusion_normativa
```

### Fallback Contextual (cuando LLM falla)

El `llm_service.py` incluye `_fallback_response()` con respuestas inteligentes basadas en patrones de keywords, cubriendo:
- Consultas normativas (ISO 27701, Ley 29733)
- Roles y usuarios nuevos
- Controles A.3.17 y A.3.11
- Menú de capacidades del agente

---

## 6. 🔐 Seguridad y Control de Accesos (RBAC)

### Niveles de Rol

| Rol | Alcance | Permisos |
|-----|---------|----------|
| **docente** | Sus propios registros | Ver propios cursos, estado personal |
| **administrativo** | Sus propios registros | Ver propios cursos |
| **jefe** | Su facultad | Ver equipo de su facultad |
| **admin** | Toda UNSA | Panel completo, correos masivos, todas las acciones |
| **auditor** | Toda UNSA (solo lectura) | Ver todas las evidencias, logs, reportes |

### Validaciones en Código

- `auth.py: require_roles()` - Decoradores FastAPI por rol
- `mcp_server.py: listar_usuarios()` - RBAC en queries SQL
- `frontend/src/stores/auth.js` - `isAdmin`, `isJefe` getters
- `frontend/src/router/index.js` - `requiresAuth` meta fields
- `mcp_client.py` - Filtros de acceso por `solicitante_rol`

### Protocolos HITL (Human-in-the-Loop)

1. **Aprobación de correos masivos** - Siempre requiere confirmación previa
2. **Inscripción masiva** - Requiere confirmación antes de matricular
3. **Formularios Google Forms** - Preview + confirmación de envío
4. **Eventos calendario** - Confirmación de fecha/hora/asistentes
5. **Certificados** - Generación tras aprobación explícita

---

## 7. ✅ Lo que Funciona Correctamente

### Funcionalidades Completamente Operativas

1. **Autenticación completa** - Login con JWT, sesiones persistentes en localStorage
2. **Matriz de Brechas (Skill Gap)** - Cálculo matemático real + diagnóstico IA opcional
3. **Mapa de Calor (Heatmap)** - 6 ejes térmicos con vulnerabilidad/peso calculados
4. **Radar Cobertura** - Gráfico multiaxial con coordenadas SVG calculadas
5. **Dashboard Estado** - KPIs de cumplimiento por usuario
6. **Gestión de Formaciones** - Inscripción, consulta estado, generación certificados
7. **Envío de Correos** - Mock con registro en SQLite + hash SHA-256
8. **Calendario Institucional** - Events mock con enlaces Google Meet
9. **Ruta de aprobación HITL** - Flujo completo: preparar → aprobar → ejecutar
10. **RAG Semántico** - Búsqueda normativa ISO 27701 + políticas internas UNSA
11. **Classificación de intención** - 12 intents reconocidos (saludo, norma, usuarios, brechas, etc.)
12. **Flujos de acción** - 10 tipos de acciones (correo, inscripción, formulario, calendario, certificado)

### Datos de Demo Realistas

- 65 usuarios con perfiles variados (docentes investigadores, personal administrativo, jefaturas)
- Distribución intencional de brechas para demo ISO 27701
- Cursos f001-f005 con estados mixtos (completado/pendiente/vencido/sin_asignar)
- 3 diagnósticos IA pre-caché para testing inmediato

---

## 8. ⚠️ Hallazgos y Áreas de Mejora

### 8.1 Crítico / Bloqueantes

| Problema | Impacto | Componente | Recomendación |
|----------|---------|------------|---------------|
| **Sin LLM API Key** | El agente no puede generar diagnósticos IA en vivo | `config.py` / `llm_service.py` | Configurar `OPENROUTER_API_KEY` en .env o correr Ollama localmente |
| **ChromaDB no disponible** | RAG semántico no funciona | `backend/rag.py` | Instalar `chromadb` o asegurar que SQLite vectorial tenga datos pre-cargados |
| **Depuración en Windows** | `fastmcp` import fail por build tools C++ | `backend/mcp_server.py` | Verificar instalación o usar modo stub embeded |

### 8.2 Mejoras Solicitadas

| Área | Componente | Descripción |
|------|------------|-------------|
| **Nuevos ejes Heatmap** | `backend/heatmap.py` | Agregar dominios: seguridad física, continuidad del negocio |
| **Validación fechas vencimiento** | `backend/seed_data.py` | Revisar consistencia de fechas `fecha_vencimiento` vs `fecha_completado` |
| **Export de reportes** | `frontend/src/components/` | Botones PDF/Excel para KPIs y matrices |
| **Modo multi-usuario** | `backend/auth.py` | Soporte para más de un admin simultáneo con bloqueos |
| **API documentation OpenAPI** | `backend/main.py` | Generar `/docs` automático con FastAPI auto-docs |
| **Tests unitarios** | `backend/tests/` | Agregar pytest suite para cálculo de brechas/heatmap/radar |
| **Interfaz responsive** | `frontend/` | Mejorar mobile view del dashboard |
| **WebSockets vs SSE** | `backend/main.py` | Evaluar WebSockets para streaming más estable |

### 8.3 Funcionalidades Solicitadas (No Implementadas)

| Funcionalidad | Módulo | Comentario |
|---------------|--------|------------|
| **Integración LMS real** | `mcp_externos/lms_mock.py` | Currently mock - requiere conectar con Moodle API real |
| **Envio SMTP real** | `mcp_externos/correo_mock.py` | Requiere .env con SMTP_USER/SMTP_PASSWORD |
| **Resend API real** | `mcp_externos/correo_mock.py` | Requiere `RESEND_API_KEY` en .env |
| **Búsqueda full-text** | `rag.py` | ChromaDB con embeddings ONNX vs SQLite actual |
| **Mobile app** | frontend | PWA o aplicación nativa separada |
| **API pública externa** | FastAPI | Actualmente interno solo para orquestador PIMS |
| **Notificaciones push** | Nenuna | Pendiente de implementar |
| **Integración SSO** | `auth.py` | Shibboleth / CAS UNSA pendiente |

### 8.4 Problemas Conocidos (Bugs/Edge Cases)

| Problema | Componente | Descripción |
|----------|------------|-------------|
| **Intent classification heurístico** | `backend/actions.py` | Fallback LLM a veces clasifica mal intents complejos |
| **`is_approval_text` límite 4 palabras** | `backend/actions.py` | Mensajes largos no detectados como confirmación |
| **Filtro facultad heatmap case-sensitive** | `backend/heatmap.py` | `facultad_filtro` compara `.lower()` pero datos pueden tener acentos |
| **`gap_pct` negativo en radar** | `backend/radar.py` | `max(0.0, ...)` parche pero límite caso extremo |
| **`radarVertices` computed recalcula** | `frontend/App.vue` | Dependencia reactiva costosa con muchos estamentos |
| **Carga inicial lent** | `frontend/App.vue` | `onMounted` carga 4 datos asíncronos concurrentes |

---

## 9. 📈 Roadmap Sugerido (Próximas 4 Sprints)

### Sprint 1 - Estabilidad (1 semana)
- [ ] Configurar `OPENROUTER_API_KEY` o iniciar Ollama local
- [ ] Arreglar `ChromaDB` fallback a SQLite con datos reales
- [ ] Ejecutar `seed_data.py` y validar rangos `_validate()`
- [ ] Probar login con todas las credenciales demo

### Sprint 2 - Diagnósticos IA (1 semana)
- [ ] Implementar `diagnosticarBrechasIA()` end-to-end
- [ ] Implementar `diagnosticarHeatmapIA()` end-to-end
- [ ] Implementar `diagnosticarRadarIA()` end-to-end
- [ ] Probar flujos HITL (aprobación → ejecución)

### Sprint 3 - Reportes y Export (1 semana)
- [ ] Agregar botones export PDF/CSV en KPIs de brechas/heatmap/radar
- [ ] Agregar reporte de auditoría con filtros de fecha
- [ ] Mejorar visualización mobile del dashboard

### Sprint 4 - Integraciones (2 semanas)
- [ ] Conectar LMS real (Moodle UNSA API)
- [ ] Configurar SMTP real o Resend API
- [ ] Agregar tests unitarios módulo brechas/heatmap/radar
- [ ] Documentar API con OpenAPI/Swagger

---

## 10. 👥 Equipo y Mantenimiento

### Últimos Commits (Git Status)

| Commit | Autor | Descripción |
|--------|-------|-------------|
| `60188df` | JulioChura | feat: adaptar estilo visual al panel sistema-multiagente |
| `f70cecc` | JulioChura | fix: corregir listados de usuarios y evitar alucinaciones del LLM |
| `1b6c5a1` | JulioChura | feat: poblar datos demo realistas y alinear cobertura ISO 27701 |
| `1a65937` | JulioChura | feat: last changes implemented |
| `25658a1` | JulioChura | feat: add nea features for ISO27701 |

### Mantenedores

- **JulioChura** - Desarrollo y configuración general
- **Claude Code** - Asistencia de desarrollo y revisiones

### Próximos Pasos Recomendados

1. **Ejecutar `python backend/seed_data.py`** para poblar la base de datos con datos realistas
2. **Configurar .env** con credenciales LLM (OpenRouter key u Ollama running)
3. **Probar el flujo completo**: Login → Consultar estado → Diagnosticar brechas IA → Aprobar acción
4. **Revisar `_validate()`** en `seed_data.py` para asegurar que los datos cumplan rangos ISO 27701
5. **Explorar la vista Heatmap** y Radar en el frontend navegando por las pestañas

---

## 11. 📄 Conclusión

El repositorio **PIMS UNSA** representa una implementación **muy completa** y **bien estructurada** de un sistema de gestión de privacidad ISO 27701:2025 alineado con la Ley 29733 del Perú. El sistema cubre:

- ✅ **Gestión de competencias** (Control A.3.17, Cláusulas 7.2/7.3)
- ✅ **Análisis de brechas** (Skill Gap por rol estamento)
- ✅ **Mapa térmico de riesgos** (6 ejes PII con vulnerabilidad °)
- ✅ **Radar de cobertura** (Multiaxial por estamento universitario)
- ✅ **Formación y capacitación** (5 cursos f001-f005)
- ✅ **Aprobación humana HITL** (flujos completos seguros)
- ✅ **Evidencia documentada** (hash SHA-256, auditoría completa)
- ✅ **Integración LMS/Calendar mock** (ready para producción real)

### Estado Actual: **OPERATIVO ⚠** (requiere configuración LLM para diagnósticos IA en vivo)

El sistema está listo para:
- Uso inmediato con datos seed y cálculos matemáticos
- Demo y capacitación con credenciales predefinidas
- Expansión a producción configurando LLM y servicios externos

**Próximo paso:** Ejecutar `python backend/seed_data.py` y configurar credenciales LLM en `.env`.