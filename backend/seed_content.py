import hashlib
import json
import uuid
from datetime import timedelta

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
    docente_emails = [user["email"] for user in active_users if user["rol"] == "docente"][:20]
    admin_emails = [user["email"] for user in active_users if user["rol"] == "administrativo"][:20]
    jefe_emails = [user["email"] for user in active_users if user["rol"] == "jefe"][:10]
    new_emails = [user["email"] for user in active_users if user["created_at"] > now - timedelta(days=30)][:10]

    forms = [
        {
            "id": "gform_demo_001",
            "titulo": "Diagnóstico de concienciación en privacidad 2026-I",
            "descripcion": "Evaluación obligatoria sobre Ley N° 29733, derechos ARCO y buenas prácticas de privacidad.",
            "curso_id": "f003",
            "preguntas": list(QUESTION_BANK),
            "destinatarios": docente_emails + admin_emails[:10],
            "estado": "activo",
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
            "created_at": now - timedelta(days=8),
        },
        {
            "id": "gform_demo_003",
            "titulo": "Simulacro de identificación de phishing",
            "descripcion": "Autoevaluación práctica para reconocer correos fraudulentos y proteger credenciales.",
            "curso_id": "f003",
            "preguntas": QUESTION_BANK[2:5] + [QUESTION_BANK[0]],
            "destinatarios": docente_emails[:10] + admin_emails[:10],
            "estado": "activo",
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
            "created_at": now - timedelta(days=2),
        },
    ]
    return forms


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
            "created_at": _fmt(start - timedelta(days=15)),
        })
    return events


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
