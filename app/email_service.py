import os
import smtplib
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from typing import Any, Dict
from dotenv import load_dotenv

load_dotenv()

SMTP_SERVER = os.getenv("SMTP_SERVER", "smtp.gmail.com")
SMTP_PORT = int(os.getenv("SMTP_PORT", "587"))
SMTP_USER = os.getenv("SMTP_USER", "")
SMTP_PASSWORD = os.getenv("SMTP_PASSWORD", "")
SMTP_FROM_NAME = os.getenv("SMTP_FROM_NAME", "MediBot - Centro de Salud")


def enviar_correo_confirmacion(datos_turno: Dict[str, Any]) -> Dict[str, Any]:
    """Envía el correo electrónico de confirmación y recordatorio de cita vía SMTP."""
    if not SMTP_USER or not SMTP_PASSWORD or "tu_correo" in SMTP_USER:
        return {
            "ok": False,
            "mensaje": "Credenciales SMTP no configuradas en .env (envío omitido).",
        }

    destinatario = datos_turno["correo"]
    paciente = datos_turno["paciente"]
    especialidad = datos_turno["especialidad"]
    medico = datos_turno["medico"]
    fecha = datos_turno["fecha"]
    hora = datos_turno["hora"]
    turno_id = datos_turno.get("turno_id", "N/A")

    mensaje = MIMEMultipart("alternative")
    mensaje["Subject"] = f"Confirmación de Turno #{turno_id} - Centro de Salud Integral San Martín"
    mensaje["From"] = f"{SMTP_FROM_NAME} <{SMTP_USER}>"
    mensaje["To"] = destinatario

    cuerpo_html = f"""
    <html>
      <body style="font-family: Arial, sans-serif; color: #1f2937; line-height: 1.5;">
        <div style="max-width: 560px; margin: auto; border: 1px solid #e5e7eb; border-radius: 8px; padding: 20px;">
          <h2 style="color: #0f766e; margin-top: 0;">Confirmación de Cita Médica</h2>
          <p>Hola <strong>{paciente}</strong>,</p>
          <p>Tu cita ha sido programada automáticamente a través de <strong>MediBot</strong>:</p>
          <table style="width: 100%; border-collapse: collapse; margin: 16px 0;">
            <tr><td style="padding: 6px; font-weight: bold;">Código de turno:</td><td style="padding: 6px;">#{turno_id}</td></tr>
            <tr><td style="padding: 6px; font-weight: bold;">Especialidad:</td><td style="padding: 6px;">{especialidad}</td></tr>
            <tr><td style="padding: 6px; font-weight: bold;">Médico asignado:</td><td style="padding: 6px;">{medico}</td></tr>
            <tr><td style="padding: 6px; font-weight: bold;">Fecha y hora:</td><td style="padding: 6px;">{fecha} a las {hora}</td></tr>
            <tr><td style="padding: 6px; font-weight: bold;">Dirección:</td><td style="padding: 6px;">Av. Grau 1450, Cercado de Lima</td></tr>
          </table>
          <p style="background: #f0fdfa; padding: 10px; border-left: 4px solid #0f766e;">
            <strong>Recordatorio:</strong> Presenta tu DNI físico o digital y acude 15 minutos antes de la hora programada.
          </p>
        </div>
      </body>
    </html>
    """

    mensaje.attach(MIMEText(cuerpo_html, "html", "utf-8"))

    try:
        with smtplib.SMTP(SMTP_SERVER, SMTP_PORT, timeout=15) as server:
            server.ehlo()
            server.starttls()
            server.login(SMTP_USER, SMTP_PASSWORD)
            server.sendmail(SMTP_USER, destinatario, mensaje.as_string())
        return {"ok": True, "mensaje": f"Correo enviado a {destinatario}."}
    except Exception as exc:
        return {"ok": False, "mensaje": f"Error al enviar correo SMTP: {exc}"}


if __name__ == "__main__":
    turno_demo = {
        "turno_id": 101,
        "paciente": "Gonzalo Raya",
        "correo": SMTP_USER,
        "especialidad": "Medicina General",
        "medico": "Dr. Carlos Mendoza",
        "fecha": "2026-12-15",
        "hora": "10:00",
    }
    print(enviar_correo_confirmacion(turno_demo))