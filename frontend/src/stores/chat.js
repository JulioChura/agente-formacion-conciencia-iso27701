import { defineStore } from 'pinia';
import { api } from '../api';

export const useChatStore = defineStore('chat', {
  state: () => ({
    conversaciones: [],
    currentConversacionId: null,
    mensajes: [],
    isStreaming: false,
    streamingText: '',
    pendingApproval: null, // { action_id, tipo, preview: {destinatarios, asunto, cuerpo} }
    dashboardData: null,
    activeTab: 'chat', // 'chat' | 'brechas' | 'heatmap' | 'radar' | 'evaluaciones' | 'integracion'
    selectedAnio: 2026,
    matrizBrechas: null,
    loadingBrechas: false,
    iaDiagnosing: false,
    selectedBrechasRol: 'todos',
    selectedBrechasSede: 'todas',
    heatmapData: null,
    loadingHeatmap: false,
    iaDiagnosingHeatmap: false,
    selectedHeatmapFacultad: 'todas',
    radarData: null,
    loadingRadar: false,
    iaDiagnosingRadar: false,
    selectedRadarEstamento: 'todos',
    formulariosList: [],
    misEvaluaciones: [],
    eventosList: [],
    loadingEvaluaciones: false,
    campanasList: [],
    indicadoresIntegracion: null,
    soaA317: null,
    loadingIntegracion: false,
    showGoogleFormModal: false,
    googleFormData: null
  }),
  actions: {
    setActiveTab(tab) {
      this.activeTab = tab;
      this.refreshActiveTabData(tab);
    },
    async refreshActiveTabData(tab = null) {
      const target = tab || this.activeTab;
      if (target === 'brechas') {
        await this.loadMatrizBrechas();
      } else if (target === 'heatmap') {
        await this.loadHeatmap(this.selectedHeatmapFacultad === 'todas' ? null : this.selectedHeatmapFacultad);
      } else if (target === 'radar') {
        await this.loadRadar(this.selectedRadarEstamento === 'todos' ? null : this.selectedRadarEstamento);
      } else if (target === 'evaluaciones') {
        await this.loadEvaluacionesYCalendario();
      } else if (target === 'integracion') {
        await this.loadIntegracionData();
      }
    },
    async setSelectedAnio(anio) {
      this.selectedAnio = Number(anio);
      await Promise.all([
        this.loadMatrizBrechas(null, this.selectedAnio, this.selectedBrechasSede),
        this.loadHeatmap(this.selectedHeatmapFacultad === 'todas' ? null : this.selectedHeatmapFacultad, this.selectedAnio),
        this.loadRadar(this.selectedRadarEstamento === 'todos' ? null : this.selectedRadarEstamento, null, this.selectedAnio),
      ]);
      if (this.activeTab === 'evaluaciones') {
        await this.loadEvaluacionesYCalendario();
      } else if (this.activeTab === 'integracion') {
        await this.loadIntegracionData();
      }
    },
    setSelectedBrechasRol(rol) {
      this.selectedBrechasRol = rol;
    },
    async setSelectedBrechasSede(sede) {
      this.selectedBrechasSede = sede || 'todas';
      await this.loadMatrizBrechas(null, this.selectedAnio, this.selectedBrechasSede);
    },
    setSelectedHeatmapFacultad(fac) {
      this.selectedHeatmapFacultad = fac;
      this.loadHeatmap(fac === 'todas' ? null : fac);
    },
    async loadConversaciones() {
      try {
        const convs = await api.getConversaciones();
        this.conversaciones = convs;
        if (!this.currentConversacionId && convs.length > 0) {
          await this.selectConversacion(convs[0].id);
        }
      } catch (err) {
        console.error('Error cargando conversaciones:', err);
      }
    },

    async selectConversacion(id) {
      this.currentConversacionId = id;
      this.pendingApproval = null;
      try {
        const data = await api.getConversacion(id);
        this.mensajes = data.mensajes || [];
      } catch (err) {
        console.error('Error seleccionando conversación:', err);
      }
    },

    async createNewConversacion() {
      try {
        const newConv = await api.crearConversacion('Nueva consulta PIMS');
        this.conversaciones.unshift(newConv);
        await this.selectConversacion(newConv.id);
      } catch (err) {
        console.error('Error creando nueva conversación:', err);
      }
    },

    async sendUserMessage(texto) {
      if (!texto.trim() || this.isStreaming) return;
      if (!this.currentConversacionId) {
        await this.createNewConversacion();
      }

      const convId = this.currentConversacionId;

      // Insertar temporalmente mensaje del usuario
      this.mensajes.push({
        id: Date.now(),
        conversacion_id: convId,
        rol: 'user',
        contenido: texto,
        created_at: new Date().toISOString()
      });

      this.isStreaming = true;
      this.streamingText = '';
      this.pendingApproval = null;

      // Mensaje placeholder para el asistente
      const assistantMsgIndex = this.mensajes.length;
      this.mensajes.push({
        id: Date.now() + 1,
        conversacion_id: convId,
        rol: 'assistant',
        contenido: '',
        created_at: new Date().toISOString()
      });

      await api.sendMessage(convId, texto, {
        onToken: (token) => {
          this.streamingText += token;
          this.mensajes[assistantMsgIndex].contenido = this.streamingText;
        },
        onApprovalRequired: (payload) => {
          this.pendingApproval = payload;
        },
        onDone: async () => {
          this.isStreaming = false;
          this.streamingText = '';
          await this.loadDashboard();
        },
        onError: (err) => {
          this.isStreaming = false;
          this.mensajes[assistantMsgIndex].contenido += `\n\n*(Error: ${err})*`;
        }
      });
    },

    async respondApproval(approved) {
      if (!this.pendingApproval || !this.currentConversacionId) return;
      const actionId = this.pendingApproval.action_id;
      const convId = this.currentConversacionId;

      this.isStreaming = true;
      try {
        const res = await api.approveAction(convId, actionId, approved);
        this.pendingApproval = null;
        // Recargar mensajes y métricas PIMS tras ejecutar la acción
        const data = await api.getConversacion(convId);
        this.mensajes = data.mensajes || [];
        await Promise.all([
          this.loadDashboard(),
          this.loadMatrizBrechas(null, this.selectedAnio, this.selectedBrechasSede),
          this.loadHeatmap(this.selectedHeatmapFacultad === 'todas' ? null : this.selectedHeatmapFacultad, this.selectedAnio),
          this.loadRadar(this.selectedRadarEstamento === 'todos' ? null : this.selectedRadarEstamento, null, this.selectedAnio),
        ]);
      } catch (err) {
        console.error('Error respondiendo aprobación:', err);
      } finally {
        this.isStreaming = false;
      }
    },

    async loadDashboard() {
      try {
        const d = await api.getDashboardEstado();
        this.dashboardData = d;
      } catch (err) {
        console.error('Error cargando estado de dashboard:', err);
      }
    },

    async loadMatrizBrechas(rol = null, anio = null, sede = undefined) {
      this.loadingBrechas = true;
      try {
        const sedeFinal = sede !== undefined ? sede : this.selectedBrechasSede;
        const data = await api.getMatrizBrechas(rol, anio ?? this.selectedAnio, sedeFinal);
        this.matrizBrechas = data;
      } catch (err) {
        console.error('Error cargando la Matriz de Brechas:', err);
      } finally {
        this.loadingBrechas = false;
      }
    },

    async ejecutarDiagnosticoBrechasIA() {
      this.iaDiagnosing = true;
      try {
        const data = await api.diagnosticarBrechas(this.selectedAnio);
        this.matrizBrechas = data;
        return data;
      } catch (err) {
        console.error('Error ejecutando diagnóstico IA de brechas:', err);
        throw err;
      } finally {
        this.iaDiagnosing = false;
      }
    },

    async loadHeatmap(facultad = null, anio = null) {
      this.loadingHeatmap = true;
      try {
        const data = await api.getHeatmap(facultad, anio ?? this.selectedAnio);
        this.heatmapData = data;
      } catch (err) {
        console.error('Error cargando el Mapa de Calor:', err);
      } finally {
        this.loadingHeatmap = false;
      }
    },

    async ejecutarDiagnosticoHeatmapIA() {
      this.iaDiagnosingHeatmap = true;
      try {
        const data = await api.diagnosticarHeatmap(this.selectedAnio);
        this.heatmapData = data;
        return data;
      } catch (err) {
        console.error('Error ejecutando diagnóstico IA de heatmap:', err);
        throw err;
      } finally {
        this.iaDiagnosingHeatmap = false;
      }
    },

    async loadRadar(estamento = null, facultad = null, anio = null) {
      this.loadingRadar = true;
      try {
        const data = await api.getRadar(estamento, facultad, anio ?? this.selectedAnio);
        this.radarData = data;
      } catch (err) {
        console.error('Error cargando el Radar de Cobertura:', err);
      } finally {
        this.loadingRadar = false;
      }
    },

    async ejecutarDiagnosticoRadarIA() {
      this.iaDiagnosingRadar = true;
      try {
        const data = await api.diagnosticarRadar(this.selectedAnio);
        this.radarData = data;
        return data;
      } catch (err) {
        console.error('Error ejecutando diagnóstico IA de radar:', err);
        throw err;
      } finally {
        this.iaDiagnosingRadar = false;
      }
    },

    async loadEvaluacionesYCalendario() {
      this.loadingEvaluaciones = true;
      try {
        const [fRes, mRes, eRes] = await Promise.all([
          api.getFormularios(this.selectedAnio),
          api.getMisEvaluaciones(),
          api.getEventosCalendario(this.selectedAnio),
        ]);
        this.formulariosList = fRes.formularios || [];
        this.misEvaluaciones = mRes.evaluaciones || [];
        this.eventosList = eRes.eventos || [];
      } catch (err) {
        console.error('Error cargando evaluaciones y calendario:', err);
      } finally {
        this.loadingEvaluaciones = false;
      }
    },

    async loadIntegracionData() {
      this.loadingIntegracion = true;
      try {
        const [cRes, indRes, soaRes] = await Promise.all([
          api.getCampanasIntegracion(),
          api.getIndicadoresIntegracion(this.selectedAnio),
          api.getSoaA317(this.selectedAnio),
        ]);
        this.campanasList = cRes.campanas || [];
        this.indicadoresIntegracion = indRes;
        this.soaA317 = soaRes;
      } catch (err) {
        console.error('Error cargando integración PIMS:', err);
      } finally {
        this.loadingIntegracion = false;
      }
    },

    openGoogleFormModal(formData = null) {
      if (formData) {
        this.googleFormData = formData;
      } else if (this.pendingApproval?.preview?.modal_google_form) {
        this.googleFormData = this.pendingApproval.preview;
      }
      this.showGoogleFormModal = true;
    },

    closeGoogleFormModal() {
      this.showGoogleFormModal = false;
    }
  }
});
