import { session, appPath } from './session';

// '' en standalone (proxy de vite.config.js); '/api/g1' en la plataforma multiagente (proxy aislado).
const API_BASE = (import.meta.env.VITE_API_BASE || '').replace(/\/$/, '');

function getHeaders() {
  const token = session.getToken();
  const headers = { 'Content-Type': 'application/json' };
  if (token) {
    headers['Authorization'] = `Bearer ${token}`;
  }
  return headers;
}

export const api = {
  async login(email, password) {
    const res = await fetch(`${API_BASE}/auth/login`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ email, password })
    });
    if (!res.ok) {
      const err = await res.json();
      throw new Error(err.detail || 'Error en inicio de sesión');
    }
    return res.json();
  },

  async getMe() {
    const res = await fetch(`${API_BASE}/auth/me`, {
      headers: getHeaders()
    });
    if (!res.ok) throw new Error('Sesión no válida');
    return res.json();
  },

  async getConversaciones() {
    const res = await fetch(`${API_BASE}/chat/conversaciones`, {
      headers: getHeaders()
    });
    if (!res.ok) throw new Error('Error obteniendo conversaciones');
    return res.json();
  },

  async crearConversacion(titulo = 'Nueva consulta') {
    const res = await fetch(`${API_BASE}/chat/conversaciones`, {
      method: 'POST',
      headers: getHeaders(),
      body: JSON.stringify({ titulo })
    });
    if (!res.ok) throw new Error('Error creando conversación');
    return res.json();
  },

  async getConversacion(id) {
    const res = await fetch(`${API_BASE}/chat/conversaciones/${id}`, {
      headers: getHeaders()
    });
    if (!res.ok) throw new Error('Error cargando mensajes de la conversación');
    return res.json();
  },

  async sendMessage(conversacionId, mensaje, { onToken, onApprovalRequired, onDone, onError }) {
    try {
      const response = await fetch(`${API_BASE}/chat`, {
        method: 'POST',
        headers: getHeaders(),
        body: JSON.stringify({
          conversacion_id: conversacionId,
          mensaje: mensaje
        })
      });

      if (response.status === 401) {
        session.clear();
        window.location.href = appPath('/login');
        throw new Error('Sesión no válida o expirada. Redirigiendo a inicio de sesión...');
      }

      if (!response.ok) {
        throw new Error(`Error HTTP: ${response.status}`);
      }

      const reader = response.body.getReader();
      const decoder = new TextDecoder('utf-8');
      let buffer = '';

      while (true) {
        const { value, done } = await reader.read();
        if (done) break;

        buffer += decoder.decode(value, { stream: true });
        const lines = buffer.split('\n\n');
        buffer = lines.pop() || '';

        for (const block of lines) {
          if (!block.trim()) continue;

          let eventType = 'message';
          let dataStr = '';

          const blockLines = block.split('\n');
          for (const line of blockLines) {
            if (line.startsWith('event: ')) {
              eventType = line.substring(7).trim();
            } else if (line.startsWith('data: ')) {
              dataStr = line.substring(6).trim();
            }
          }

          if (dataStr) {
            try {
              const parsed = JSON.parse(dataStr);
              if (eventType === 'token' && onToken) {
                onToken(parsed.content || '');
              } else if (eventType === 'approval_required' && onApprovalRequired) {
                onApprovalRequired(parsed);
              } else if (eventType === 'done' && onDone) {
                onDone(parsed);
              } else if (eventType === 'error' && onError) {
                onError(parsed.error || 'Error en agente');
              }
            } catch (e) {
              console.warn('Error parseando SSE data:', e, dataStr);
            }
          }
        }
      }

      if (onDone) onDone();
    } catch (err) {
      if (onError) onError(err.message || 'Error de conexión');
    }
  },

  async approveAction(conversacionId, actionId, approved) {
    const res = await fetch(`${API_BASE}/chat/approve`, {
      method: 'POST',
      headers: getHeaders(),
      body: JSON.stringify({
        conversacion_id: conversacionId,
        action_id: actionId,
        approved: approved
      })
    });
    if (!res.ok) {
      const err = await res.json();
      throw new Error(err.detail || 'Error procesando aprobación');
    }
    return res.json();
  },

  async getDashboardEstado() {
    const res = await fetch(`${API_BASE}/dashboard/estado`, {
      headers: getHeaders()
    });
    if (!res.ok) throw new Error('Error al cargar panel de estado');
    return res.json();
  },

  async getAdminCorreos() {
    const res = await fetch(`${API_BASE}/admin/correos`, {
      headers: getHeaders()
    });
    if (!res.ok) throw new Error('Error al consultar auditoría de correos');
    return res.json();
  },

  async getMatrizBrechas(rol = null, anio = null, sede = null) {
    const params = new URLSearchParams();
    if (rol) params.append('rol', rol);
    if (anio) params.append('anio', String(anio));
    if (sede && sede !== 'todas') params.append('sede', sede);
    const qs = params.toString() ? `?${params.toString()}` : '';
    const res = await fetch(`${API_BASE}/dashboard/brechas${qs}`, {
      headers: getHeaders()
    });
    if (!res.ok) throw new Error('Error al cargar la Matriz de Brechas');
    return res.json();
  },

  async diagnosticarBrechas(anio = null) {
    const qs = anio ? `?anio=${encodeURIComponent(anio)}` : '';
    const res = await fetch(`${API_BASE}/dashboard/brechas/diagnosticar${qs}`, {
      method: 'POST',
      headers: getHeaders()
    });
    if (!res.ok) {
      const err = await res.json().catch(() => ({}));
      throw new Error(err.detail || 'Error al ejecutar diagnóstico IA de brechas');
    }
    return res.json();
  },

  async getHeatmap(facultad = null, anio = null) {
    const params = new URLSearchParams();
    if (facultad) params.append('facultad', facultad);
    if (anio) params.append('anio', String(anio));
    const qs = params.toString() ? `?${params.toString()}` : '';
    const res = await fetch(`${API_BASE}/dashboard/heatmap${qs}`, {
      headers: getHeaders()
    });
    if (!res.ok) throw new Error('Error al cargar el Mapa de Calor');
    return res.json();
  },

  async diagnosticarHeatmap(anio = null) {
    const qs = anio ? `?anio=${encodeURIComponent(anio)}` : '';
    const res = await fetch(`${API_BASE}/dashboard/heatmap/diagnosticar${qs}`, {
      method: 'POST',
      headers: getHeaders()
    });
    if (!res.ok) {
      const err = await res.json().catch(() => ({}));
      throw new Error(err.detail || 'Error al ejecutar diagnóstico IA de mapa de calor');
    }
    return res.json();
  },

  async getRadar(estamento = null, facultad = null, anio = null) {
    const params = new URLSearchParams();
    if (estamento) params.append('estamento', estamento);
    if (facultad) params.append('facultad', facultad);
    if (anio) params.append('anio', String(anio));
    const qs = params.toString() ? `?${params.toString()}` : '';
    const res = await fetch(`${API_BASE}/dashboard/radar${qs}`, {
      headers: getHeaders()
    });
    if (!res.ok) throw new Error('Error al cargar el Radar de Cobertura');
    return res.json();
  },

  async diagnosticarRadar(anio = null) {
    const qs = anio ? `?anio=${encodeURIComponent(anio)}` : '';
    const res = await fetch(`${API_BASE}/dashboard/radar/diagnosticar${qs}`, {
      method: 'POST',
      headers: getHeaders()
    });
    if (!res.ok) {
      const err = await res.json().catch(() => ({}));
      throw new Error(err.detail || 'Error al ejecutar diagnóstico IA de radar');
    }
    return res.json();
  },

  async getFormularios(anio = null) {
    const qs = anio ? `?anio=${encodeURIComponent(anio)}` : '';
    const res = await fetch(`${API_BASE}/formularios${qs}`, {
      headers: getHeaders()
    });
    if (!res.ok) throw new Error('Error al cargar formularios de capacitación');
    return res.json();
  },

  async getMisEvaluaciones() {
    const res = await fetch(`${API_BASE}/mis-evaluaciones`, {
      headers: getHeaders()
    });
    if (!res.ok) throw new Error('Error al cargar evaluaciones asignadas');
    return res.json();
  },

  async getFormularioParaResponder(formId, token = null) {
    const url = token
      ? `${API_BASE}/formularios/responder/${encodeURIComponent(formId)}?token=${encodeURIComponent(token)}`
      : `${API_BASE}/formularios/responder-sesion/${encodeURIComponent(formId)}`;
    const res = await fetch(url, {
      headers: token ? { 'Content-Type': 'application/json' } : getHeaders()
    });
    if (!res.ok) {
      const err = await res.json().catch(() => ({}));
      throw new Error(err.detail || 'No se pudo cargar el formulario');
    }
    return res.json();
  },

  async responderFormulario(formId, respuestas, token = null) {
    const url = token
      ? `${API_BASE}/formularios/responder/${encodeURIComponent(formId)}`
      : `${API_BASE}/formularios/responder-sesion/${encodeURIComponent(formId)}`;
    const res = await fetch(url, {
      method: 'POST',
      headers: token ? { 'Content-Type': 'application/json' } : getHeaders(),
      body: JSON.stringify({ token, respuestas })
    });
    if (!res.ok) {
      const err = await res.json().catch(() => ({}));
      throw new Error(err.detail || 'Error al enviar respuestas');
    }
    return res.json();
  },

  async getResultadosFormulario(formId) {
    const res = await fetch(`${API_BASE}/formularios/${encodeURIComponent(formId)}/resultados`, {
      headers: getHeaders()
    });
    if (!res.ok) {
      const err = await res.json().catch(() => ({}));
      throw new Error(err.detail || 'Error al obtener resultados del formulario');
    }
    return res.json();
  },

  async generarNivelacionPorFallos(formId, targetUserId) {
    const res = await fetch(
      `${API_BASE}/formularios/${encodeURIComponent(formId)}/nivelacion/${encodeURIComponent(targetUserId)}`,
      { method: 'POST', headers: getHeaders() }
    );
    if (!res.ok) {
      const err = await res.json().catch(() => ({}));
      throw new Error(err.detail || 'Error al generar evaluación de refuerzo');
    }
    return res.json();
  },

  async getEventosCalendario(anio = null) {
    const qs = anio ? `?anio=${encodeURIComponent(anio)}` : '';
    const res = await fetch(`${API_BASE}/eventos/calendario${qs}`, {
      headers: getHeaders()
    });
    if (!res.ok) throw new Error('Error al cargar eventos del calendario');
    return res.json();
  },

  async confirmarAsistenciaEvento(eventoId, estado = 'asistio') {
    const res = await fetch(`${API_BASE}/eventos/calendario/${encodeURIComponent(eventoId)}/asistencia`, {
      method: 'POST',
      headers: getHeaders(),
      body: JSON.stringify({ estado })
    });
    if (!res.ok) {
      const err = await res.json().catch(() => ({}));
      throw new Error(err.detail || 'No se pudo confirmar asistencia');
    }
    return res.json();
  },

  async descargarArchivoAutenticado(endpointPath, fallbackFilename) {
    const token = session.getToken();
    const headers = token ? { Authorization: `Bearer ${token}` } : {};
    const res = await fetch(`${API_BASE}${endpointPath}`, { headers });
    if (!res.ok) {
      const err = await res.json().catch(() => ({}));
      throw new Error(err.detail || 'No se pudo descargar el documento');
    }
    const blob = await res.blob();
    const disp = res.headers.get('Content-Disposition') || '';
    const match = disp.match(/filename="?([^"]+)"?/i);
    const filename = (match && match[1]) || fallbackFilename || 'documento_pims';
    const url = window.URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = filename;
    document.body.appendChild(a);
    a.click();
    a.remove();
    window.URL.revokeObjectURL(url);
  },

  async getCampanasIntegracion() {
    const res = await fetch(`${API_BASE}/integracion/campanas`, {
      headers: getHeaders()
    });
    if (!res.ok) throw new Error('Error al cargar campañas de integración');
    return res.json();
  },

  async enviarEventoPIMS(payload) {
    const res = await fetch(`${API_BASE}/integracion/evento-pims`, {
      method: 'POST',
      headers: getHeaders(),
      body: JSON.stringify(payload)
    });
    if (!res.ok) {
      const err = await res.json().catch(() => ({}));
      throw new Error(err.detail || 'Error procesando evento inter-agente');
    }
    return res.json();
  },

  async despacharCampana(campanaId) {
    const res = await fetch(`${API_BASE}/integracion/campanas/${encodeURIComponent(campanaId)}/despachar`, {
      method: 'POST',
      headers: getHeaders()
    });
    if (!res.ok) {
      const err = await res.json().catch(() => ({}));
      throw new Error(err.detail || 'Error despachando campaña');
    }
    return res.json();
  },

  async getIndicadoresIntegracion(anio = null) {
    const qs = anio ? `?anio=${encodeURIComponent(anio)}` : '';
    const res = await fetch(`${API_BASE}/integracion/indicadores${qs}`, {
      headers: getHeaders()
    });
    if (!res.ok) throw new Error('Error obteniendo indicadores JSON');
    return res.json();
  },

  async getSoaA317(anio = null) {
    const qs = anio ? `?anio=${encodeURIComponent(anio)}` : '';
    const res = await fetch(`${API_BASE}/integracion/soa/a3-17${qs}`, {
      headers: getHeaders()
    });
    if (!res.ok) throw new Error('Error obteniendo SoA A.3.17');
    return res.json();
  }
};
