SEED = 20260211
DEMO_PASSWORD = "demo123"

SEDES_UNSA = [
    "Sede Central",
    "Filial Camaná",
    "Filial Mollendo",
    "Filial El Pedregal",
]

FIRST_NAMES = [
    "José", "María", "Carlos", "Ana", "Luis", "Carla", "Diego", "Valeria",
    "Andrés", "Lucía", "Jorge", "Patricia", "Ricardo", "Silvia", "Fernando",
    "Rosa", "Miguel", "Elena", "Pedro", "Sofía", "Raúl", "Carmen", "Alberto",
    "Giovana", "Víctor", "Milagros", "Hugo", "Natalia", "César", "Paola",
    "Marco", "Ruth", "Edwin", "Diana", "Julio", "Mónica", "Sergio", "Claudia",
    "Percy", "Yolanda", "Walter", "Liliana", "Óscar", "Rocío", "Iván",
    "Alicia", "Efraín", "Teresa", "Pablo", "Verónica",
]

LAST_NAMES = [
    "Quispe", "Mamani", "Ccahuana", "Huamán", "Condori", "Flores", "Rojas",
    "Vargas", "Salazar", "Zea", "Paredes", "Cárdenas", "Medina", "Castillo",
    "Rivera", "Chávez", "Ticona", "Apaza", "Coaguila", "Lazo", "Guzmán",
    "Núñez", "Alarcón", "Bustamante", "Cornejo", "Delgado", "Escobar",
    "Fuentes", "García", "Herrera", "Ibáñez", "Jara", "Llerena", "Maldonado",
    "Nieto", "Oviedo", "Pinto", "Quiroz", "Ramos", "Soto", "Tapia", "Urbina",
    "Valdivia", "Yupanqui", "Zegarra",
]

FACULTY_DEPARTMENTS = {
    "Ingeniería": [
        "Ingeniería de Sistemas", "Ingeniería Civil", "Ingeniería Industrial",
        "Ingeniería Eléctrica", "Arquitectura",
    ],
    "Medicina": [
        "Medicina Humana", "Enfermería", "Biomédicas", "Clínicas",
        "Salud Pública",
    ],
    "Derecho": [
        "Derecho Privado", "Derecho Público", "Derecho Penal", "Derecho Laboral",
    ],
    "Sociales": [
        "Sociología", "Historia", "Psicología", "Comunicación Social", "Filosofía",
    ],
    "Administración Central": [
        "RRHH", "Registros Académicos", "Tesorería", "Biblioteca", "Logística",
        "Mesa de Partes", "Bienestar Universitario",
    ],
    "Rectorado": [
        "Secretaría General", "Planificación", "Sistemas", "Asesoría Legal",
        "Imagen Institucional",
    ],
    "Control Interno": [
        "Auditoría Interna", "Control Posterior", "Cumplimiento Normativo",
    ],
}

ROLE_QUOTAS = {
    "Ingeniería": {"admin": 1, "jefe": 2, "docente": 7, "administrativo": 4},
    "Medicina": {"jefe": 1, "docente": 8, "administrativo": 3},
    "Derecho": {"jefe": 1, "docente": 7, "administrativo": 2},
    "Sociales": {"jefe": 1, "docente": 6, "administrativo": 2},
    "Administración Central": {"jefe": 1, "docente": 2, "administrativo": 7},
    "Rectorado": {"admin": 2, "docente": 1, "administrativo": 4},
    "Control Interno": {"auditor": 3},
}

EXISTING_USERS = [
    ("admin", "admin@unsa.edu.pe", "admin", "Administrador del Sistema", "admin", "Rectorado", "Sistemas", 1, 900),
    ("maria.lopez", "maria.lopez@unsa.edu.pe", "maria123", "María López", "jefe", "Ingeniería", "Sistemas", 1, 720),
    ("juan.perez", "juan.perez@unsa.edu.pe", "juan123", "Juan Pérez", "docente", "Ingeniería", "Sistemas", 1, 680),
    ("ana.gomez", "ana.gomez@unsa.edu.pe", "ana123", "Ana Gómez", "docente", "Medicina", "Clínicas", 1, 640),
    ("lucia.torres", "lucia.torres@unsa.edu.pe", "lucia123", "Lucía Torres", "docente", "Derecho", "Derecho Privado", 1, 610),
    ("roberto.diaz", "roberto.diaz@unsa.edu.pe", "roberto123", "Roberto Díaz", "docente", "Sociales", "Sociología", 1, 590),
    ("carlos.ruiz", "carlos.ruiz@unsa.edu.pe", "carlos123", "Carlos Ruiz", "administrativo", "Administración Central", "RRHH", 1, 560),
    ("pedro.silva", "pedro.silva@unsa.edu.pe", "pedro123", "Pedro Silva", "administrativo", "Administración Central", "Registros Académicos", 1, 540),
    ("sofia.castro", "sofia.castro@unsa.edu.pe", "sofia123", "Sofía Castro", "administrativo", "Administración Central", "Biblioteca", 1, 500),
    ("elena.vargas", "elena.vargas@unsa.edu.pe", "elena123", "Elena Vargas", "auditor", "Control Interno", "Auditoría Interna", 1, 810),
    ("nuevo1", "nuevo1@unsa.edu.pe", "nuevo1", "Luis Mendoza", "docente", "Ingeniería", "Sistemas", 1, 10),
    ("nuevo2", "nuevo2@unsa.edu.pe", "nuevo2", "Carla Ríos", "docente", "Medicina", "Biomédicas", 1, 8),
    ("nuevo3", "nuevo3@unsa.edu.pe", "nuevo3", "Diego Paredes", "administrativo", "Administración Central", "RRHH", 1, 12),
    ("nuevo4", "nuevo4@unsa.edu.pe", "nuevo4", "Valeria Núñez", "administrativo", "Administración Central", "Biblioteca", 1, 9),
    ("nuevo5", "nuevo5@unsa.edu.pe", "nuevo5", "Andrés Quispe", "docente", "Derecho", "Derecho Público", 1, 7),
    ("jchuraaca", "jchuraaca@unsa.edu.pe", "admin", "Julio Chura (Sede Central - Jefe)", "jefe", "Ingeniería", "Sistemas", 1, 520),
    ("juliochura68", "juliochura68@gmail.com", "admin", "Julio Chura (Sede Central - DPO)", "admin", "Ingeniería", "Sistemas", 1, 200),
    ("churajulio68", "churajulio68@gmail.com", "admin", "Julio Chura Acero — Filial Mollendo", "docente", "Ingeniería", "Sistemas", 1, 200),
    # Usuarios sintéticos trazables por Sede / Filial y Régimen (Demostración PIMS)
    ("usuario.docente.camana", "docente.camana@unsa.edu.pe", "demo123", "UsuarioDocenteCamana — Carlos Huamán", "docente", "Ingeniería", "Sistemas", 1, 650),
    ("usuario.cas.mollendo", "cas.mollendo@unsa.edu.pe", "demo123", "UsuarioCASMollendo — Julio Chura Filial", "administrativo", "Administración Central", "Registros Académicos", 1, 580),
    ("usuario.docente.pedregal", "docente.pedregal@unsa.edu.pe", "demo123", "UsuarioDocentePedregal — Ana Condori", "docente", "Medicina", "Enfermería", 1, 500),
    ("usuario.cas.camana", "cas.camana@unsa.edu.pe", "demo123", "UsuarioCASCamana — Rosa Apaza", "administrativo", "Administración Central", "Bienestar Universitario", 1, 470),
    ("usuario.jefe.mollendo", "jefe.mollendo@unsa.edu.pe", "demo123", "UsuarioJefeMollendo — Marco Zea", "jefe", "Derecho", "Derecho Público", 1, 510),
    ("usuario.cas.central", "cas.central@unsa.edu.pe", "demo123", "UsuarioCASCentral — Sofía Pinto", "administrativo", "Rectorado", "Secretaría General", 1, 430),
]

TRACEABLE_SEDE_MODALIDAD = {
    "jchuraaca": ("Sede Central", "Jefatura / Dirección"),
    "juliochura68": ("Sede Central", "Gestión TI / DPO"),
    "churajulio68": ("Filial Mollendo", "Docente Nombrado"),
    "usuario.docente.camana": ("Filial Camaná", "Docente Nombrado"),
    "usuario.cas.mollendo": ("Filial Mollendo", "Administrativo CAS"),
    "usuario.docente.pedregal": ("Filial El Pedregal", "Docente Contratado"),
    "usuario.cas.camana": ("Filial Camaná", "Administrativo CAS"),
    "usuario.jefe.mollendo": ("Filial Mollendo", "Jefatura / Dirección"),
    "usuario.cas.central": ("Sede Central", "Administrativo CAS"),
}

UNASSIGNED_BASE = {"nuevo1", "nuevo2", "nuevo3", "nuevo4", "nuevo5"}

COURSE_IDS = {
    "docente": ["f001", "f003", "f004"],
    "administrativo": ["f001", "f003", "f004", "f005"],
    "jefe": ["f001", "f002", "f003", "f004"],
    "admin": ["f001", "f002", "f003", "f004", "f005"],
    "auditor": ["f001", "f002", "f004"],
}

QUESTION_BANK = [
    {
        "id": "p1",
        "tipo": "opcion_multiple",
        "pregunta": "¿Cuál es el plazo máximo para notificar una brecha de datos personales a la autoridad nacional?",
        "opciones": ["24 horas", "48 horas", "72 horas", "5 días hábiles"],
        "respuesta_correcta": "24 horas",
        "control_iso": "A.3.11",
    },
    {
        "id": "p2",
        "tipo": "opcion_multiple",
        "pregunta": "¿Qué derechos comprende la sigla ARCO?",
        "opciones": [
            "Acceso, Rectificación, Cancelación y Oposición",
            "Autorización, Registro, Control y Operación",
            "Almacenamiento, Respaldo, Cifrado y Organización",
        ],
        "respuesta_correcta": "Acceso, Rectificación, Cancelación y Oposición",
        "control_iso": "A.3.17",
    },
    {
        "id": "p3",
        "tipo": "escala",
        "pregunta": "¿Qué tan preparado se considera para detectar un correo de phishing dirigido a su cuenta institucional?",
        "escala_min": 1,
        "escala_max": 5,
        "etiqueta_min": "Muy vulnerable",
        "etiqueta_max": "Totalmente preparado",
        "control_iso": "A.3.17",
    },
    {
        "id": "p4",
        "tipo": "opcion_multiple",
        "pregunta": "Ante una solicitud de acceso a datos personales, ¿cuál es la primera acción correcta?",
        "opciones": [
            "Verificar la identidad del titular y registrar la solicitud",
            "Enviar la información por correo sin validar",
            "Ignorar la solicitud hasta el siguiente semestre",
            "Compartirla con otro usuario para agilizar",
        ],
        "respuesta_correcta": "Verificar la identidad del titular y registrar la solicitud",
        "control_iso": "A.3.17",
    },
    {
        "id": "p5",
        "tipo": "opcion_multiple",
        "pregunta": "¿Qué principio exige tratar solo los datos necesarios para la finalidad declarada?",
        "opciones": ["Minimización de datos", "Consentimiento tácito", "Retención indefinida", "Transferencia libre"],
        "respuesta_correcta": "Minimización de datos",
        "control_iso": "A.3.17",
    },
]

EVENT_SPECS = [
    ("Taller obligatorio: Ley N° 29733 y protección de datos", -20, 90, "Capacitación sobre principios, consentimiento y obligaciones de la Ley N° 29733.", "docentes_admin", "Auditorio Físico UNSA"),
    ("Webinar: Phishing y ingeniería social en el entorno universitario", -10, 60, "Buenas prácticas para detectar correos fraudulentos y proteger credenciales institucionales.", "docentes_admin", "Google Meet UNSA"),
    ("Simulacro: Reporte de brechas en 24 horas", 5, 45, "Ejercicio práctico de identificación y notificación de incidentes de privacidad.", "todos", "Google Meet UNSA"),
    ("Inducción PIMS para nuevos ingresantes", 3, 60, "Presentación del PIMS, cursos obligatorios y responsabilidades del personal nuevo.", "todos", "Google Meet UNSA"),
    ("Comité de Privacidad - Revisión trimestral", 12, 90, "Revisión de KPIs, brechas de competencia y evidencias para auditoría.", "jefes", "Sala de Consejo - Rectorado"),
    ("Taller de derechos ARCO para mesa de partes", 20, 60, "Procedimiento de atención de solicitudes de acceso, rectificación, cancelación y oposición.", "administrativos", "Google Meet UNSA"),
    ("Capacitación ISO 27701 para jefaturas", -40, 120, "Gobierno del PIMS, controles del Anexo A y supervisión de competencias.", "jefes", "Auditorio Físico UNSA"),
    ("Evaluación de concienciación 2026-I", 30, 45, "Aplicación de la evaluación institucional de concienciación en privacidad.", "todos", "Google Meet UNSA"),
]

AUDIT_ACTIONS = [
    ("login", {"resultado": "exitoso"}),
    ("consultar_estado_formacion", {"modulo": "formacion"}),
    ("gestionar_alta_formacion", {"modulo": "lms"}),
    ("generar_certificado", {"modulo": "evidencias"}),
    ("enviar_correo_masivo", {"modulo": "correos"}),
    ("crear_formulario_capacitacion", {"modulo": "formularios"}),
    ("programar_evento_calendario", {"modulo": "calendario"}),
    ("generar_diagnostico_ia_brechas", {"modulo": "brechas"}),
    ("generar_diagnostico_ia_heatmap", {"modulo": "heatmap"}),
    ("generar_diagnostico_ia_radar", {"modulo": "radar"}),
    ("consultar_matriz_brechas", {"modulo": "brechas"}),
    ("descargar_certificado", {"modulo": "evidencias"}),
]
