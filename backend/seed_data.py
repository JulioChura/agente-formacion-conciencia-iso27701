import hashlib
import json
import random
import unicodedata
import uuid
from datetime import datetime, timedelta

from auth import hash_password
from brechas import REQUISITOS_ROL_ISO, calcular_matriz_brechas
from db import get_db_connection, init_schema
from heatmap import calcular_mapa_calor
from radar import calcular_radar_cobertura
from seed_catalog import (
    COURSE_IDS,
    DEMO_PASSWORD,
    EXISTING_USERS,
    FACULTY_DEPARTMENTS,
    FIRST_NAMES,
    LAST_NAMES,
    ROLE_QUOTAS,
    SEED,
    UNASSIGNED_BASE,
)
from seed_content import (
    build_audit,
    build_conversations,
    build_diagnoses,
    build_emails,
    build_events,
    build_forms,
)

COURSE_META = {}
for _role_data in REQUISITOS_ROL_ISO.values():
    for _course in _role_data["cursos_obligatorios"]:
        COURSE_META[_course["id"]] = _course


def _fmt(value):
    return value.strftime("%Y-%m-%d %H:%M:%S")


def _day(value):
    return value.strftime("%Y-%m-%d")


def _sha(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _normalize(text):
    return (
        unicodedata.normalize("NFKD", text)
        .encode("ascii", "ignore")
        .decode("ascii")
        .lower()
    )


def _identity(rnd, used_ids):
    for _ in range(5000):
        first = rnd.choice(FIRST_NAMES)
        last1 = rnd.choice(LAST_NAMES)
        last2 = rnd.choice(LAST_NAMES)
        full_name = first + " " + last1 + " " + last2
        user_id = _normalize(first) + "." + _normalize(last1) + "." + _normalize(last2)
        if user_id not in used_ids:
            used_ids.add(user_id)
            return user_id, full_name
    raise RuntimeError("No se pudo generar una identidad única")


def _department(rnd, faculty, role):
    if role == "auditor":
        return rnd.choice(FACULTY_DEPARTMENTS["Control Interno"])
    if role == "admin" and faculty == "Rectorado":
        return rnd.choice(FACULTY_DEPARTMENTS["Rectorado"])
    return rnd.choice(FACULTY_DEPARTMENTS.get(faculty, FACULTY_DEPARTMENTS["Rectorado"]))


def _hash_cached(password, cache):
    if password not in cache:
        cache[password] = hash_password(password)
    return cache[password]


def build_users(rnd, now):
    used_ids = {item[0] for item in EXISTING_USERS}
    password_cache = {}
    users = []
    unassigned = set(UNASSIGNED_BASE)

    for user_id, email, password, name, role, faculty, department, active, days_ago in EXISTING_USERS:
        users.append({
            "id": user_id,
            "email": email,
            "password_hash": _hash_cached(password, password_cache),
            "nombre": name,
            "rol": role,
            "facultad": faculty,
            "departamento": department,
            "activo": active,
            "created_at": now - timedelta(days=days_ago),
            "generated": False,
        })

    def add_generated(role, faculty, active=1):
        user_id, full_name = _identity(rnd, used_ids)
        users.append({
            "id": user_id,
            "email": user_id + "@unsa.edu.pe",
            "password_hash": _hash_cached(DEMO_PASSWORD, password_cache),
            "nombre": full_name,
            "rol": role,
            "facultad": faculty,
            "departamento": _department(rnd, faculty, role),
            "activo": active,
            "created_at": now - timedelta(days=rnd.randint(360, 900)),
            "generated": True,
        })

    for faculty, roles in ROLE_QUOTAS.items():
        for role, target in roles.items():
            current = sum(
                1 for user in users
                if user["activo"] == 1 and user["facultad"] == faculty and user["rol"] == role
            )
            for _ in range(max(0, target - current)):
                add_generated(role, faculty)

    for role, faculty in [
        ("docente", "Ingeniería"),
        ("docente", "Medicina"),
        ("administrativo", "Administración Central"),
        ("jefe", "Derecho"),
    ]:
        add_generated(role, faculty, active=0)

    generated_active = [user for user in users if user["generated"] and user["activo"] == 1]
    age_buckets = (
        [(400, 900)] * 17
        + [(200, 400)] * 10
        + [(90, 200)] * 8
        + [(45, 90)] * 7
        + [(30, 45)] * 3
        + [(5, 25)] * 3
    )
    for index, user in enumerate(generated_active):
        low, high = age_buckets[min(index, len(age_buckets) - 1)]
        user["created_at"] = now - timedelta(days=rnd.randint(low, high))

    generated_docentes = [
        user for user in generated_active
        if user["rol"] == "docente" and user["id"] not in unassigned
    ]
    if generated_docentes:
        generated_docentes[0]["created_at"] = now - timedelta(days=12)
        unassigned.add(generated_docentes[0]["id"])

    for user in users:
        if user["generated"] and user["activo"] == 0:
            user["created_at"] = now - timedelta(days=rnd.randint(500, 900))

    return users, unassigned


def build_status_map(users, unassigned, rnd, now):
    status = {}
    assigned_users = [user for user in users if user["activo"] == 1 and user["id"] not in unassigned]

    def put(user_id, course_id, value):
        status[(user_id, course_id)] = value

    put("juan.perez", "f001", "pendiente")
    put("juan.perez", "f003", "pendiente")
    put("juan.perez", "f004", "vencido")

    put("maria.lopez", "f001", "completado")
    put("maria.lopez", "f002", "completado")
    put("maria.lopez", "f003", "pendiente")
    put("maria.lopez", "f004", "completado")

    for course_id in COURSE_IDS["docente"]:
        put("ana.gomez", course_id, "completado")

    put("admin", "f001", "completado")
    put("admin", "f002", "completado")
    put("admin", "f003", "completado")
    put("admin", "f004", "completado")
    put("admin", "f005", "pendiente")

    for course_id in COURSE_IDS["admin"]:
        put("juliochura68", course_id, "completado")

    for course_id in COURSE_IDS["auditor"]:
        put("elena.vargas", course_id, "completado")

    docentes = sorted(
        [user for user in assigned_users if user["rol"] == "docente" and user["id"] != "juan.perez"],
        key=lambda item: item["id"],
    )
    pending_docentes = [user for user in docentes if user["generated"]][:3]
    pending_ids = {user["id"] for user in pending_docentes}
    for user in docentes:
        course_ids = COURSE_IDS["docente"]
        if user["id"] in pending_ids:
            put(user["id"], course_ids[0], "pendiente")
            for course_id in course_ids[1:]:
                put(user["id"], course_id, "completado")
        else:
            for course_id in course_ids:
                put(user["id"], course_id, "completado")

    admin_staff = sorted(
        [user for user in assigned_users if user["rol"] == "administrativo"],
        key=lambda item: (
            0 if item["facultad"] == "Administración Central" else 1 if item["facultad"] == "Rectorado" else 2,
            item["id"],
        ),
    )
    lagging_staff = admin_staff[:8]
    carlos = next((user for user in lagging_staff if user["id"] == "carlos.ruiz"), None)
    if carlos:
        lagging_staff.remove(carlos)
        lagging_staff.insert(4, carlos)
    for user in lagging_staff:
        if user["created_at"] > now - timedelta(days=400):
            user["created_at"] = now - timedelta(days=random.Random(SEED + len(user["id"])).randint(400, 800))
    for index, user in enumerate(lagging_staff):
        course_ids = COURSE_IDS["administrativo"]
        if index < 4:
            values = ["pendiente", "pendiente", "vencido", "vencido"]
        else:
            values = ["pendiente", "pendiente", "vencido", "pendiente"]
        for course_id, value in zip(course_ids, values):
            put(user["id"], course_id, value)

    for user in admin_staff[8:]:
        for course_id in COURSE_IDS["administrativo"]:
            put(user["id"], course_id, "completado")

    for user in [item for item in assigned_users if item["rol"] == "jefe" and item["id"] != "maria.lopez"]:
        for course_id in COURSE_IDS["jefe"]:
            put(user["id"], course_id, "completado")

    for user in [item for item in assigned_users if item["rol"] == "admin" and item["id"] not in ("admin", "juliochura68")]:
        put(user["id"], "f001", "completado")
        put(user["id"], "f002", "completado")
        put(user["id"], "f003", "completado")
        put(user["id"], "f004", "en_curso")
        put(user["id"], "f005", "completado")

    for user in [item for item in assigned_users if item["rol"] == "auditor" and item["id"] != "elena.vargas"]:
        for course_id in COURSE_IDS["auditor"]:
            put(user["id"], course_id, "completado")

    for user in assigned_users:
        for course_id in COURSE_IDS[user["rol"]]:
            if (user["id"], course_id) not in status:
                raise RuntimeError("Estado faltante para " + user["id"] + " / " + course_id)

    return status


def _dates_for_status(user, status, rnd, now):
    created = user["created_at"]
    if status == "completado":
        earliest = max(created + timedelta(days=2), now - timedelta(days=300))
        latest = now - timedelta(days=1)
        if earliest > latest:
            earliest = latest
        span = max(0, (latest - earliest).days)
        completed = earliest + timedelta(days=rnd.randint(0, span))
        assigned = completed - timedelta(days=rnd.randint(10, 60))
        if assigned < created:
            assigned = created
        expires = completed + timedelta(days=365)
        return assigned, completed, expires
    if status in ("pendiente", "en_curso"):
        assigned = max(created + timedelta(days=1), now - timedelta(days=rnd.randint(5, 60)))
        if assigned > now:
            assigned = now - timedelta(days=1)
        expires = now + timedelta(days=rnd.randint(15, 120))
        return assigned, None, expires
    expires = now - timedelta(days=rnd.randint(5, 90))
    assigned = max(created + timedelta(days=1), expires - timedelta(days=365))
    if assigned >= expires:
        assigned = max(created, expires - timedelta(days=30))
    return assigned, None, expires


def build_assignments(users, status_map, unassigned, rnd, now):
    rows = []
    evidence_rows = []
    lms_rows = []
    for user in users:
        if user["activo"] != 1 or user["id"] in unassigned:
            continue
        for course_id in COURSE_IDS[user["rol"]]:
            status = status_map[(user["id"], course_id)]
            assigned, completed, expires = _dates_for_status(user, status, rnd, now)
            cert_url = None
            if status == "completado":
                cert_url = "https://pims.unsa.edu.pe/certificados/Cert_" + course_id + "_" + user["id"] + ".pdf"
            assignment_id = "fu_" + uuid.uuid5(uuid.NAMESPACE_URL, user["id"] + "|" + course_id).hex[:10]
            rows.append({
                "id": assignment_id,
                "user_id": user["id"],
                "formacion_id": course_id,
                "estado": status,
                "fecha_asignacion": _day(assigned),
                "fecha_completado": _day(completed) if completed else None,
                "fecha_vencimiento": _day(expires),
                "certificado_url": cert_url,
            })
            lms_rows.append({
                "id": "lms_" + uuid.uuid5(uuid.NAMESPACE_URL, "lms|" + user["id"] + "|" + course_id).hex[:10],
                "user_id": user["id"],
                "curso_id": course_id,
                "matriculado_at": _fmt(assigned + timedelta(days=1)),
                "estado": "completado" if status == "completado" else "inscrito",
            })
            if status == "completado":
                certificate_date = completed + timedelta(days=1)
                evidence_rows.append({
                    "id": "ev_" + uuid.uuid5(uuid.NAMESPACE_URL, "cert|" + user["id"] + "|" + course_id).hex[:10],
                    "user_id": user["id"],
                    "tipo": "certificado",
                    "control_iso": COURSE_META[course_id]["control_iso"],
                    "archivo_url": cert_url,
                    "hash_sha256": _sha("CERT|" + user["id"] + "|" + course_id + "|" + _day(completed)),
                    "created_at": _fmt(certificate_date.replace(hour=10, minute=0, second=0, microsecond=0)),
                })
    return rows, evidence_rows, lms_rows


def _insert_base(users, assignment_rows, evidence_rows, lms_rows, now):
    formaciones = [
        ("f001", "Protección de Datos Personales - Ley 29733", "Aspectos fundamentales de la ley peruana y tratamiento legítimo de datos personales en el entorno universitario.", "docentes y administrativos", 90, "A.3.17", _fmt(now - timedelta(days=500))),
        ("f002", "ISO 27701:2025 - Fundamentos de Privacidad", "Gestión del Sistema PIMS institucional, roles de privacidad y gobierno de la información.", "jefes y admin", 120, "A.3.17", _fmt(now - timedelta(days=500))),
        ("f003", "Cultura y Concienciación en Privacidad de Datos", "Taller de sensibilización para la prevención del phishing, manejo seguro de contraseñas y custodia de expedientes universitarios.", "todos", 60, "A.3.17", _fmt(now - timedelta(days=500))),
        ("f004", "Cómo reportar una brecha de datos", "Protocolo ante incidentes de fuga de información y notificación inmediata a la Autoridad Nacional.", "todos", 60, "A.3.11", _fmt(now - timedelta(days=500))),
        ("f005", "Derechos de los titulares de datos", "Atención y gestión de derechos ARCO (Acceso, Rectificación, Cancelación y Oposición) para personal de ventanilla.", "administrativos", 60, "A.3.17", _fmt(now - timedelta(days=500))),
    ]

    with get_db_connection() as conn:
        cursor = conn.cursor()
        for table in [
            "mensajes", "acciones_pendientes", "conversaciones", "formacion_usuario",
            "formaciones", "usuarios", "correos_enviados", "matriculas_lms_mock",
            "evidencias", "audit_log", "formularios_capacitacion", "eventos_calendario",
            "evaluaciones_control",
        ]:
            cursor.execute("DELETE FROM " + table)

        cursor.executemany(
            """
            INSERT INTO usuarios (id, email, password_hash, nombre, rol, facultad, departamento, activo, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            [
                (
                    user["id"], user["email"], user["password_hash"], user["nombre"],
                    user["rol"], user["facultad"], user["departamento"], user["activo"],
                    _fmt(user["created_at"]),
                )
                for user in users
            ],
        )
        cursor.executemany(
            """
            INSERT INTO formaciones (id, titulo, descripcion, obligatoria_para, duracion_minutos, control_iso, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            formaciones,
        )
        cursor.executemany(
            """
            INSERT INTO formacion_usuario (
                id, user_id, formacion_id, estado, fecha_asignacion, fecha_completado,
                fecha_vencimiento, certificado_url
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            [
                (
                    row["id"], row["user_id"], row["formacion_id"], row["estado"],
                    row["fecha_asignacion"], row["fecha_completado"],
                    row["fecha_vencimiento"], row["certificado_url"],
                )
                for row in assignment_rows
            ],
        )
        cursor.executemany(
            """
            INSERT INTO evidencias (id, user_id, tipo, control_iso, archivo_url, hash_sha256, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            [
                (
                    row["id"], row["user_id"], row["tipo"], row["control_iso"],
                    row["archivo_url"], row["hash_sha256"], row["created_at"],
                )
                for row in evidence_rows
            ],
        )
        cursor.executemany(
            """
            INSERT INTO matriculas_lms_mock (id, user_id, curso_id, matriculado_at, estado)
            VALUES (?, ?, ?, ?, ?)
            """,
            [
                (row["id"], row["user_id"], row["curso_id"], row["matriculado_at"], row["estado"])
                for row in lms_rows
            ],
        )


def _insert_content(users, assignment_rows, matriz, heatmap, radar, now, rnd):
    emails = build_emails(users, assignment_rows, now, rnd)
    conversations, messages = build_conversations(users, assignment_rows, matriz, heatmap, radar, now)
    forms = build_forms(users, now)
    events = build_events(users, now)
    brechas_diag, heatmap_diag, radar_diag = build_diagnoses(matriz, heatmap, radar)
    audit_rows = build_audit(users, now)

    evaluations = [
        (
            "eval_brechas_demo", "admin", "Matriz de Brechas de Competencia ISO 27701",
            json.dumps({"roles_evaluados": [role["rol"] for role in matriz["roles"]], "kpis": matriz["kpis"]}, ensure_ascii=False),
            json.dumps(brechas_diag, ensure_ascii=False),
            _fmt(now - timedelta(days=3)),
        ),
        (
            "eval_heatmap_demo", "admin", "Mapa de Calor de Riesgos PII ISO 27701",
            json.dumps({"ejes_evaluados": [eje["id"] for eje in heatmap["ejes"]], "kpis": heatmap["kpis"]}, ensure_ascii=False),
            json.dumps(heatmap_diag, ensure_ascii=False),
            _fmt(now - timedelta(days=2)),
        ),
        (
            "eval_radar_demo", "admin", "Radar de Cobertura Formativa ISO 27701",
            json.dumps({"kpis": radar["kpis"], "estamentos": [item["codigo"] for item in radar["estamentos"]]}, ensure_ascii=False),
            json.dumps(radar_diag, ensure_ascii=False),
            _fmt(now - timedelta(days=1)),
        ),
    ]

    with get_db_connection() as conn:
        cursor = conn.cursor()
        cursor.executemany(
            """
            INSERT INTO correos_enviados (
                id, lote_id, remitente_user_id, destinatario_user_id, destinatario_email,
                asunto, cuerpo, enviado_at, hash_sha256
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            [
                (
                    row["id"], row["lote_id"], row["remitente_user_id"], row["destinatario_user_id"],
                    row["destinatario_email"], row["asunto"], row["cuerpo"], row["enviado_at"],
                    row["hash_sha256"],
                )
                for row in emails
            ],
        )
        cursor.executemany(
            """
            INSERT INTO conversaciones (id, user_id, titulo, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?)
            """,
            [
                (row["id"], row["user_id"], row["titulo"], row["created_at"], row["updated_at"])
                for row in conversations
            ],
        )
        cursor.executemany(
            """
            INSERT INTO mensajes (conversacion_id, rol, contenido, created_at)
            VALUES (?, ?, ?, ?)
            """,
            [
                (row["conversacion_id"], row["rol"], row["contenido"], row["created_at"])
                for row in messages
            ],
        )
        cursor.executemany(
            """
            INSERT INTO formularios_capacitacion (
                id, titulo, descripcion, curso_id, preguntas_json, destinatarios_json,
                estado, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            [
                (
                    form["id"], form["titulo"], form["descripcion"], form["curso_id"],
                    json.dumps(form["preguntas"], ensure_ascii=False),
                    json.dumps(form["destinatarios"], ensure_ascii=False),
                    form["estado"], _fmt(form["created_at"]),
                )
                for form in forms
            ],
        )
        cursor.executemany(
            """
            INSERT INTO eventos_calendario (
                id, titulo, fecha_inicio, duracion_minutos, descripcion,
                asistentes_json, ubicacion, enlace_reunion, estado, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            [
                (
                    event["id"], event["titulo"], event["fecha_inicio"], event["duracion_minutos"],
                    event["descripcion"], event["asistentes_json"], event["ubicacion"],
                    event["enlace_reunion"], event["estado"], event["created_at"],
                )
                for event in events
            ],
        )
        cursor.executemany(
            """
            INSERT INTO evaluaciones_control (
                id, solicitante_id, nombre_caso, alcance_json, resultado_json, created_at
            ) VALUES (?, ?, ?, ?, ?, ?)
            """,
            evaluations,
        )
        for eval_id, _, _, _, _, created_at in evaluations:
            cursor.execute(
                """
                INSERT INTO evidencias (id, user_id, tipo, control_iso, archivo_url, hash_sha256, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    "ev_" + eval_id, "admin", "dictamen_ia", "A.3.17",
                    "https://pims.unsa.edu.pe/evaluaciones/" + eval_id + ".pdf",
                    _sha("EVAL|" + eval_id + "|" + created_at), created_at,
                ),
            )
        cursor.executemany(
            "INSERT INTO audit_log (user_id, accion, detalle, created_at) VALUES (?, ?, ?, ?)",
            audit_rows,
        )


def _validate():
    with get_db_connection() as conn:
        total_users = conn.execute("SELECT count(*) AS total FROM usuarios").fetchone()["total"]
        active_users = conn.execute("SELECT count(*) AS total FROM usuarios WHERE activo = 1").fetchone()["total"]
        total_assignments = conn.execute("SELECT count(*) AS total FROM formacion_usuario").fetchone()["total"]
        total_evidence = conn.execute("SELECT count(*) AS total FROM evidencias").fetchone()["total"]
        total_lms = conn.execute("SELECT count(*) AS total FROM matriculas_lms_mock").fetchone()["total"]
        total_emails = conn.execute("SELECT count(*) AS total FROM correos_enviados").fetchone()["total"]
        total_forms = conn.execute("SELECT count(*) AS total FROM formularios_capacitacion").fetchone()["total"]
        total_events = conn.execute("SELECT count(*) AS total FROM eventos_calendario").fetchone()["total"]
        total_evaluations = conn.execute("SELECT count(*) AS total FROM evaluaciones_control").fetchone()["total"]
        foreign_key_errors = conn.execute("PRAGMA foreign_key_check").fetchall()

    matriz = calcular_matriz_brechas()
    heatmap = calcular_mapa_calor()
    radar = calcular_radar_cobertura()
    kpis = matriz["kpis"]
    heat_kpis = heatmap["kpis"]
    radar_kpis = radar["kpis"]

    if foreign_key_errors:
        raise RuntimeError("Errores de llave foránea: " + str(foreign_key_errors))
    if active_users != 65:
        raise RuntimeError("Usuarios activos esperados: 65, obtenidos: " + str(active_users))
    if not 195 <= total_assignments <= 220:
        raise RuntimeError("Asignaciones fuera de rango: " + str(total_assignments))
    if not 60.0 <= kpis["cumplimiento_global_pct"] <= 90.0:
        raise RuntimeError("Cumplimiento fuera de rango: " + str(kpis["cumplimiento_global_pct"]))
    if not 1 <= kpis["brechas_criticas_conteo"] <= 4:
        raise RuntimeError("Brechas críticas fuera de rango: " + str(kpis["brechas_criticas_conteo"]))
    if not 5 <= kpis["total_cursos_vencidos"] <= 25:
        raise RuntimeError("Cursos vencidos fuera de rango: " + str(kpis["total_cursos_vencidos"]))
    if not 75.0 <= radar_kpis["cobertura_global_pct"] <= 99.0:
        raise RuntimeError("Cobertura fuera de rango: " + str(radar_kpis["cobertura_global_pct"]))
    if not 60.0 <= radar_kpis["eficacia_global_pct"] <= 95.0:
        raise RuntimeError("Eficacia fuera de rango: " + str(radar_kpis["eficacia_global_pct"]))
    if not 1 <= heat_kpis["ejes_en_alerta_roja"] <= 5:
        raise RuntimeError("Ejes en alerta roja fuera de rango: " + str(heat_kpis["ejes_en_alerta_roja"]))

    return {
        "usuarios_totales": total_users,
        "usuarios_activos": active_users,
        "asignaciones": total_assignments,
        "evidencias": total_evidence,
        "matriculas_lms": total_lms,
        "correos": total_emails,
        "formularios": total_forms,
        "eventos": total_events,
        "evaluaciones": total_evaluations,
        "matriz": matriz,
        "heatmap": heatmap,
        "radar": radar,
    }


def _print_summary(summary):
    matriz = summary["matriz"]
    heatmap = summary["heatmap"]
    radar = summary["radar"]
    print("[OK] Base de datos SQLite poblada exitosamente:")
    print("   - Usuarios: " + str(summary["usuarios_totales"]) + " totales (" + str(summary["usuarios_activos"]) + " activos).")
    print("   - Asignaciones formativas: " + str(summary["asignaciones"]) + ".")
    print("   - Evidencias: " + str(summary["evidencias"]) + " | Matriculas LMS: " + str(summary["matriculas_lms"]) + ".")
    print("   - Correos: " + str(summary["correos"]) + " | Formularios: " + str(summary["formularios"]) + " | Eventos: " + str(summary["eventos"]) + ".")
    print("   - Dictamenes de control: " + str(summary["evaluaciones"]) + ".")
    print("   - KPIs institucionales:")
    print("     * Cumplimiento global: " + str(matriz["kpis"]["cumplimiento_global_pct"]) + "% (brecha " + str(matriz["kpis"]["gap_promedio_pct"]) + "%).")
    print("     * Roles criticos: " + str(matriz["kpis"]["brechas_criticas_conteo"]) + " | Cursos vencidos: " + str(matriz["kpis"]["total_cursos_vencidos"]) + " | Sin asignar: " + str(matriz["kpis"]["total_cursos_sin_asignar"]) + ".")
    print("     * Sensibilizacion: " + str(heatmap["kpis"]["indice_global_sensibilizacion"]) + "/100 | Ejes en alerta roja: " + str(heatmap["kpis"]["ejes_en_alerta_roja"]) + "/6.")
    print("     * Radar cobertura: " + str(radar["kpis"]["cobertura_global_pct"]) + "% | Eficacia: " + str(radar["kpis"]["eficacia_global_pct"]) + "% | Rezagado: " + str(radar["kpis"]["estamento_rezagado"]) + ".")
    print("   - Cuentas demo: admin/admin; usuarios nuevos: <id>/demo123.")
    print("   - Roles evaluados: " + ", ".join(role["rol"] for role in matriz["roles"]) + ".")


def seed_database():
    rnd = random.Random(SEED)
    now = datetime.now()
    init_schema()
    users, unassigned = build_users(rnd, now)
    status_map = build_status_map(users, unassigned, rnd, now)
    assignment_rows, evidence_rows, lms_rows = build_assignments(users, status_map, unassigned, rnd, now)
    _insert_base(users, assignment_rows, evidence_rows, lms_rows, now)
    matriz = calcular_matriz_brechas()
    heatmap = calcular_mapa_calor()
    radar = calcular_radar_cobertura()
    _insert_content(users, assignment_rows, matriz, heatmap, radar, now, rnd)
    summary = _validate()
    _print_summary(summary)


if __name__ == "__main__":
    seed_database()
