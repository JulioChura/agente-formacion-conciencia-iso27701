import random
from typing import Any, Dict, List, Optional, Sequence

# Banco institucional verificado (Ley N° 29733, D.S. 003-2013-JUS, D.S. 016-2024-JUS, ISO/IEC 27701:2025)
VERIFIED_QUESTION_BANK: List[Dict[str, Any]] = [
    {
        "id": "qb_brecha_24h",
        "tema": "brechas_24h",
        "control_iso": "A.3.11",
        "curso_id": "f004",
        "estamentos": ["todos", "docente", "administrativo", "jefe", "admin", "auditor"],
        "tipo": "opcion_multiple",
        "pregunta": "Según el D.S. 016-2024-JUS y la Directiva CSIRT, ¿cuál es el plazo máximo para notificar una brecha de datos personales que afecte derechos de los titulares?",
        "opciones": ["Dentro de las 24 horas de conocido el incidente", "Hasta 7 días calendario después", "Al finalizar el semestre académico", "Solo en la auditoría anual"],
        "respuesta_correcta": "Dentro de las 24 horas de conocido el incidente",
    },
    {
        "id": "qb_brecha_primer_paso",
        "tema": "brechas_24h",
        "control_iso": "A.3.11",
        "curso_id": "f004",
        "estamentos": ["todos", "docente", "administrativo", "jefe", "admin"],
        "tipo": "opcion_multiple",
        "pregunta": "Si un docente extravía una laptop institucional con nóminas de estudiantes sin cifrar, ¿qué debe hacer de inmediato?",
        "opciones": [
            "Reportar de inmediato al DPO y a Seguridad de la Información sin esperar confirmación informal",
            "Esperar una semana para ver si aparece el equipo",
            "Formatear su cuenta personal y no informar a nadie",
            "Publicar la lista de afectados en redes sociales",
        ],
        "respuesta_correcta": "Reportar de inmediato al DPO y a Seguridad de la Información sin esperar confirmación informal",
    },
    {
        "id": "qb_arco_sigla",
        "tema": "arco",
        "control_iso": "A.3.17",
        "curso_id": "f005",
        "estamentos": ["todos", "administrativo", "jefe", "admin", "docente"],
        "tipo": "opcion_multiple",
        "pregunta": "Bajo la Ley N° 29733 y la ISO/IEC 27701:2025, ¿qué cuatro derechos comprende la sigla ARCO?",
        "opciones": [
            "Acceso, Rectificación, Cancelación y Oposición",
            "Autorización, Registro, Control y Operación",
            "Almacenamiento, Respaldo, Cifrado y Organización",
            "Auditoría, Retención, Confidencialidad y Omisión",
        ],
        "respuesta_correcta": "Acceso, Rectificación, Cancelación y Oposición",
    },
    {
        "id": "qb_arco_plazo_acceso",
        "tema": "arco",
        "control_iso": "A.3.17",
        "curso_id": "f005",
        "estamentos": ["administrativo", "jefe", "admin", "auditor"],
        "tipo": "opcion_multiple",
        "pregunta": "Conforme al Reglamento de la Ley N° 29733 (D.S. 003-2013-JUS), ¿cuál es el plazo legal máximo para atender una solicitud de derecho de Acceso tras verificar al titular?",
        "opciones": [
            "20 días hábiles",
            "90 días calendario",
            "5 días hábiles únicamente para docentes",
            "No existe plazo legal establecido",
        ],
        "respuesta_correcta": "20 días hábiles",
    },
    {
        "id": "qb_arco_verificacion",
        "tema": "arco",
        "control_iso": "A.3.17",
        "curso_id": "f005",
        "estamentos": ["todos", "administrativo", "jefe", "docente"],
        "tipo": "opcion_multiple",
        "pregunta": "Ante una solicitud presencial o virtual de Acceso o Rectificación de datos en ventanilla UNSA, ¿cuál es el primer paso obligatorio?",
        "opciones": [
            "Verificar la identidad del titular y registrar formalmente la solicitud con fecha",
            "Enviar la información al primer correo que escriba sin validar identidad",
            "Derivar la solicitud verbalmente sin dejar registro",
            "Responder únicamente si existe orden judicial",
        ],
        "respuesta_correcta": "Verificar la identidad del titular y registrar formalmente la solicitud con fecha",
    },
    {
        "id": "qb_phishing_indicador",
        "tema": "phishing",
        "control_iso": "A.3.17",
        "curso_id": "f003",
        "estamentos": ["todos", "docente", "administrativo", "jefe", "admin"],
        "tipo": "opcion_multiple",
        "pregunta": "Recibes un correo urgente supuestamente de 'Soporte Rectorado' desde un dominio externo pidiendo ingresar tu clave institucional en un enlace acortado. ¿Cuál es la acción correcta?",
        "opciones": [
            "No abrir el enlace ni ingresar credenciales, y reportar el intento de phishing al canal oficial",
            "Ingresar con una contraseña antigua para probar si el sitio es real",
            "Reenviar el correo a todos tus colegas para preguntar si es cierto",
            "Responder al remitente pidiendo su DNI",
        ],
        "respuesta_correcta": "No abrir el enlace ni ingresar credenciales, y reportar el intento de phishing al canal oficial",
    },
    {
        "id": "qb_phishing_correo_pii",
        "tema": "phishing",
        "control_iso": "A.3.17",
        "curso_id": "f003",
        "estamentos": ["todos", "docente", "administrativo", "jefe"],
        "tipo": "opcion_multiple",
        "pregunta": "Al enviar comunicados masivos por correo electrónico a postulantes o estudiantes con datos personales, ¿qué práctica previene fugas de PII?",
        "opciones": [
            "Usar envío individualizado o Copia Oculta (CCO/BCC) y adjuntos cifrados con control de acceso",
            "Colocar todas las direcciones y DNI visibles en el campo 'Para'",
            "Subir la hoja Excel a un enlace público sin contraseña",
            "Enviar los datos mediante grupos abiertos de mensajería",
        ],
        "respuesta_correcta": "Usar envío individualizado o Copia Oculta (CCO/BCC) y adjuntos cifrados con control de acceso",
    },
    {
        "id": "qb_ley_minimizacion",
        "tema": "minimizacion",
        "control_iso": "A.3.17",
        "curso_id": "f001",
        "estamentos": ["todos", "docente", "administrativo", "jefe", "admin", "auditor"],
        "tipo": "opcion_multiple",
        "pregunta": "¿Qué principio de la Ley N° 29733 y la ISO/IEC 27701 exige recopilar y tratar únicamente los datos personales estrictamente necesarios para la finalidad declarada?",
        "opciones": [
            "Principio de Proporcionalidad / Minimización de datos",
            "Principio de Conservación Indefinida",
            "Principio de Transferencia Irrestricta",
            "Principio de Publicidad Automática",
        ],
        "respuesta_correcta": "Principio de Proporcionalidad / Minimización de datos",
    },
    {
        "id": "qb_ley_datos_sensibles",
        "tema": "consentimiento",
        "control_iso": "A.3.17",
        "curso_id": "f001",
        "estamentos": ["todos", "docente", "administrativo", "jefe"],
        "tipo": "opcion_multiple",
        "pregunta": "En la Ley N° 29733, ¿qué requisito aplica para tratar datos sensibles (como diagnósticos médicos de Bienestar Universitario o datos biométricos)?",
        "opciones": [
            "Consentimiento expreso y por escrito del titular (salvo excepción legal específica) y medidas reforzadas",
            "Basta el silencio administrativo o un aviso genérico sin aceptación",
            "Se pueden publicar en actas abiertas para transparencia académica",
            "Solo requieren autorización verbal del coordinador",
        ],
        "respuesta_correcta": "Consentimiento expreso y por escrito del titular (salvo excepción legal específica) y medidas reforzadas",
    },
    {
        "id": "qb_docente_actas_investigacion",
        "tema": "custodia_pii",
        "control_iso": "A.3.17",
        "curso_id": "f003",
        "estamentos": ["docente", "jefe", "todos"],
        "tipo": "opcion_multiple",
        "pregunta": "En proyectos de investigación o publicación de notas por docentes universitarios, ¿cómo debe manejarse la información que identifica a estudiantes o pacientes?",
        "opciones": [
            "Aplicar anonimización o seudonimización antes de compartir o publicar conjuntos de datos",
            "Publicar el DNI y nombre completo en listados públicos de libre descarga",
            "Guardar los expedientes clínicos en cuentas personales sin cifrado",
            "Compartir la base completa con terceros sin convenio ni DPA",
        ],
        "respuesta_correcta": "Aplicar anonimización o seudonimización antes de compartir o publicar conjuntos de datos",
    },
    {
        "id": "qb_retencion_supresion",
        "tema": "retencion",
        "control_iso": "A.3.20",
        "curso_id": "f001",
        "estamentos": ["administrativo", "jefe", "admin", "auditor", "todos"],
        "tipo": "opcion_multiple",
        "pregunta": "Según el control A.3.20 de ISO/IEC 27701 y el Principio de Calidad de la Ley N° 29733, ¿qué debe hacerse cuando expira el plazo de conservación y la finalidad de un expediente con PII?",
        "opciones": [
            "Proceder a la eliminación segura, borrado certificado o anonimización irreversible según tabla de retención",
            "Mantener copias indefinidas en USB personales por si se necesitan luego",
            "Trasladar el archivo sin control a carpetas compartidas generales",
            "Vender o ceder los registros antiguos a proveedores externos",
        ],
        "respuesta_correcta": "Proceder a la eliminación segura, borrado certificado o anonimización irreversible según tabla de retención",
    },
    {
        "id": "qb_clausula72_evidencia",
        "tema": "gobierno_pims",
        "control_iso": "Cláusula 7.2",
        "curso_id": "f002",
        "estamentos": ["jefe", "admin", "auditor", "todos"],
        "tipo": "opcion_multiple",
        "pregunta": "¿Qué exige la Cláusula 7.2 de la ISO/IEC 27701:2025 respecto a la competencia del personal con roles sobre PII?",
        "opciones": [
            "Asegurar formación adecuada, evaluar su eficacia y conservar información documentada como evidencia",
            "Dictar una charla introductoria sin tomar evaluación ni guardar registros",
            "Capacitar únicamente al área de TI excluyendo a docentes y mesa de partes",
            "Reemplazar toda evaluación por una declaración jurada informal",
        ],
        "respuesta_correcta": "Asegurar formación adecuada, evaluar su eficacia y conservar información documentada como evidencia",
    },
    {
        "id": "qb_escala_confianza",
        "tema": "autopercepcion",
        "control_iso": "A.3.17",
        "curso_id": "f003",
        "estamentos": ["todos", "docente", "administrativo", "jefe", "admin", "auditor"],
        "tipo": "escala",
        "pregunta": "¿Qué tan preparado se considera para aplicar estos controles de privacidad y reportar un incidente antes de 24 horas?",
        "escala_min": 1,
        "escala_max": 5,
        "etiqueta_min": "Muy vulnerable",
        "etiqueta_max": "Totalmente preparado",
    },
]


def mezclar_opciones_preguntas(preguntas: Sequence[Dict[str, Any]], seed_key: Optional[str] = None) -> List[Dict[str, Any]]:
    """
    Devuelve una copia de las preguntas mezclando aleatoriamente las opciones
    para evitar que la respuesta correcta quede siempre en la primera posición.
    """
    rng = random.Random(str(seed_key)) if seed_key is not None else random.Random()
    resultado: List[Dict[str, Any]] = []

    for idx, q in enumerate(preguntas):
        item = dict(q)
        item.setdefault("id", f"p{idx + 1}")
        opciones = item.get("opciones")
        if isinstance(opciones, list) and len(opciones) > 1:
            ops = [str(o) for o in opciones]
            rng.shuffle(ops)
            # Evitar por defecto que la correcta quede en índice 0 si hay alternativas y no se fuerza orden
            correcta = str(item.get("respuesta_correcta") or "")
            if correcta and len(ops) >= 3 and ops[0] == correcta and seed_key is not None:
                swap_idx = 1 + (rng.randrange(len(ops) - 1))
                ops[0], ops[swap_idx] = ops[swap_idx], ops[0]
            item["opciones"] = ops
        resultado.append(item)
    return resultado


def obtener_preguntas_para_formulario(
    estamento: Optional[str] = None,
    curso_id: Optional[str] = None,
    seed_key: Optional[str] = None,
    total_gradables: int = 4,
    incluir_escala: bool = True,
) -> List[Dict[str, Any]]:
    """Selecciona preguntas verificadas según estamento/curso y mezcla el orden de opciones."""
    rng = random.Random(str(seed_key)) if seed_key is not None else random.Random()
    gradables = [q for q in VERIFIED_QUESTION_BANK if q.get("tipo") == "opcion_multiple"]
    escalas = [q for q in VERIFIED_QUESTION_BANK if q.get("tipo") == "escala"]

    def puntaje_relevancia(q: Dict[str, Any]) -> int:
        score = 0
        if curso_id and q.get("curso_id") == curso_id:
            score += 4
        if estamento and estamento in (q.get("estamentos") or []):
            score += 3
        elif "todos" in (q.get("estamentos") or []):
            score += 1
        return score

    # Ordenar con jitter determinístico dentro del mismo nivel de relevancia
    candidatos = sorted(
        gradables,
        key=lambda q: (-puntaje_relevancia(q), rng.random()),
    )
    elegidas = candidatos[:max(1, total_gradables)]
    if incluir_escala and escalas:
        elegidas.append(escalas[0])

    return mezclar_opciones_preguntas(elegidas, seed_key=seed_key or "default_form")


def generar_preguntas_nivelacion(
    fallos_detalle: List[Dict[str, Any]],
    estamento: Optional[str] = None,
    curso_id: Optional[str] = None,
    seed_key: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Construye un test de refuerzo dirigido exactamente a los controles/temas
    donde el usuario falló en la evaluación previa, priorizando preguntas nuevas.
    """
    ids_fallados = {str(d.get("pregunta_id") or "") for d in fallos_detalle if d.get("es_correcta") is False}
    controles_fallados = {str(d.get("control_iso") or "") for d in fallos_detalle if d.get("es_correcta") is False and d.get("control_iso")}

    # Inferir temas a partir de ids o texto de preguntas falladas
    temas_fallados = set()
    by_id = {q["id"]: q for q in VERIFIED_QUESTION_BANK}
    for d in fallos_detalle:
        if d.get("es_correcta") is not False:
            continue
        qid = str(d.get("pregunta_id") or "")
        if qid in by_id:
            temas_fallados.add(by_id[qid]["tema"])
        ptxt = (d.get("pregunta") or "").lower()
        if any(w in ptxt for w in ("24", "brecha", "extrav", "incidente", "a.3.11")):
            temas_fallados.add("brechas_24h")
        if any(w in ptxt for w in ("arco", "rectific", "acceso", "ventanilla")):
            temas_fallados.add("arco")
        if any(w in ptxt for w in ("phishing", "correo", "enlace", "cco")):
            temas_fallados.add("phishing")
        if any(w in ptxt for w in ("minimiz", "proporcional", "necesarios")):
            temas_fallados.add("minimizacion")
        if any(w in ptxt for w in ("sensibl", "consentimiento")):
            temas_fallados.add("consentimiento")
        if any(w in ptxt for w in ("retenc", "conserv", "supresi", "borrado")):
            temas_fallados.add("retencion")

    gradables = [q for q in VERIFIED_QUESTION_BANK if q.get("tipo") == "opcion_multiple"]
    escalas = [q for q in VERIFIED_QUESTION_BANK if q.get("tipo") == "escala"]

    # Prioridad: mismo tema/control fallado Y pregunta distinta a la ya respondida mal
    def prioridad(q: Dict[str, Any]):
        mismo_tema = 1 if q["tema"] in temas_fallados else 0
        mismo_control = 1 if q["control_iso"] in controles_fallados else 0
        es_nueva = 1 if q["id"] not in ids_fallados else 0
        mismo_est = 1 if (estamento and estamento in (q.get("estamentos") or [])) else 0
        mismo_curso = 1 if (curso_id and q.get("curso_id") == curso_id) else 0
        return (mismo_tema * 10 + mismo_control * 6 + es_nueva * 5 + mismo_est * 2 + mismo_curso)

    ordenadas = sorted(gradables, key=prioridad, reverse=True)
    elegidas = ordenadas[:4]
    if escalas:
        elegidas.append(escalas[0])

    preguntas_mezcladas = mezclar_opciones_preguntas(elegidas, seed_key=seed_key or "nivelacion")
    return {
        "temas_reforzados": sorted(temas_fallados) or ["competencias_pims_generales"],
        "controles_reforzados": sorted(controles_fallados) or ["A.3.17"],
        "preguntas": preguntas_mezcladas,
    }
