from unittest.mock import patch
import pytest
from app import automation, database
from app.ai_service import construir_system_prompt
from app.whatsapp_service import formatear_chat_id


@pytest.fixture
def temp_db(tmp_path, monkeypatch):
    """Crea una base de datos SQLite aislada para cada prueba."""
    db_file = tmp_path / "test_medibot.db"
    monkeypatch.setattr(database, "DB_PATH", str(db_file))
    database.init_db()
    return db_file


def test_inicializacion_y_datos_simulados(temp_db):
    turnos = database.listar_turnos()
    assert len(turnos) == 10
    metricas = database.obtener_metricas()
    assert metricas["total_turnos"] == 10


def test_registro_y_bloqueo_doble_reserva(temp_db):
    # Cardiología solo tiene 1 médico (Dr. Andrés Valverde); el segundo intento debe rechazarse
    res1 = database.registrar_turno(
        nombre_paciente="Paciente Uno",
        correo="uno@test.com",
        telefono="987654321",
        especialidad="Cardiología",
        fecha="2026-12-20",
        hora="09:00",
        canal="Web",
    )
    assert res1["ok"] is True

    res2 = database.registrar_turno(
        nombre_paciente="Paciente Dos",
        correo="dos@test.com",
        telefono="912345678",
        especialidad="Cardiología",
        fecha="2026-12-20",
        hora="09:00",
        canal="Web",
    )
    assert res2["ok"] is False
    assert "No hay cupos libres" in res2["mensaje"]


def test_formateo_numero_whatsapp():
    assert formatear_chat_id("987654321") == "51987654321@c.us"
    assert formatear_chat_id("+51 987-654-321") == "51987654321@c.us"


def test_prompt_sistema_con_delimitadores():
    prompt = construir_system_prompt("Horario: Lunes a sábado")
    assert "MediBot" in prompt
    assert "<contexto>" in prompt
    assert "</contexto>" in prompt
    assert "emergencias" in prompt.lower()


@patch("app.automation.notificar_turno_whatsapp")
@patch("app.automation.enviar_correo_confirmacion")
@patch("app.automation.procesar_mensaje")
def test_flujo_chat_agendamiento_automatizado(
    mock_ia, mock_email, mock_wsp, temp_db
):
    mock_ia.return_value = {
        "intencion": "solicitud_turno",
        "respuesta": "Procesando...",
        "datos_turno": {
            "intencion": "solicitud_turno",
            "nombre": "Valeria Gómez",
            "especialidad": "Pediatría",
            "fecha": "2026-12-21",
            "hora": "10:00",
            "correo": "valeria@test.com",
            "telefono": "999888777",
        },
    }
    mock_email.return_value = {"ok": True, "mensaje": "Correo enviado."}
    mock_wsp.return_value = {"ok": True, "mensaje": "WhatsApp enviado."}

    resultado = automation.gestionar_mensaje_chat(
        "Quiero cita en Pediatría el 2026-12-21 a las 10:00"
    )

    assert resultado["agendamiento"]["ok"] is True
    assert resultado["tiempo_segundos"] < 60
    assert "Valeria Gómez" in resultado["respuesta"]
    mock_email.assert_called_once()
    mock_wsp.assert_called_once()