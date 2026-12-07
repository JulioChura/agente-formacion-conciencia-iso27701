import os
import hashlib
import uuid
import logging
from datetime import datetime
import smtplib
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
import httpx
from config import SMTP_HOST, SMTP_PORT, SMTP_USER, SMTP_PASSWORD, SMTP_FROM_EMAIL, RESEND_API_KEY, G1_MAIL_SEND_ENABLED
from db import get_db_connection, registrar_audit

logger = logging.getLogger("mcp_correo")

REAL_UNSA_WHITELIST = {
    "jchuraaca@unsa.edu.pe",
}


def _es_correo_sintetico_unsa(email: str) -> bool:
    """
    Evita rebotes SMTP contra direcciones sintéticas ficticias (@unsa.edu.pe),
    manteniendo envío físico real 100% habilitado para correos reales (Gmail/Hotmail/etc.)
    y cuentas reales en lista blanca (ej. jchuraaca@unsa.edu.pe).
    """
    em = (email or "").strip().lower()
    if em in REAL_UNSA_WHITELIST:
        return False
    return em.endswith("@unsa.edu.pe")

def _smtp_credenciales_validas() -> bool:
    u = (SMTP_USER or "").strip()
    p = (SMTP_PASSWORD or "").strip()
    if not (u and p):
        return False
    if "tu_correo" in u.lower() or "tu_contrase" in p.lower() or "ejemplo" in u.lower():
        return False
    try:
        u.encode("ascii")
        p.encode("ascii")
    except UnicodeEncodeError:
        return False
    return True


def _despachar_resend_real(destinatario_email: str, asunto: str, cuerpo: str, remitente_email: str) -> tuple[bool, str | None]:
    """
    Despacha correo real mediante Resend API.
    """
    if not RESEND_API_KEY:
        return False, "RESEND_API_KEY no configurada"
    try:
        dest_envio = destinatario_email
        with httpx.Client(timeout=10.0) as client:
            resp = client.post(
                "https://api.resend.com/emails",
                headers={
                    "Authorization": f"Bearer {RESEND_API_KEY}",
                    "Content-Type": "application/json"
                },
                json={
                    "from": "UNSA Formacion y Privacidad <onboarding@resend.dev>",
                    "to": [dest_envio],
                    "reply_to": remitente_email,
                    "subject": asunto,
                    "text": cuerpo
                }
            )
            if resp.status_code in (200, 201):
                logger.info(f"[Resend] Correo entregado exitosamente a {dest_envio}")
                print(f" -> [Resend API] Correo entregado fisicamente a {dest_envio}!")
                return True, None
            err_msg = f"Resend {resp.status_code}: {resp.text}"
            logger.warning(f"[Resend] {err_msg}")
            print(f" -> [Resend API] {err_msg}")
            return False, err_msg
    except Exception as e:
        logger.warning(f"[Resend] Excepcion: {e}")
        return False, str(e)


def _despachar_smtp_real(destinatario_email: str, asunto: str, cuerpo: str, remitente_email: str) -> tuple[bool, str | None]:
    """
    Intenta el despacho físico mediante servidor SMTP (ej. Gmail gratuito con App Password).
    """
    if not _smtp_credenciales_validas():
        return False, "SMTP_USER / SMTP_PASSWORD no configurados con cuenta y App Password reales en backend/.env"
    try:
        msg = MIMEMultipart()
        # Usar SMTP_USER como From real evita rechazos DMARC al enviar desde Gmail hacia dominios externos
        from_addr = SMTP_USER if "@" in (SMTP_USER or "") else remitente_email
        msg['From'] = f"UNSA PIMS <{from_addr}>"
        if remitente_email and remitente_email != from_addr:
            msg['Reply-To'] = remitente_email
        msg['To'] = destinatario_email
        msg['Subject'] = asunto
        msg.attach(MIMEText(cuerpo, 'plain', 'utf-8'))

        server = smtplib.SMTP(SMTP_HOST, SMTP_PORT, timeout=12)
        server.starttls()
        server.login(SMTP_USER, SMTP_PASSWORD)
        server.send_message(msg)
        server.quit()
        logger.info(f"[SMTP REAL] Correo despachado físicamente a {destinatario_email}")
        print(f" -> [SMTP REAL] Correo entregado con exito a la bandeja de {destinatario_email}")
        return True, None
    except Exception as e:
        logger.warning(f"[SMTP REAL] Fallo entrega SMTP a {destinatario_email}: {e}")
        print(f" -> [SMTP REAL] Error de entrega SMTP a {destinatario_email}: {e}")
        return False, str(e)

def enviar_correo(
    destinatarios: list[dict | str],
    asunto: str,
    cuerpo: str,
    remitente_id: str = "admin",
    lote_id: str = None,
    cuerpos_personalizados: dict[str, str] | None = None,
) -> dict:
    """
    MCP Correo:
    1. Si RESEND_API_KEY o SMTP están configurados en .env, envía el correo físico real a la bandeja.
    2. Registra siempre en SQLite `correos_enviados` con hash SHA256 y en `audit_log` para ISO 27701.
    """
    if not lote_id:
        lote_id = f"lote_{uuid.uuid4().hex[:8]}"

    # Hash SHA256 del contenido base
    contenido_hash = hashlib.sha256(f"{asunto}||{cuerpo}".encode("utf-8")).hexdigest()
    now = datetime.now().isoformat()
    anio_actual = datetime.now().year

    enviados_count = 0
    fisico_enviados = 0
    fisico_errores = []
    detalles_envio = []

    with get_db_connection() as conn:
        # Resolver correo del remitente (admin)
        rem_row = conn.execute("SELECT email, nombre FROM usuarios WHERE id = ?", (remitente_id,)).fetchone()
        remitente_email = (rem_row["email"] if rem_row and rem_row["email"] else SMTP_FROM_EMAIL) or "jchuraaca@unsa.edu.pe"

        print("\n" + "="*50)
        print(f"[MCP Correo] INICIANDO ENVIO (Lote: {lote_id})")
        print(f"De: {remitente_email} (ID: {remitente_id})")
        print(f"Asunto: {asunto}")
        print(f"Cuerpo:\n{cuerpo}")
        print("="*50)

        for dest in destinatarios:
            if isinstance(dest, dict):
                d_id = dest.get("id")
                d_email = dest.get("email")
                d_nombre = dest.get("nombre")
            else:
                d_id = str(dest)
                d_email = None
                d_nombre = str(dest)

            # Buscar email real en la base de datos si no venía en el diccionario
            if not d_email or "@" not in d_email:
                row = conn.execute("SELECT email, nombre FROM usuarios WHERE id = ?", (d_id,)).fetchone()
                if row and row["email"]:
                    d_email = row["email"]
                    d_nombre = d_nombre or row["nombre"]
                else:
                    d_email = f"{d_id}@unsa.edu.pe" if "@" not in str(d_id) else str(d_id)

            cuerpo_final = cuerpo
            if cuerpos_personalizados:
                cuerpo_final = (
                    cuerpos_personalizados.get(d_id)
                    or cuerpos_personalizados.get(d_email)
                    or cuerpo_final
                )
            if "{nombre}" in cuerpo_final:
                cuerpo_final = cuerpo_final.replace("{nombre}", d_nombre or str(d_id))

            hash_item = hashlib.sha256(f"{asunto}||{d_email}||{cuerpo_final}".encode("utf-8")).hexdigest()
            correo_id = f"mail_{uuid.uuid4().hex[:10]}"
            conn.execute(
                """
                INSERT INTO correos_enviados (
                    id, lote_id, remitente_user_id, destinatario_user_id,
                    destinatario_email, asunto, cuerpo, enviado_at, hash_sha256, periodo_anio
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (correo_id, lote_id, remitente_id, d_id, d_email, asunto, cuerpo_final, now, hash_item, anio_actual)
            )
            enviados_count += 1
            detalles_envio.append({"id": correo_id, "destinatario": d_email})
            print(f" -> [DB] Registrado en base de datos para {d_email} (ID: {correo_id})")

            # Despacho físico real: prioriza SMTP Gmail gratuito (sin límites de trial Resend)
            skip_synthetic = os.getenv("SMTP_SKIP_SYNTHETIC", "true").lower() == "true"
            if not G1_MAIL_SEND_ENABLED:
                # Modo seguro (G1_MAIL_SEND_ENABLED=false): evidencia en BD con SHA-256, sin SMTP ni Resend.
                print(f" -> [SAFE MODE] Envio fisico deshabilitado: {d_email} registrado solo en BD.")
            elif skip_synthetic and _es_correo_sintetico_unsa(d_email):
                print(f" -> [SMTP] Dirección sintética de prueba ({d_email}): registrada en BD sin rebote SMTP.")
            else:
                entregado, smtp_err = _despachar_smtp_real(
                    destinatario_email=d_email,
                    asunto=asunto,
                    cuerpo=cuerpo_final,
                    remitente_email=remitente_email,
                )
                if entregado:
                    fisico_enviados += 1
                else:
                    ok_resend, resend_err = _despachar_resend_real(
                        destinatario_email=d_email,
                        asunto=asunto,
                        cuerpo=cuerpo_final,
                        remitente_email=remitente_email,
                    )
                    if ok_resend:
                        fisico_enviados += 1
                    else:
                        fisico_errores.append(f"{d_email}: {smtp_err or resend_err}")

    print(f"[MCP Correo] Total enviados: {enviados_count}\n" + "="*50 + "\n")

    # Registro en audit log
    registrar_audit(
        user_id=remitente_id,
        accion="correo_mock",
        detalle={
            "lote_id": lote_id,
            "total_destinatarios": enviados_count,
            "envio_fisico_habilitado": G1_MAIL_SEND_ENABLED,
            "asunto": asunto,
            "hash_sha256": contenido_hash
        }
    )

    return {
        "status": "success",
        "lote_id": lote_id,
        "total": len(destinatarios),
        "enviados": enviados_count,
        "fisico_enviados": fisico_enviados,
        "fisico_errores": fisico_errores,
        "fallidos": 0,
        "envio_fisico_habilitado": G1_MAIL_SEND_ENABLED,
        "hash_sha256": contenido_hash,
        "detalles": detalles_envio
    }
