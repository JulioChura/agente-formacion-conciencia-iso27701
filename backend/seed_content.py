import hashlib
import json
import uuid
from datetime import datetime, timedelta

from brechas import REQUISITOS_ROL_ISO
from seed_catalog import AUDIT_ACTIONS, EVENT_SPECS, QUESTION_BANK

COURSE_META = {}
for _role_data in REQUISITOS_ROL_ISO.values():
    for _course in _role_data["cursos_obligatorios"]:
        COURSE_META[_course["id"]] = _course


def _sha(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _fmt(value):
    return value.strftime("%Y-%m-%d %H:%M:%S")


def _course_title(course_id):
    return COURSE_META[course_id]["titulo"]


def _status_summary(assignment_rows, user_id):
    rows = [row for row in assignment_rows if row["user_id"] == user_id]
    completed = [row for row in rows if row["estado"] == "completado"]
    pending = [row for row in rows if row["estado"] in ("pendiente", "en_curso")]
    expired = [row for row in rows if row["estado"] == "vencido"]
    parts = []
    if pending:
        labels = [row["formacion_id"] + " (" + _course_title(row["formacion_id"]) + ")" for row in pending]
        parts.append("pendientes: " + ", ".join(labels))
    if expired:
        labels = [row["formacion_id"] + " (" + _course_title(row["formacion_id"]) + ")" for row in expired]
        parts.append("vencidos: " + ", ".join(labels))
    if completed:
        parts.append("completados: " + str(len(completed)))
    if not parts:
        parts.append("sin asignaciones registradas")
    return "; ".join(parts)


def build_emails(users, assignment_rows, now, rnd):
    by_id = {user["id"]: user for user in users}

    def recipients_for(predicate, limit=5):
        result = []
        seen = set()
        for row in assignment_rows:
            if not predicate(row):
                continue
            user = by_id.get(row["user_id"])
            if not user or user["id"] in seen:
                continue
            seen.add(user["id"])
            result.append(user)
            if len(result) >= limit:
                break
        return result

    docentes_pending = recipients_for(
        lambda row: row["formacion_id"] == "f001"
        and row["estado"] in ("pendiente", "en_curso")
        and by_id[row["user_id"]]["rol"] == "docente"
    )
    admin_expired = recipients_for(
        lambda row: row["formacion_id"] == "f004"
        and row["estado"] == "vencido"
        and by_id[row["user_id"]]["rol"] == "administrativo"
    )
    jefes = [user for user in users if user["activo"] == 1 and user["rol"] == "jefe"][:5]
    new_hires = [user for user in users if user["activo"] == 1 and user["created_at"] > now - timedelta(days=30)][:5]
    admin_pending = recipients_for(
        lambda row: row["formacion_id"] == "f005"
        and row["estado"] in ("pendiente", "en_curso")
        and by_id[row["user_id"]]["rol"] == "administrativo"
    )
    lagging = recipients_for(
        lambda row: row["estado"] == "vencido"
        and by_id[row["user_id"]]["rol"] == "administrativo"
    )

    batches = [
        {
            "lote_id": "lote_2024_001",
            "asunto": "Lanzamiento Programa Anual de Privacidad PIMS 2024",
            "cuerpo": "Estimado/a {nombre}, iniciamos el ciclo 2024 de capacitación obligatoria bajo la Ley N° 29733 y Control A.3.17.",
            "recipients": [u for u in users if u["activo"] == 1 and u["created_at"].year <= 2024][:8],
            "sent_at": datetime(2024, 4, 15, 9, 0, 0),
        },
        {
            "lote_id": "lote_2024_002",
            "asunto": "Recordatorio anual de concienciación en protección de datos 2024",
            "cuerpo": "Estimado/a {nombre}, complete la evaluación de concienciación del ciclo 2024 en el portal PIMS UNSA.",
            "recipients": [u for u in users if u["activo"] == 1 and u["created_at"].year <= 2024][8:16],
            "sent_at": datetime(2024, 9, 18, 10, 0, 0),
        },
        {
            "lote_id": "lote_2025_001",
            "asunto": "Actualización D.S. 016-2024-JUS: Reporte de brechas 24h (2025)",
            "cuerpo": "Estimado/a {nombre}, revise la directiva de notificación en 24h y complete el curso f004 del ciclo 2025.",
            "recipients": [u for u in users if u["activo"] == 1 and u["created_at"].year <= 2025][:8],
            "sent_at": datetime(2025, 3, 18, 9, 0, 0),
        },
        {
            "lote_id": "lote_2025_002",
            "asunto": "Campaña Post-Incidente INC-2025-003: Custodia de Actas PII",
            "cuerpo": "Estimado/a {nombre}, tras las lecciones aprendidas de INC-2025-003, se habilitó el refuerzo de concienciación.",
            "recipients": [u for u in users if u["activo"] == 1 and u["created_at"].year <= 2025][8:16],
            "sent_at": datetime(2025, 8, 23, 11, 0, 0),
        },
        {
            "lote_id": "lote_2026_001",
            "asunto": "Convocatoria: Capacitación obligatoria Ley N° 29733",
            "cuerpo": "Estimado/a {nombre}, le recordamos que tiene pendiente la capacitación obligatoria sobre la Ley N° 29733. Conforme al Control A.3.17 de ISO/IEC 27701:2025, complete el curso en el LMS UNSA antes de la fecha de vencimiento.",
            "recipients": docentes_pending,
            "sent_at": now - timedelta(days=10),
        },
        {
            "lote_id": "lote_2026_002",
            "asunto": "Regularización urgente: Reporte de brechas de datos",
            "cuerpo": "Estimado/a {nombre}, su capacitación sobre reporte de brechas se encuentra vencida. Según el D.S. 016-2024-JUS y el Control A.3.11 de ISO/IEC 27701:2025, todo incidente debe notificarse en un plazo máximo de 24 horas.",
            "recipients": admin_expired,
            "sent_at": now - timedelta(days=2),
        },
        {
            "lote_id": "lote_2026_003",
            "asunto": "Invitación: Taller de phishing y concienciación en privacidad",
            "cuerpo": "Estimado/a {nombre}, la Oficina de Protección de Datos le invita al taller de prevención de phishing y custodia de información. La actividad forma parte del programa de toma de conciencia de la Cláusula 7.3 de ISO/IEC 27701:2025.",
            "recipients": new_hires,
            "sent_at": now - timedelta(days=1),
        },
        {
            "lote_id": "lote_2026_004",
            "asunto": "Inducción PIMS para jefaturas y directivos",
            "cuerpo": "Estimado/a {nombre}, le invitamos a la sesión de inducción sobre gobierno del PIMS, matriz de brechas y responsabilidades ante la auditoría de certificación. Referencia: Cláusula 7.2 de ISO/IEC 27701:2025.",
            "recipients": jefes,
            "sent_at": now - timedelta(days=5),
        },
        {
            "lote_id": "lote_2026_005",
            "asunto": "Recordatorio: Derechos ARCO y atención al titular",
            "cuerpo": "Estimado/a {nombre}, complete el módulo de derechos ARCO para fortalecer la atención de solicitudes de acceso, rectificación, cancelación y oposición. Referencia: Ley N° 29733 y Cláusula 7.2 de ISO/IEC 27701:2025.",
            "recipients": admin_pending,
            "sent_at": now - timedelta(days=3),
        },
        {
            "lote_id": "lote_2026_006",
            "asunto": "Cierre de brechas de competencia - Administración Central",
            "cuerpo": "Estimado/a {nombre}, se identificaron brechas de competencia en su unidad. Le solicitamos regularizar las capacitaciones pendientes y vencidas antes del cierre del trimestre. Referencia: Control A.3.17 y Cláusula 7.2 de ISO/IEC 27701:2025.",
            "recipients": lagging,
            "sent_at": now - timedelta(hours=2),
        },
    ]

    email_rows = []
    for batch in batches:
        recipients = batch["recipients"] or [user for user in users if user["activo"] == 1][:5]
        for user in recipients:
            sent_at = batch["sent_at"] + timedelta(minutes=rnd.randint(0, 20))
            body = batch["cuerpo"].format(nombre=user["nombre"])
            email_id = uuid.uuid5(uuid.NAMESPACE_URL, batch["lote_id"] + "|" + user["id"]).hex[:10]
            email_rows.append({
                "id": "mail_" + email_id,
                "lote_id": batch["lote_id"],
                "remitente_user_id": "admin",
                "destinatario_user_id": user["id"],
                "destinatario_email": user["email"],
                "asunto": batch["asunto"],
                "cuerpo": body,
                "enviado_at": _fmt(sent_at),
                "hash_sha256": _sha("MAIL|" + batch["lote_id"] + "|" + user["email"] + "|" + batch["asunto"] + "|" + _fmt(sent_at)),
                "periodo_anio": sent_at.year,
            })
    return email_rows


def build_conversations(users, assignment_rows, matriz, heatmap, radar, now):
    kpis = matriz["kpis"]
    critical_roles = [role for role in matriz["roles"] if role["severidad"] == "critico"]
    critical_names = ", ".join(role["nombre_rol"] for role in critical_roles) or "ninguno"
    heat_kpis = heatmap["kpis"]
    radar_kpis = radar["kpis"]
    new_hires_count = len([user for user in users if user["activo"] == 1 and user["created_at"] > now - timedelta(days=30)])

    conversations = []
    messages = []

    def add(user_id, title, days_ago, entries):
        conversation_id = "c" + uuid.uuid5(uuid.NAMESPACE_URL, "conv|" + user_id + "|" + title).hex
        start = now - timedelta(days=days_ago, hours=2)
        conversations.append({
            "id": conversation_id,
            "user_id": user_id,
            "titulo": title,
            "created_at": _fmt(start),
            "updated_at": _fmt(start + timedelta(minutes=12 * len(entries))),
        })
        for index, entry in enumerate(entries):
            messages.append({
                "conversacion_id": conversation_id,
                "rol": entry[0],
                "contenido": entry[1],
                "created_at": _fmt(start + timedelta(minutes=12 * index)),
            })

    add("admin", "Auditoría de cumplimiento PIMS 2026-I", 6, [
        ("user", "¿Cómo está el cumplimiento global del PIMS este trimestre?"),
        ("assistant", "El cumplimiento global es **" + str(kpis["cumplimiento_global_pct"]) + "%**, con una brecha promedio de **" + str(kpis["gap_promedio_pct"]) + "%**. Se identificaron **" + str(kpis["brechas_criticas_conteo"]) + " estamentos críticos**: " + critical_names + ". Hay " + str(kpis["total_cursos_vencidos"]) + " cursos vencidos y " + str(kpis["total_cursos_pendientes"]) + " pendientes."),
        ("user", "¿Qué acción priorizamos antes de la auditoría?"),
        ("assistant", "Prioriza la regularización de los cursos vencidos del personal administrativo y la asignación de inducción a los ingresantes con menos de 30 días. Todo cierre debe quedar documentado conforme a la Cláusula 7.2 de ISO/IEC 27701:2025."),
    ])
    add("admin", "Convocatoria a nuevos ingresantes", 4, [
        ("user", "Prepara una convocatoria para los nuevos ingresantes."),
        ("assistant", "He preparado una convocatoria con enfoque en la Ley N° 29733 y el Control A.3.17. El envío masivo requiere tu confirmación explícita antes de ejecutarse."),
        ("user", "¿A quiénes incluye?"),
        ("assistant", "La convocatoria cubre a los usuarios con menos de 30 días de antigüedad. Actualmente hay " + str(new_hires_count) + " ingresantes registrados con inducción pendiente."),
    ])
    add("juan.perez", "Mis cursos obligatorios pendientes", 5, [
        ("user", "¿Qué cursos me faltan completar?"),
        ("assistant", "Profesor Juan Pérez, su estado formativo es el siguiente: " + _status_summary(assignment_rows, "juan.perez") + ". Le recomiendo regularizar el curso vencido de reporte de brechas y completar los módulos pendientes antes del próximo comité de privacidad."),
        ("user", "¿Dónde puedo ver mis certificados?"),
        ("assistant", "Sus certificados vigentes están registrados en el repositorio de evidencias del PIMS. Puede solicitar la emisión o descarga desde el módulo de formación."),
    ])
    add("maria.lopez", "Cumplimiento de formación del equipo de Ingeniería", 8, [
        ("user", "¿Cómo va el cumplimiento de formación en mi facultad?"),
        ("assistant", "La facultad de Ingeniería presenta un avance heterogéneo. El estamento docente mantiene una cobertura alta, mientras que el personal administrativo requiere regularización. Puedo preparar una convocatoria focalizada y un formulario de diagnóstico."),
        ("user", "Sí, prepara la convocatoria."),
        ("assistant", "La convocatoria quedó lista para revisión. El envío se ejecutará únicamente cuando confirmes la acción en la tarjeta de aprobación humana."),
    ])
    add("ana.gomez", "Certificados de formación vigentes", 12, [
        ("user", "¿Tengo todos mis certificados de privacidad?"),
        ("assistant", "Su estado es: " + _status_summary(assignment_rows, "ana.gomez") + ". Sus certificados están registrados con evidencia y hash SHA-256 en el repositorio institucional."),
    ])
    add("carlos.ruiz", "Regularización de cursos de RRHH", 3, [
        ("user", "Necesito regularizar mi formación en protección de datos."),
        ("assistant", "Su estado actual es: " + _status_summary(assignment_rows, "carlos.ruiz") + ". Le sugiero iniciar por el curso vencido de reporte de brechas y luego completar los módulos pendientes de derechos ARCO."),
        ("user", "¿Puedo inscribirme ahora?"),
        ("assistant", "Puedo preparar la inscripción, pero la ejecución requiere tu confirmación para dejar trazabilidad en el PIMS."),
    ])
    add("elena.vargas", "Evidencias para auditoría interna", 7, [
        ("user", "¿Qué evidencias tengo disponibles para la auditoría PIMS?"),
        ("assistant", "El sistema registra certificados, matrículas LMS, dictámenes de brechas, mapa de calor y radar de cobertura. Cada dictamen cuenta con identificador de evidencia y fecha de generación."),
        ("user", "¿Los dictámenes están firmados o hasheados?"),
        ("assistant", "Los certificados y evidencias documentales se almacenan con hash SHA-256 para verificar integridad y no repudio."),
    ])
    add("nuevo1", "Inducción PIMS para nuevo personal", 2, [
        ("user", "Soy nuevo en la UNSA, ¿qué debo completar?"),
        ("assistant", "Como docente nuevo debe completar f001 (Ley N° 29733), f003 (Cultura y Concienciación) y f004 (Reporte de brechas). La inducción debe cerrarse dentro de los primeros 30 días, conforme al Control A.3.17 de ISO/IEC 27701:2025."),
        ("user", "Todavía no me aparece ninguna asignación."),
        ("assistant", "Su cuenta aún no registra asignaciones formativas. Puedo tramitar el alta en el LMS UNSA y programar la inducción cuando confirme la acción."),
    ])
    add("admin", "Diagnóstico de brechas por estamento", 1, [
        ("user", "Muéstrame el diagnóstico de brechas por estamento."),
        ("assistant", "El índice global de sensibilización es **" + str(heat_kpis["indice_global_sensibilizacion"]) + "/100** y la vulnerabilidad promedio es **" + str(heat_kpis["vulnerabilidad_promedio_pct"]) + "%**. La zona térmica crítica es **" + str(heat_kpis["zona_termica_critica"]) + "**. En cobertura formativa, el radar registra **" + str(radar_kpis["cobertura_global_pct"]) + "%** de cobertura ponderada y **" + str(radar_kpis["eficacia_global_pct"]) + "%** de eficacia."),
        ("user", "¿Qué estamento está más rezagado?"),
        ("assistant", "El estamento rezagado es **" + str(radar_kpis["estamento_rezagado"]) + "**. Recomiendo un plan de nivelación con convocatoria focalizada, micro-learning y seguimiento semanal."),
    ])
    add("maria.lopez", "Programación de taller de phishing", 2, [
        ("user", "Agenda un taller de phishing para la facultad de Ingeniería."),
        ("assistant", "Puedo programar el evento en el calendario institucional con enlace de videoconferencia y recordatorio automático. La acción quedará pendiente de tu confirmación."),
        ("user", "¿Incluye a todo el personal?"),
        ("assistant", "Sí, puedo incluir al personal docente y administrativo de la facultad. La lista definitiva se mostrará en la vista previa antes del envío."),
    ])

    return conversations, messages


def build_forms(users, now):
    active_users = [user for user in users if user["activo"] == 1]
    trace_doc_emails = [
        "docente.camana@unsa.edu.pe",
        "churajulio68@gmail.com",
        "docente.pedregal@unsa.edu.pe",
    ]
    trace_adm_emails = [
        "cas.mollendo@unsa.edu.pe",
        "cas.camana@unsa.edu.pe",
        "cas.central@unsa.edu.pe",
    ]
    docente_emails = list(dict.fromkeys(
        trace_doc_emails + [user["email"] for user in active_users if user["rol"] == "docente"]
    ))[:20]
    admin_emails = list(dict.fromkeys(
        trace_adm_emails + [user["email"] for user in active_users if user["rol"] == "administrativo"]
    ))[:20]
    jefe_emails = list(dict.fromkeys(
        ["jchuraaca@unsa.edu.pe", "jefe.mollendo@unsa.edu.pe"] + [user["email"] for user in active_users if user["rol"] == "jefe"]
    ))[:10]
    new_emails = [user["email"] for user in active_users if user["created_at"] > now - timedelta(days=30)][:10]

    forms = [
        # --- CICLO 2024 (Histórico cerrado) ---
        {
            "id": "gform_2024_001",
            "titulo": "Diagnóstico Inicial de Privacidad PIMS 2024",
            "descripcion": "Evaluación línea base sobre Ley N° 29733 y confidencialidad académica (Ciclo 2024).",
            "curso_id": "f001",
            "preguntas": QUESTION_BANK[:4],
            "destinatarios": docente_emails[:15] + admin_emails[:10],
            "estado": "cerrado",
            "puntaje_minimo": 70.0,
            "incidente_origen_id": None,
            "periodo_anio": 2024,
            "created_at": datetime(2024, 5, 14, 10, 0, 0),
        },
        {
            "id": "gform_2024_002",
            "titulo": "Evaluación de Phishing y Custodia de Datos 2024",
            "descripcion": "Cuestionario anual de concienciación en seguridad y privacidad (Ciclo 2024).",
            "curso_id": "f003",
            "preguntas": QUESTION_BANK[1:5],
            "destinatarios": docente_emails[:12] + admin_emails[:12],
            "estado": "cerrado",
            "puntaje_minimo": 70.0,
            "incidente_origen_id": None,
            "periodo_anio": 2024,
            "created_at": datetime(2024, 9, 20, 11, 0, 0),
        },
        # --- CICLO 2025 (Histórico cerrado) ---
        {
            "id": "gform_2025_001",
            "titulo": "Evaluación Anual Ley N° 29733 e ISO 27701 (2025)",
            "descripcion": "Verificación anual de competencias en protección de datos personales (Ciclo 2025).",
            "curso_id": "f001",
            "preguntas": list(QUESTION_BANK),
            "destinatarios": docente_emails[:18] + admin_emails[:14],
            "estado": "cerrado",
            "puntaje_minimo": 70.0,
            "incidente_origen_id": None,
            "periodo_anio": 2025,
            "created_at": datetime(2025, 4, 18, 9, 30, 0),
        },
        {
            "id": "gform_2025_002",
            "titulo": "Simulacro de Phishing y Fuga en Investigación 2025",
            "descripcion": "Evaluación post-incidente sobre resguardo de actas y archivos con PII (INC-2025-003).",
            "curso_id": "f003",
            "preguntas": QUESTION_BANK[2:5] + [QUESTION_BANK[0]],
            "destinatarios": docente_emails[:16] + admin_emails[:10],
            "estado": "cerrado",
            "puntaje_minimo": 70.0,
            "incidente_origen_id": "INC-2025-003",
            "periodo_anio": 2025,
            "created_at": datetime(2025, 8, 22, 15, 0, 0),
        },
        {
            "id": "gform_2025_003",
            "titulo": "Evaluación de Derechos ARCO 2025 - Ventanilla",
            "descripcion": "Validación de plazos de atención ARCO conforme al D.S. 003-2013-JUS.",
            "curso_id": "f005",
            "preguntas": [QUESTION_BANK[1], QUESTION_BANK[3], QUESTION_BANK[4]],
            "destinatarios": admin_emails[:15],
            "estado": "cerrado",
            "puntaje_minimo": 70.0,
            "incidente_origen_id": None,
            "periodo_anio": 2025,
            "created_at": datetime(2025, 11, 5, 10, 0, 0),
        },
        # --- CICLO 2026 (Operación actual) ---
        {
            "id": "gform_demo_001",
            "titulo": "Diagnóstico de concienciación en privacidad 2026-I",
            "descripcion": "Evaluación obligatoria sobre Ley N° 29733, derechos ARCO y buenas prácticas de privacidad.",
            "curso_id": "f003",
            "preguntas": list(QUESTION_BANK),
            "destinatarios": docente_emails + admin_emails[:10],
            "estado": "activo",
            "puntaje_minimo": 70.0,
            "incidente_origen_id": None,
            "periodo_anio": 2026,
            "created_at": now - timedelta(days=12),
        },
        {
            "id": "gform_demo_002",
            "titulo": "Evaluación Ley N° 29733 - Nuevos ingresantes",
            "descripcion": "Diagnóstico de entrada para personal con menos de 30 días de antigüedad.",
            "curso_id": "f001",
            "preguntas": QUESTION_BANK[:4],
            "destinatarios": new_emails,
            "estado": "activo",
            "puntaje_minimo": 70.0,
            "incidente_origen_id": None,
            "periodo_anio": 2026,
            "created_at": now - timedelta(days=8),
        },
        {
            "id": "gform_demo_003",
            "titulo": "Simulacro de identificación de phishing y reporte 24h",
            "descripcion": "Autoevaluación práctica para reconocer correos fraudulentos y activar el reporte de brechas en 24h (INC-2026-008).",
            "curso_id": "f004",
            "preguntas": QUESTION_BANK[2:5] + [QUESTION_BANK[0]],
            "destinatarios": docente_emails[:10] + admin_emails[:10],
            "estado": "activo",
            "puntaje_minimo": 70.0,
            "incidente_origen_id": "INC-2026-008",
            "periodo_anio": 2026,
            "created_at": now - timedelta(days=5),
        },
        {
            "id": "gform_demo_004",
            "titulo": "Evaluación de derechos ARCO - Mesa de partes",
            "descripcion": "Cuestionario de cierre para personal administrativo de atención al titular.",
            "curso_id": "f005",
            "preguntas": [QUESTION_BANK[1], QUESTION_BANK[3], QUESTION_BANK[4]],
            "destinatarios": admin_emails,
            "estado": "cerrado",
            "puntaje_minimo": 70.0,
            "incidente_origen_id": None,
            "periodo_anio": 2026,
            "created_at": now - timedelta(days=25),
        },
        {
            "id": "gform_demo_005",
            "titulo": "Autoevaluación ISO 27701:2025 - Jefaturas",
            "descripcion": "Diagnóstico de competencias de gobierno y supervisión del PIMS.",
            "curso_id": "f002",
            "preguntas": QUESTION_BANK[:5],
            "destinatarios": jefe_emails,
            "estado": "borrador",
            "puntaje_minimo": 70.0,
            "incidente_origen_id": None,
            "periodo_anio": 2026,
            "created_at": now - timedelta(days=2),
        },
    ]
    return forms


def build_form_invitations_and_responses(forms, users, rnd):
    """Genera invitaciones con token único y respuestas nominales coherentes para 2024, 2025 y 2026."""
    by_email = {u["email"]: u for u in users}
    invitations = []
    responses = []

    for form in forms:
        form_id = form["id"]
        anio = form.get("periodo_anio", 2026)
        preguntas = form["preguntas"]
        min_score = form.get("puntaje_minimo", 70.0)
        created_at = form["created_at"]

        # En 2024 la participación fue parcial (~70%), en 2025 (~82%), en 2026 activos (~55%)
        pass_target = 0.62 if anio == 2024 else (0.76 if anio == 2025 else 0.82)
        response_rate = 0.72 if anio == 2024 else (0.85 if anio == 2025 else (0.55 if form["estado"] == "activo" else 0.85))
        if form["estado"] == "borrador":
            response_rate = 0.0

        for idx, email in enumerate(form["destinatarios"]):
            user = by_email.get(email)
            if not user:
                continue

            token = uuid.uuid5(uuid.NAMESPACE_URL, f"tok|{form_id}|{user['id']}").hex[:20]
            inv_id = "inv_" + uuid.uuid5(uuid.NAMESPACE_URL, f"inv|{form_id}|{user['id']}").hex[:10]

            # Mantener pendientes a usuarios clave de demo en 2026 para poder probar en vivo
            keep_pending_2026 = (
                anio == 2026
                and form["estado"] == "activo"
                and user["id"] in (
                    "juan.perez", "carlos.ruiz", "nuevo1", "nuevo3", "admin",
                    "juliochura68", "churajulio68",
                    "usuario.docente.camana", "usuario.cas.mollendo", "usuario.cas.camana",
                )
            )
            should_respond = (not keep_pending_2026) and (rnd.random() < response_rate)

            if not should_respond:
                invitations.append({
                    "id": inv_id,
                    "form_id": form_id,
                    "user_id": user["id"],
                    "email_destino": email,
                    "token_acceso": token,
                    "estado": "pendiente",
                    "enviado_at": _fmt(created_at),
                    "respondido_at": None,
                })
                continue

            submitted_dt = created_at + timedelta(days=rnd.randint(1, 5), hours=rnd.randint(1, 8))
            will_pass = rnd.random() < pass_target
            gradables = [q for q in preguntas if q.get("tipo") == "opcion_multiple" and q.get("respuesta_correcta")]
            escalas = [q for q in preguntas if q.get("tipo") == "escala"]

            detalle_resp = []
            correctas = 0
            grad_idx = 0
            for q in preguntas:
                if q.get("tipo") == "opcion_multiple":
                    correcta = q.get("respuesta_correcta", "")
                    if will_pass:
                        # Permite a lo sumo 1 fallo cuando hay >= 4 preguntas evaluables para superar 70%
                        allow_miss = (len(gradables) >= 4 and grad_idx == len(gradables) - 1 and rnd.random() < 0.25)
                        elegida = next((o for o in q.get("opciones", []) if o != correcta), correcta) if allow_miss else correcta
                    else:
                        elegida = correcta if (grad_idx == 0 and rnd.random() < 0.4) else next((o for o in q.get("opciones", []) if o != correcta), correcta)
                    grad_idx += 1
                    ok = elegida == correcta
                    if ok:
                        correctas += 1
                    detalle_resp.append({
                        "pregunta_id": q["id"],
                        "pregunta": q["pregunta"],
                        "tipo": "opcion_multiple",
                        "respuesta_usuario": elegida,
                        "es_correcta": ok,
                    })
                elif q.get("tipo") == "escala":
                    val = rnd.randint(3, 5) if will_pass else rnd.randint(1, 3)
                    detalle_resp.append({
                        "pregunta_id": q["id"],
                        "pregunta": q["pregunta"],
                        "tipo": "escala",
                        "respuesta_usuario": val,
                        "es_correcta": None,
                    })

            puntaje = round((correctas / len(gradables) * 100.0), 1) if gradables else 100.0
            escala_vals = [d["respuesta_usuario"] for d in detalle_resp if d["tipo"] == "escala"]
            percepcion = round(sum(escala_vals) / len(escala_vals), 2) if escala_vals else None
            aprobado = 1 if puntaje >= min_score else 0
            submitted_str = _fmt(submitted_dt)
            resp_id = "resp_" + uuid.uuid5(uuid.NAMESPACE_URL, f"resp|{form_id}|{user['id']}").hex[:10]

            fase_post = "pre" if form_id in ("gform_2024_001", "gform_demo_002") else "post"
            invitations.append({
                "id": inv_id,
                "form_id": form_id,
                "user_id": user["id"],
                "email_destino": email,
                "token_acceso": token,
                "estado": "respondido",
                "enviado_at": _fmt(created_at),
                "respondido_at": submitted_str,
            })
            # Registrar diagnóstico Pre-capacitación histórico pareado para evidenciar mejora Pre -> Post
            if fase_post == "post":
                pre_score = round(34.0 + rnd.randint(0, 22) + (6.0 if anio == 2026 else (3.0 if anio == 2025 else 0.0)), 1)
                pre_dt = created_at - timedelta(days=rnd.randint(14, 30))
                pre_str = _fmt(pre_dt)
                pre_perc = round(min(3.4, 1.8 + rnd.random() * 1.3), 2)
                responses.append({
                    "id": "resp_pre_" + uuid.uuid5(uuid.NAMESPACE_URL, f"resp_pre|{form_id}|{user['id']}").hex[:10],
                    "form_id": form_id,
                    "user_id": user["id"],
                    "invitacion_id": inv_id,
                    "respuestas_json": json.dumps(
                        [{"pregunta_id": "pre_diag", "pregunta": "Diagnóstico base Pre-capacitación", "tipo": "diagnostico", "respuesta_usuario": f"{pre_score}%", "es_correcta": False}],
                        ensure_ascii=False,
                    ),
                    "puntaje_obtenido": pre_score,
                    "puntaje_minimo": min_score,
                    "aprobado": 0,
                    "indice_percepcion": pre_perc,
                    "fase_evaluacion": "pre",
                    "periodo_anio": anio,
                    "hash_sha256": _sha(f"PRE|{form_id}|{user['id']}|{pre_score}|{pre_str}"),
                    "submitted_at": pre_str,
                })
            responses.append({
                "id": resp_id,
                "form_id": form_id,
                "user_id": user["id"],
                "invitacion_id": inv_id,
                "respuestas_json": json.dumps(detalle_resp, ensure_ascii=False),
                "puntaje_obtenido": puntaje,
                "puntaje_minimo": min_score,
                "aprobado": aprobado,
                "indice_percepcion": percepcion,
                "fase_evaluacion": fase_post,
                "periodo_anio": anio,
                "hash_sha256": _sha(f"RESP|{form_id}|{user['id']}|{puntaje}|{submitted_str}"),
                "submitted_at": submitted_str,
            })

    return invitations, responses


def build_events(users, now):
    active_users = [user for user in users if user["activo"] == 1]
    all_emails = [user["email"] for user in active_users]
    docente_emails = [user["email"] for user in active_users if user["rol"] == "docente"]
    admin_emails = [user["email"] for user in active_users if user["rol"] == "administrativo"]
    jefe_emails = [user["email"] for user in active_users if user["rol"] == "jefe"]
    groups = {
        "todos": all_emails,
        "docentes_admin": docente_emails + admin_emails,
        "jefes": jefe_emails + ["admin@unsa.edu.pe"],
        "administrativos": admin_emails,
    }

    events = []
    # Eventos históricos 2024 y 2025 para el Cronograma Anual del Plan #09
    historical_specs = [
        ("cal_2024_001", "Lanzamiento PIMS UNSA y Ley 29733 (Ciclo 2024)", datetime(2024, 4, 16, 10, 0, 0), 90, "Jornada inaugural de concienciación en protección de datos personales.", "todos", "Auditorio Físico UNSA", 2024),
        ("cal_2024_002", "Taller de Confidencialidad y Custodia de Actas 2024", datetime(2024, 7, 18, 11, 0, 0), 60, "Buenas prácticas para docentes y secretarías académicas.", "docentes_admin", "Google Meet UNSA", 2024),
        ("cal_2024_003", "Revisión Anual de Competencias PIMS 2024", datetime(2024, 11, 12, 15, 0, 0), 90, "Balance de cumplimiento formativo 2024 con jefaturas.", "jefes", "Sala de Consejo - Rectorado", 2024),
        ("cal_2025_001", "Actualización Normativa D.S. 016-2024-JUS (2025)", datetime(2025, 3, 20, 10, 0, 0), 75, "Capacitación sobre el nuevo reglamento y reporte en 24 horas.", "todos", "Google Meet UNSA", 2025),
        ("cal_2025_002", "Taller de Derechos ARCO para Ventanilla 2025", datetime(2025, 6, 12, 9, 30, 0), 60, "Procedimiento de atención de solicitudes ARCO en Mesa de Partes.", "administrativos", "Auditorio Físico UNSA", 2025),
        ("cal_2025_003", "Taller Correctivo Post-Incidente INC-2025-003", datetime(2025, 8, 25, 16, 0, 0), 60, "Contención de fugas de PII en archivos compartidos y cifrado.", "docentes_admin", "Google Meet UNSA", 2025),
        ("cal_2025_004", "Comité Anual de Concientización 2025", datetime(2025, 11, 18, 10, 0, 0), 90, "Cierre anual de indicadores y preparación de auditoría 2026.", "jefes", "Sala de Consejo - Rectorado", 2025),
    ]
    for ev_id, title, start_dt, duration, desc, group, location, anio in historical_specs:
        attendees = sorted(set(groups.get(group, all_emails)))
        link = "https://meet.google.com/unsa-" + uuid.uuid5(uuid.NAMESPACE_URL, ev_id).hex[:3] + "-" + uuid.uuid5(uuid.NAMESPACE_URL, title).hex[:3]
        events.append({
            "id": ev_id,
            "titulo": title,
            "fecha_inicio": start_dt.isoformat(timespec="seconds"),
            "duracion_minutos": duration,
            "descripcion": desc,
            "asistentes_json": json.dumps(attendees, ensure_ascii=False),
            "ubicacion": location,
            "enlace_reunion": link,
            "estado": "realizado",
            "periodo_anio": anio,
            "created_at": _fmt(start_dt - timedelta(days=12)),
        })

    for index, spec in enumerate(EVENT_SPECS):
        title, days_offset, duration, description, group, location = spec
        start = (now + timedelta(days=days_offset)).replace(hour=10 + (index % 4), minute=0, second=0, microsecond=0)
        attendee_key = "jefes" if group == "todos" and index == 4 else group
        attendees = sorted(set(groups.get(attendee_key, all_emails)))
        link = "https://meet.google.com/unsa-" + uuid.uuid5(uuid.NAMESPACE_URL, title).hex[:3] + "-" + uuid.uuid5(uuid.NAMESPACE_URL, description).hex[:3]
        events.append({
            "id": "cal_demo_" + str(index + 1).zfill(3),
            "titulo": title,
            "fecha_inicio": start.isoformat(timespec="seconds"),
            "duracion_minutos": duration,
            "descripcion": description,
            "asistentes_json": json.dumps(attendees, ensure_ascii=False),
            "ubicacion": location,
            "enlace_reunion": link,
            "estado": "realizado" if days_offset < 0 else "programado",
            "periodo_anio": start.year,
            "created_at": _fmt(start - timedelta(days=15)),
        })
    return events


def build_event_attendances(events, users, rnd):
    """Genera registros nominales de asistencia para eventos realizados y convocatorias para próximos."""
    by_email = {u["email"]: u for u in users}
    rows = []
    for ev in events:
        asistentes = json.loads(ev["asistentes_json"])
        is_done = ev["estado"] == "realizado"
        for email in asistentes[:20]:
            user = by_email.get(email)
            if not user:
                continue
            att_id = "att_" + uuid.uuid5(uuid.NAMESPACE_URL, f"att|{ev['id']}|{user['id']}").hex[:10]
            token = uuid.uuid5(uuid.NAMESPACE_URL, f"evtok|{ev['id']}|{user['id']}").hex[:20]
            if is_done:
                attended = rnd.random() < 0.80
                estado = "asistio" if attended else "ausente"
                conf_at = ev["fecha_inicio"] if attended else None
                h = _sha(f"ATT|{ev['id']}|{user['id']}|{estado}") if attended else None
            else:
                estado = "convocado"
                conf_at = None
                h = None
            rows.append({
                "id": att_id,
                "evento_id": ev["id"],
                "user_id": user["id"],
                "email_asistente": email,
                "token_acceso": token,
                "estado": estado,
                "confirmado_at": conf_at,
                "hash_sha256": h,
            })
    return rows


def build_campaigns(now):
    """Campañas de integración inter-agente históricas (2025) y vigentes (2026)."""
    return [
        {
            "id": "camp_inc_2025_003",
            "trace_id": "flow_inc_2025_003",
            "origen_agente": "G8_incidentes_brechas",
            "tipo_evento": "incidente_lecciones_aprendidas",
            "referencia_id": "INC-2025-003",
            "periodo_anio": 2025,
            "severidad": "ALTA",
            "riesgo_escala_iso": 4,
            "controles_iso_json": json.dumps(["A.3.17", "A.3.11"]),
            "estamentos_json": json.dumps(["docente", "administrativo"]),
            "lecciones_aprendidas": "Exposición temporal de actas académicas con PII en carpeta compartida sin restricción de acceso.",
            "plan_capacitacion_json": json.dumps([
                {"orden": 1, "curso_id": "f003", "titulo": "Cultura y Concienciación en Privacidad de Datos", "audiencia": "Docentes y Administrativos", "control_iso": "A.3.17"},
                {"orden": 2, "curso_id": "f001", "titulo": "Protección de Datos Personales - Ley 29733", "audiencia": "Docentes", "control_iso": "A.3.17"},
                {"orden": 3, "curso_id": "f004", "titulo": "Cómo reportar una brecha de datos", "audiencia": "Todo el personal", "control_iso": "A.3.11"},
            ], ensure_ascii=False),
            "diagnostico_brecha_json": json.dumps({"gap_previo_pct": 38.4, "gap_cierre_pct": 21.0}, ensure_ascii=False),
            "formulario_id": "gform_2025_002",
            "evaluacion_control_id": "eval_brechas_2025",
            "estado": "cerrada",
            "created_at": "2025-08-22 15:05:00",
        },
        {
            "id": "camp_inc_2026_008",
            "trace_id": "flow_inc_2026_008",
            "origen_agente": "G8_incidentes_brechas",
            "tipo_evento": "incidente_lecciones_aprendidas",
            "referencia_id": "INC-2026-008",
            "periodo_anio": 2026,
            "severidad": "ALTA",
            "riesgo_escala_iso": 4,
            "controles_iso_json": json.dumps(["A.3.11", "A.3.17"]),
            "estamentos_json": json.dumps(["administrativo", "docente"]),
            "lecciones_aprendidas": "Demora superior a 24 horas en notificar al DPO el extravío de equipo portátil con nóminas de alumnos.",
            "plan_capacitacion_json": json.dumps([
                {"orden": 1, "curso_id": "f004", "titulo": "Cómo reportar una brecha de datos (D.S. 016-2024-JUS 24h)", "audiencia": "Personal Administrativo y Docentes", "control_iso": "A.3.11"},
                {"orden": 2, "curso_id": "f003", "titulo": "Cultura y Concienciación en Privacidad de Datos", "audiencia": "Comunidad UNSA", "control_iso": "A.3.17"},
                {"orden": 3, "curso_id": "f005", "titulo": "Derechos de los titulares de datos", "audiencia": "Personal Administrativo", "control_iso": "A.3.17"},
            ], ensure_ascii=False),
            "diagnostico_brecha_json": json.dumps({"gap_previo_pct": 28.0, "meta_cierre_pct": 85.0}, ensure_ascii=False),
            "formulario_id": "gform_demo_003",
            "evaluacion_control_id": "eval_brechas_demo",
            "estado": "en_ejecucion",
            "created_at": _fmt(now - timedelta(days=5)),
        },
    ]


def build_diagnoses(matriz, heatmap, radar):
    matrix_kpis = matriz["kpis"]
    heat_kpis = heatmap["kpis"]
    radar_kpis = radar["kpis"]
    critical_roles = [role for role in matriz["roles"] if role["severidad"] == "critico"]

    brechas_diag = {
        "dictamen_ejecutivo": "La UNSA registra un cumplimiento global de " + str(matrix_kpis["cumplimiento_global_pct"]) + "% frente a la meta de " + str(matrix_kpis["meta_institucional_pct"]) + "% de la Cláusula 7.2 de ISO/IEC 27701:2025. La brecha promedio es " + str(matrix_kpis["gap_promedio_pct"]) + "%, con " + str(matrix_kpis["total_cursos_vencidos"]) + " cursos vencidos y " + str(matrix_kpis["total_cursos_sin_asignar"]) + " exigencias sin asignar.",
        "hallazgos_clave": [
            "Se identificaron " + str(matrix_kpis["brechas_criticas_conteo"]) + " estamentos en severidad crítica: " + ", ".join(role["nombre_rol"] for role in critical_roles),
            "El personal administrativo concentra cursos vencidos y requiere regularización inmediata.",
            "Los ingresantes con menos de 30 días aún no completan la inducción obligatoria del Control A.3.17.",
        ],
        "nivel_exposicion_riesgo": "ALTO" if matrix_kpis["gap_promedio_pct"] > 20 else "MODERADO",
        "plan_cierre_brechas": [
            {"paso": 1, "accion": "Regularizar los cursos vencidos del personal administrativo y notificar por correo masivo con aprobación humana.", "estamento_objetivo": "Personal Administrativo", "prioridad": "Inmediata", "control_iso": "A.3.17 y A.3.11"},
            {"paso": 2, "accion": "Asignar la inducción PIMS a todos los ingresantes con menos de 30 días y verificar el cierre en el LMS.", "estamento_objetivo": "Nuevos ingresantes", "prioridad": "Alta", "control_iso": "A.3.17"},
            {"paso": 3, "accion": "Emitir un reporte trimestral de competencias y conservar los certificados como evidencia documentada.", "estamento_objetivo": "Jefaturas y DPO", "prioridad": "Media", "control_iso": "Cláusula 7.2"},
        ],
        "conclusion_normativa": "El cierre de brechas debe completarse antes de la auditoría de certificación PIMS. La evidencia de competencia debe conservarse conforme a la Cláusula 7.2 y al Control A.3.17 de ISO/IEC 27701:2025.",
    }

    heatmap_diag = {
        "diagnostico_termografico": "El mapa de calor registra un índice global de sensibilización de " + str(heat_kpis["indice_global_sensibilizacion"]) + "/100 y una vulnerabilidad promedio de " + str(heat_kpis["vulnerabilidad_promedio_pct"]) + "%. La zona térmica crítica es " + str(heat_kpis["zona_termica_critica"]) + ", con " + str(heat_kpis["ejes_en_alerta_roja"]) + " de 6 ejes en alerta roja.",
        "foco_critico_principal": "El eje " + str(heat_kpis["zona_termica_critica"]) + " concentra la mayor exposición debido a cursos vencidos, personal nuevo sin inducción y baja asimilación del protocolo de reporte de incidentes.",
        "vulnerabilidades_destacadas": [
            "Personal administrativo con cursos vencidos de reporte de brechas en 24 horas.",
            "Ingresantes sin asignaciones formativas ni inducción PIMS.",
            "Baja sensibilización frente a phishing y manejo seguro de credenciales institucionales.",
        ],
        "medidas_preventivas": [
            {"accion": "Ejecutar un simulacro controlado de phishing y medir la tasa de reporte.", "eje_afectado": "Ingeniería Social y Phishing Institucional", "prioridad": "Inmediata", "metodo": "Simulacro"},
            {"accion": "Convocar a regularización del curso f004 sobre reporte de brechas.", "eje_afectado": "Respuesta Tardía y Reporte de Brechas en 24h", "prioridad": "Inmediata", "metodo": "Notificación"},
            {"accion": "Taller práctico de derechos ARCO para mesa de partes y atención al titular.", "eje_afectado": "Vulnerabilidad en Trámite de Derechos ARCO", "prioridad": "Alta", "metodo": "Taller"},
        ],
        "dictamen_anpd": "Conforme al D.S. N° 016-2024-JUS, la falta de notificación oportuna de una brecha puede generar sanciones graves de la Autoridad Nacional de Protección de Datos Personales.",
    }

    radar_diag = {
        "diagnostico_cobertura": "El radar de cobertura registra " + str(radar_kpis["cobertura_global_pct"]) + "% de cobertura ponderada y " + str(radar_kpis["eficacia_global_pct"]) + "% de eficacia formativa. El estamento líder es " + str(radar_kpis["estamento_lider"]) + " y el estamento rezagado es " + str(radar_kpis["estamento_rezagado"]) + ", con una brecha global de " + str(radar_kpis["brecha_global_pct"]) + "%.",
        "estamento_critico_prioritario": radar_kpis["estamento_rezagado"],
        "plan_nivelacion_estamental": [
            {"estamento": "Personal Administrativo y Ventanilla", "accion": "Convocatoria focalizada y micro-learning sobre derechos ARCO y reporte de brechas.", "plazo_dias": 15, "prioridad": "Inmediata", "canal": "LMS UNSA"},
            {"estamento": "Docencia e Investigación", "accion": "Regularización de cursos pendientes y recordatorio individual con seguimiento semanal.", "plazo_dias": 20, "prioridad": "Alta", "canal": "Google Forms / Micro-learning"},
            {"estamento": "Jefaturas y Direcciones de Unidad", "accion": "Sesión de refuerzo sobre supervisión de competencias y evidencias PIMS.", "plazo_dias": 30, "prioridad": "Media", "canal": "Webinar Presencial"},
        ],
        "conclusiones_auditoria": [
            "La cobertura debe sostenerse por encima de la meta institucional del 90% para evitar una no conformidad mayor.",
            "El estamento administrativo requiere un plan de nivelación documentado y seguimiento quincenal.",
            "Las evidencias de capacitación deben conservarse con trazabilidad y hash para la auditoría PIMS.",
        ],
    }

    return brechas_diag, heatmap_diag, radar_diag


def build_audit(users, now):
    active_users = [user for user in users if user["activo"] == 1]
    rows = []
    for index in range(80):
        action, detail = AUDIT_ACTIONS[index % len(AUDIT_ACTIONS)]
        actor = "admin" if index % 3 == 0 else active_users[index % len(active_users)]["id"]
        if index < 6:
            timestamp = now - timedelta(hours=index, minutes=index * 7)
        else:
            timestamp = now - timedelta(days=(index % 45) + 1, hours=(index * 3) % 24, minutes=(index * 11) % 60)
        rows.append((actor, action, json.dumps(detail, ensure_ascii=False), _fmt(timestamp)))
    return rows
