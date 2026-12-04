from typing import List, Optional
from pydantic import BaseModel, Field


class EventoDatosPIMS(BaseModel):
    referencia_id: str = Field(..., description="ID del incidente (G8), hallazgo (Auditoría) o riesgo")
    periodo_anio: int = 2026
    severidad: str = "ALTA"
    riesgo_escala_iso: Optional[int] = Field(default=None, ge=0, le=4, description="Escala C+P (0-2 aceptable, 3-4 inaceptable)")
    controles_iso: List[str] = Field(default_factory=lambda: ["A.3.17", "A.3.11"])
    unidad_afectada: Optional[str] = "Toda la UNSA"
    estamentos_objetivo: List[str] = Field(default_factory=lambda: ["administrativo", "docente"])
    lecciones_aprendidas: str = Field(..., description="Descripción anonimizada sin PII")
    causa_raiz_humana: Optional[str] = None


class EventoSolicitudPIMS(BaseModel):
    accion: str = "proponer_plan_y_preparar_evaluacion"
    generar_formulario: bool = True
    plazo_cierre_dias: int = 15


class EventoPIMSInput(BaseModel):
    schema_version: str = "1.0"
    trace_id: str = "flow_pims_001"
    origen_agente: str = "G8_incidentes_brechas"
    tipo_evento: str = "incidente_lecciones_aprendidas"
    datos: EventoDatosPIMS
    solicitud: EventoSolicitudPIMS = Field(default_factory=EventoSolicitudPIMS)


class ResponderFormularioRequest(BaseModel):
    token: Optional[str] = None
    respuestas: dict = Field(default_factory=dict)


class RegistrarAsistenciaRequest(BaseModel):
    user_id: Optional[str] = None
    token: Optional[str] = None
    estado: str = "asistio"
