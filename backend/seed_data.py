import hashlib
import json
import random
import unicodedata
import uuid
from datetime import datetime, timedelta

from auth import hash_password
from brechas import REQUISITOS_ROL_ISO, calcular_matriz_brechas
from config import DB_ENGINE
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
    SEDES_UNSA,
    TRACEABLE_SEDE_MODALIDAD,
    UNASSIGNED_BASE,
)
from seed_content import (
    build_audit,
    build_campaigns,
    build_conversations,
    build_diagnoses,
    build_emails,
    build_event_attendances,
    build_events,
    build_form_invitations_and_responses,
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
        # Garantizar que los usuarios veteranos existan desde el ciclo 2024
        if days_ago >= 500:
            created_dt = datetime(2024, 2, 10) + timedelta(days=(900 - days_ago) // 3)
        elif days_ago >= 150:
            created_dt = datetime(2025, 3, 10) + timedelta(days=(500 - days_ago) // 4)
        else:
            created_dt = now - timedelta(days=days_ago)

        users.append({
            "id": user_id,
            "email": email,
            "password_hash": _hash_cached(password, password_cache),
            "nombre": name,
            "rol": role,
            "facultad": faculty,
            "departamento": department,
            "activo": active,
            "created_at": created_dt,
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
        [(760, 1020)] * 17   # Cohorte 2024
        + [(380, 680)] * 20  # Cohorte 2025
        + [(45, 280)] * 8    # Cohorte 2026 regulares
        + [(5, 25)] * 3      # Ingresantes recientes 2026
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

    # Asignar Sedes/Filiales UNSA y Modalidad Contractual (Docentes vs. Administrativos CAS)
    filiales = SEDES_UNSA[1:]  # Filial Camaná, Filial Mollendo, Filial El Pedregal
    for idx, user in enumerate(users):
        role = user["rol"]
        fac = user["facultad"]
        if user["id"] in ("admin", "jchuraaca", "juliochura68", "churajulio68") or fac in ("Rectorado", "Control Interno"):
            user["sede"] = "Sede Central"
        elif idx % 9 in (0, 1, 2):
            user["sede"] = filiales[idx % len(filiales)]
        else:
            user["sede"] = "Sede Central"

        if role == "docente":
            user["modalidad_contrato"] = "Docente Nombrado" if idx % 3 != 0 else "Docente Contratado"
        elif role == "administrativo":
            # Mayoría Administrativo CAS según realidad UNSA / requerimiento comparativo
            user["modalidad_contrato"] = "Administrativo CAS" if idx % 4 != 0 else "Administrativo Nombrado"
        elif role == "jefe":
            user["modalidad_contrato"] = "Jefatura / Dirección"
        elif role == "admin":
            user["modalidad_contrato"] = "Gestión TI / DPO"
        else:
            user["modalidad_contrato"] = "Auditoría PIMS"

        # Respetar asignación fija de usuarios trazables (Sede / Modalidad)
        if user["id"] in TRACEABLE_SEDE_MODALIDAD:
            user["sede"], user["modalidad_contrato"] = TRACEABLE_SEDE_MODALIDAD[user["id"]]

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

    for course_id in COURSE_IDS["jefe"]:
        put("jchuraaca", course_id, "completado")

    for course_id in COURSE_IDS["auditor"]:
        put("elena.vargas", course_id, "completado")

    # Estados determinísticos para usuarios trazables por Sede / Filial / CAS
    put("churajulio68", "f001", "completado")
    put("churajulio68", "f003", "completado")
    put("churajulio68", "f004", "pendiente")

    put("usuario.docente.camana", "f001", "pendiente")
    put("usuario.docente.camana", "f003", "completado")
    put("usuario.docente.camana", "f004", "vencido")

    put("usuario.cas.mollendo", "f001", "completado")
    put("usuario.cas.mollendo", "f003", "pendiente")
    put("usuario.cas.mollendo", "f004", "pendiente")
    put("usuario.cas.mollendo", "f005", "completado")

    for course_id in COURSE_IDS["docente"]:
        put("usuario.docente.pedregal", course_id, "completado")

    put("usuario.cas.camana", "f001", "pendiente")
    put("usuario.cas.camana", "f003", "completado")
    put("usuario.cas.camana", "f004", "vencido")
    put("usuario.cas.camana", "f005", "vencido")

    for course_id in COURSE_IDS["jefe"]:
        put("usuario.jefe.mollendo", course_id, "completado")

    put("usuario.cas.central", "f001", "completado")
    put("usuario.cas.central", "f003", "en_curso")
    put("usuario.cas.central", "f004", "completado")
    put("usuario.cas.central", "f005", "pendiente")

    _traceable_explicit = {
        "juan.perez", "maria.lopez", "ana.gomez", "admin", "juliochura68",
        "jchuraaca", "elena.vargas", "churajulio68",
        "usuario.docente.camana", "usuario.cas.mollendo", "usuario.docente.pedregal",
        "usuario.cas.camana", "usuario.jefe.mollendo", "usuario.cas.central",
    }

    docentes = sorted(
        [user for user in assigned_users if user["rol"] == "docente" and user["id"] not in _traceable_explicit],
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
        [user for user in assigned_users if user["rol"] == "administrativo" and user["id"] not in _traceable_explicit],
        key=lambda item: (
            0 if item["facultad"] == "Administración Central" else 1 if item["facultad"] == "Rectorado" else 2,
            item["id"],
        ),
    )
    lagging_staff = admin_staff[:5]
    carlos = next((user for user in admin_staff if user["id"] == "carlos.ruiz"), None)
    if carlos and carlos not in lagging_staff:
        lagging_staff.append(carlos)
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

    for user in [u for u in admin_staff if u not in lagging_staff]:
        for course_id in COURSE_IDS["administrativo"]:
            put(user["id"], course_id, "completado")

    for user in [item for item in assigned_users if item["rol"] == "jefe" and item["id"] not in _traceable_explicit]:
        for course_id in COURSE_IDS["jefe"]:
            put(user["id"], course_id, "completado")

    for user in [item for item in assigned_users if item["rol"] == "admin" and item["id"] not in _traceable_explicit]:
        put(user["id"], "f001", "completado")
        put(user["id"], "f002", "completado")
        put(user["id"], "f003", "completado")
        put(user["id"], "f004", "en_curso")
        put(user["id"], "f005", "completado")

    for user in [item for item in assigned_users if item["rol"] == "auditor" and item["id"] not in _traceable_explicit]:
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
                "periodo_anio": now.year,
            })
            lms_rows.append({
                "id": "lms_" + uuid.uuid5(uuid.NAMESPACE_URL, "lms|" + user["id"] + "|" + course_id).hex[:10],
                "user_id": user["id"],
                "curso_id": course_id,
                "matriculado_at": _fmt(assigned + timedelta(days=1)),
                "estado": "completado" if status == "completado" else "inscrito",
                "periodo_anio": now.year,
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
                    "periodo_anio": now.year,
                    "created_at": _fmt(certificate_date.replace(hour=10, minute=0, second=0, microsecond=0)),
                })

    # Generar ciclos históricos 2024 y 2025 para evolución interanual y reincidencias (SDD)
    for anio_hist, comp_rate, venc_rate in [(2024, 0.50, 0.25), (2025, 0.68, 0.16)]:
        for user in users:
            if user["activo"] != 1 or user["id"] in unassigned:
                continue
            if user["created_at"].year > anio_hist:
                continue
            for course_id in COURSE_IDS[user["rol"]]:
                if anio_hist == 2025 and user["id"] in ("juan.perez", "carlos.ruiz") and course_id == "f004":
                    st_hist = "vencido"
                elif anio_hist == 2024 and user["id"] in ("juan.perez", "carlos.ruiz") and course_id in ("f001", "f004"):
                    st_hist = "vencido" if course_id == "f004" else "pendiente"
                else:
                    roll = rnd.random()
                    if roll < comp_rate:
                        st_hist = "completado"
                    elif roll < comp_rate + venc_rate:
                        st_hist = "vencido"
                    else:
                        st_hist = "pendiente"

                assigned_dt = datetime(anio_hist, rnd.randint(2, 5), rnd.randint(1, 25))
                expires_dt = datetime(anio_hist, 12, 15)
                completed_dt = None
                cert_url_h = None
                if st_hist == "completado":
                    completed_dt = assigned_dt + timedelta(days=rnd.randint(12, 95))
                    cert_url_h = f"https://pims.unsa.edu.pe/certificados/Cert_{anio_hist}_{course_id}_{user['id']}.pdf"

                asig_id_h = f"fu{str(anio_hist)[2:]}_" + uuid.uuid5(uuid.NAMESPACE_URL, f"{anio_hist}|{user['id']}|{course_id}").hex[:10]
                rows.append({
                    "id": asig_id_h,
                    "user_id": user["id"],
                    "formacion_id": course_id,
                    "estado": st_hist,
                    "fecha_asignacion": _day(assigned_dt),
                    "fecha_completado": _day(completed_dt) if completed_dt else None,
                    "fecha_vencimiento": _day(expires_dt),
                    "certificado_url": cert_url_h,
                    "periodo_anio": anio_hist,
                })
                lms_rows.append({
                    "id": f"lms{str(anio_hist)[2:]}_" + uuid.uuid5(uuid.NAMESPACE_URL, f"lms|{anio_hist}|{user['id']}|{course_id}").hex[:10],
                    "user_id": user["id"],
                    "curso_id": course_id,
                    "matriculado_at": _fmt(assigned_dt + timedelta(days=1)),
                    "estado": "completado" if st_hist == "completado" else "inscrito",
                    "periodo_anio": anio_hist,
                })
                if st_hist == "completado" and completed_dt:
                    evidence_rows.append({
                        "id": f"ev{str(anio_hist)[2:]}_" + uuid.uuid5(uuid.NAMESPACE_URL, f"cert|{anio_hist}|{user['id']}|{course_id}").hex[:10],
                        "user_id": user["id"],
                        "tipo": "certificado",
                        "control_iso": COURSE_META[course_id]["control_iso"],
                        "archivo_url": cert_url_h,
                        "hash_sha256": _sha(f"CERT|{anio_hist}|{user['id']}|{course_id}|{_day(completed_dt)}"),
                        "periodo_anio": anio_hist,
                        "created_at": _fmt(completed_dt.replace(hour=10, minute=0, second=0, microsecond=0)),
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
            "respuestas_formulario", "invitaciones_formulario", "asistencias_evento",
            "campanas_incidente", "mensajes", "acciones_pendientes", "conversaciones",
            "formacion_usuario", "formaciones", "usuarios", "correos_enviados",
            "matriculas_lms_mock", "evidencias", "audit_log", "formularios_capacitacion",
            "eventos_calendario", "evaluaciones_control",
        ]:
            cursor.execute("DELETE FROM " + table)

        cursor.executemany(
            """
            INSERT INTO usuarios (
                id, email, password_hash, nombre, rol, facultad, departamento,
                sede, modalidad_contrato, activo, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            [
                (
                    user["id"], user["email"], user["password_hash"], user["nombre"],
                    user["rol"], user["facultad"], user["departamento"],
                    user.get("sede", "Sede Central"), user.get("modalidad_contrato", "Docente"),
                    user["activo"], _fmt(user["created_at"]),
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
                fecha_vencimiento, certificado_url, periodo_anio
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            [
                (
                    row["id"], row["user_id"], row["formacion_id"], row["estado"],
                    row["fecha_asignacion"], row["fecha_completado"],
                    row["fecha_vencimiento"], row["certificado_url"], row["periodo_anio"],
                )
                for row in assignment_rows
            ],
        )
        cursor.executemany(
            """
            INSERT INTO evidencias (id, user_id, tipo, control_iso, archivo_url, hash_sha256, periodo_anio, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            [
                (
                    row["id"], row["user_id"], row["tipo"], row["control_iso"],
                    row["archivo_url"], row["hash_sha256"], row["periodo_anio"], row["created_at"],
                )
                for row in evidence_rows
            ],
        )
        cursor.executemany(
            """
            INSERT INTO matriculas_lms_mock (id, user_id, curso_id, matriculado_at, estado, periodo_anio)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            [
                (row["id"], row["user_id"], row["curso_id"], row["matriculado_at"], row["estado"], row["periodo_anio"])
                for row in lms_rows
            ],
        )


def _insert_content(users, assignment_rows, matriz, heatmap, radar, now, rnd):
    emails = build_emails(users, assignment_rows, now, rnd)
    conversations, messages = build_conversations(users, assignment_rows, matriz, heatmap, radar, now)
    forms = build_forms(users, now)
    invitations, responses = build_form_invitations_and_responses(forms, users, rnd)
    events = build_events(users, now)
    attendances = build_event_attendances(events, users, rnd)
    campaigns = build_campaigns(now)
    brechas_diag, heatmap_diag, radar_diag = build_diagnoses(matriz, heatmap, radar)
    audit_rows = build_audit(users, now)

    matriz_2024 = calcular_matriz_brechas(anio=2024, incluir_evolucion=False)
    matriz_2025 = calcular_matriz_brechas(anio=2025, incluir_evolucion=False)
    heat_2024 = calcular_mapa_calor(anio=2024, incluir_evolucion=False)
    heat_2025 = calcular_mapa_calor(anio=2025, incluir_evolucion=False)
    radar_2024 = calcular_radar_cobertura(anio=2024, incluir_evolucion=False)
    radar_2025 = calcular_radar_cobertura(anio=2025, incluir_evolucion=False)
    b_2024, h_2024, r_2024 = build_diagnoses(matriz_2024, heat_2024, radar_2024)
    b_2025, h_2025, r_2025 = build_diagnoses(matriz_2025, heat_2025, radar_2025)

    evaluations = [
        (
            "eval_brechas_2024", "admin", "Matriz de Brechas de Competencia ISO 27701",
            json.dumps({"periodo_anio": 2024, "roles_evaluados": [role["rol"] for role in matriz_2024["roles"]], "kpis": matriz_2024["kpis"]}, ensure_ascii=False),
            json.dumps(b_2024, ensure_ascii=False), 2024, "2024-12-10 10:00:00",
        ),
        (
            "eval_heatmap_2024", "admin", "Mapa de Calor de Riesgos PII ISO 27701",
            json.dumps({"periodo_anio": 2024, "ejes_evaluados": [eje["id"] for eje in heat_2024["ejes"]], "kpis": heat_2024["kpis"]}, ensure_ascii=False),
            json.dumps(h_2024, ensure_ascii=False), 2024, "2024-12-11 10:00:00",
        ),
        (
            "eval_radar_2024", "admin", "Radar de Cobertura Formativa ISO 27701",
            json.dumps({"periodo_anio": 2024, "kpis": radar_2024["kpis"], "estamentos": [item["codigo"] for item in radar_2024["estamentos"]]}, ensure_ascii=False),
            json.dumps(r_2024, ensure_ascii=False), 2024, "2024-12-12 10:00:00",
        ),
        (
            "eval_brechas_2025", "admin", "Matriz de Brechas de Competencia ISO 27701",
            json.dumps({"periodo_anio": 2025, "roles_evaluados": [role["rol"] for role in matriz_2025["roles"]], "kpis": matriz_2025["kpis"]}, ensure_ascii=False),
            json.dumps(b_2025, ensure_ascii=False), 2025, "2025-12-10 10:00:00",
        ),
        (
            "eval_heatmap_2025", "admin", "Mapa de Calor de Riesgos PII ISO 27701",
            json.dumps({"periodo_anio": 2025, "ejes_evaluados": [eje["id"] for eje in heat_2025["ejes"]], "kpis": heat_2025["kpis"]}, ensure_ascii=False),
            json.dumps(h_2025, ensure_ascii=False), 2025, "2025-12-11 10:00:00",
        ),
        (
            "eval_radar_2025", "admin", "Radar de Cobertura Formativa ISO 27701",
            json.dumps({"periodo_anio": 2025, "kpis": radar_2025["kpis"], "estamentos": [item["codigo"] for item in radar_2025["estamentos"]]}, ensure_ascii=False),
            json.dumps(r_2025, ensure_ascii=False), 2025, "2025-12-12 10:00:00",
        ),
        (
            "eval_brechas_demo", "admin", "Matriz de Brechas de Competencia ISO 27701",
            json.dumps({"periodo_anio": 2026, "roles_evaluados": [role["rol"] for role in matriz["roles"]], "kpis": matriz["kpis"]}, ensure_ascii=False),
            json.dumps(brechas_diag, ensure_ascii=False), 2026, _fmt(now - timedelta(days=3)),
        ),
        (
            "eval_heatmap_demo", "admin", "Mapa de Calor de Riesgos PII ISO 27701",
            json.dumps({"periodo_anio": 2026, "ejes_evaluados": [eje["id"] for eje in heatmap["ejes"]], "kpis": heatmap["kpis"]}, ensure_ascii=False),
            json.dumps(heatmap_diag, ensure_ascii=False), 2026, _fmt(now - timedelta(days=2)),
        ),
        (
            "eval_radar_demo", "admin", "Radar de Cobertura Formativa ISO 27701",
            json.dumps({"periodo_anio": 2026, "kpis": radar["kpis"], "estamentos": [item["codigo"] for item in radar["estamentos"]]}, ensure_ascii=False),
            json.dumps(radar_diag, ensure_ascii=False), 2026, _fmt(now - timedelta(days=1)),
        ),
    ]

    with get_db_connection() as conn:
        cursor = conn.cursor()
        cursor.executemany(
            """
            INSERT INTO correos_enviados (
                id, lote_id, remitente_user_id, destinatario_user_id, destinatario_email,
                asunto, cuerpo, enviado_at, hash_sha256, periodo_anio
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            [
                (
                    row["id"], row["lote_id"], row["remitente_user_id"], row["destinatario_user_id"],
                    row["destinatario_email"], row["asunto"], row["cuerpo"], row["enviado_at"],
                    row["hash_sha256"], row.get("periodo_anio", 2026),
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
                estado, puntaje_minimo, incidente_origen_id, periodo_anio, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            [
                (
                    form["id"], form["titulo"], form["descripcion"], form["curso_id"],
                    json.dumps(form["preguntas"], ensure_ascii=False),
                    json.dumps(form["destinatarios"], ensure_ascii=False),
                    form["estado"], form.get("puntaje_minimo", 70.0),
                    form.get("incidente_origen_id"), form.get("periodo_anio", 2026),
                    _fmt(form["created_at"]),
                )
                for form in forms
            ],
        )
        cursor.executemany(
            """
            INSERT INTO invitaciones_formulario (
                id, form_id, user_id, email_destino, token_acceso, estado, enviado_at, respondido_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            [
                (
                    inv["id"], inv["form_id"], inv["user_id"], inv["email_destino"],
                    inv["token_acceso"], inv["estado"], inv["enviado_at"], inv["respondido_at"],
                )
                for inv in invitations
            ],
        )
        cursor.executemany(
            """
            INSERT INTO respuestas_formulario (
                id, form_id, user_id, invitacion_id, respuestas_json, puntaje_obtenido,
                puntaje_minimo, aprobado, indice_percepcion, fase_evaluacion, periodo_anio, hash_sha256, submitted_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            [
                (
                    r["id"], r["form_id"], r["user_id"], r["invitacion_id"], r["respuestas_json"],
                    r["puntaje_obtenido"], r["puntaje_minimo"], r["aprobado"], r["indice_percepcion"],
                    r.get("fase_evaluacion", "post"), r["periodo_anio"], r["hash_sha256"], r["submitted_at"],
                )
                for r in responses
            ],
        )
        cursor.executemany(
            """
            INSERT INTO eventos_calendario (
                id, titulo, fecha_inicio, duracion_minutos, descripcion,
                asistentes_json, ubicacion, enlace_reunion, estado, periodo_anio, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            [
                (
                    event["id"], event["titulo"], event["fecha_inicio"], event["duracion_minutos"],
                    event["descripcion"], event["asistentes_json"], event["ubicacion"],
                    event["enlace_reunion"], event["estado"], event.get("periodo_anio", 2026), event["created_at"],
                )
                for event in events
            ],
        )
        cursor.executemany(
            """
            INSERT INTO asistencias_evento (
                id, evento_id, user_id, email_asistente, token_acceso, estado, confirmado_at, hash_sha256
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            [
                (
                    att["id"], att["evento_id"], att["user_id"], att["email_asistente"],
                    att["token_acceso"], att["estado"], att["confirmado_at"], att["hash_sha256"],
                )
                for att in attendances
            ],
        )
        cursor.executemany(
            """
            INSERT INTO campanas_incidente (
                id, trace_id, origen_agente, tipo_evento, referencia_id, periodo_anio,
                severidad, riesgo_escala_iso, controles_iso_json, estamentos_json,
                lecciones_aprendidas, plan_capacitacion_json, diagnostico_brecha_json,
                formulario_id, evaluacion_control_id, estado, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            [
                (
                    c["id"], c["trace_id"], c["origen_agente"], c["tipo_evento"], c["referencia_id"],
                    c["periodo_anio"], c["severidad"], c["riesgo_escala_iso"], c["controles_iso_json"],
                    c["estamentos_json"], c["lecciones_aprendidas"], c["plan_capacitacion_json"],
                    c["diagnostico_brecha_json"], c["formulario_id"], c["evaluacion_control_id"],
                    c["estado"], c["created_at"],
                )
                for c in campaigns
            ],
        )
        cursor.executemany(
            """
            INSERT INTO evaluaciones_control (
                id, solicitante_id, nombre_caso, alcance_json, resultado_json, periodo_anio, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            evaluations,
        )
        for eval_id, _, _, _, _, eval_anio, created_at in evaluations:
            cursor.execute(
                """
                INSERT INTO evidencias (id, user_id, tipo, control_iso, archivo_url, hash_sha256, periodo_anio, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    "ev_" + eval_id, "admin", "dictamen_ia", "A.3.17",
                    "https://pims.unsa.edu.pe/evaluaciones/" + eval_id + ".pdf",
                    _sha("EVAL|" + eval_id + "|" + created_at), eval_anio, created_at,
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
        assignments_2026 = conn.execute("SELECT count(*) AS total FROM formacion_usuario WHERE periodo_anio = 2026").fetchone()["total"]
        total_evidence = conn.execute("SELECT count(*) AS total FROM evidencias").fetchone()["total"]
        total_lms = conn.execute("SELECT count(*) AS total FROM matriculas_lms_mock").fetchone()["total"]
        total_emails = conn.execute("SELECT count(*) AS total FROM correos_enviados").fetchone()["total"]
        total_forms = conn.execute("SELECT count(*) AS total FROM formularios_capacitacion").fetchone()["total"]
        total_responses = conn.execute("SELECT count(*) AS total FROM respuestas_formulario").fetchone()["total"]
        total_events = conn.execute("SELECT count(*) AS total FROM eventos_calendario").fetchone()["total"]
        total_evaluations = conn.execute("SELECT count(*) AS total FROM evaluaciones_control").fetchone()["total"]
        # PostgreSQL valida las llaves foráneas en cada sentencia; PRAGMA solo existe en SQLite.
        foreign_key_errors = conn.execute("PRAGMA foreign_key_check").fetchall() if DB_ENGINE == "sqlite" else []

    matriz = calcular_matriz_brechas(anio=2026)
    heatmap = calcular_mapa_calor(anio=2026)
    radar = calcular_radar_cobertura(anio=2026)
    kpis = matriz["kpis"]
    heat_kpis = heatmap["kpis"]
    radar_kpis = radar["kpis"]

    if foreign_key_errors:
        raise RuntimeError("Errores de llave foránea: " + str(foreign_key_errors))
    if active_users != 65:
        raise RuntimeError("Usuarios activos esperados: 65, obtenidos: " + str(active_users))
    if not 195 <= assignments_2026 <= 220:
        raise RuntimeError("Asignaciones 2026 fuera de rango: " + str(assignments_2026))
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
    motor = "PostgreSQL (esquema formacion_g1)" if DB_ENGINE == "postgres" else "SQLite"
    print("[OK] Base de datos " + motor + " poblada exitosamente:")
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
