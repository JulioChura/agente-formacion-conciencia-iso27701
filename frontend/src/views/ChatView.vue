<template>
  <div class="chat-layout">
    <!-- Barra Lateral Izquierda -->
    <Sidebar />

    <!-- Área Principal de Chat -->
    <main class="chat-main">
      <header class="chat-header">
        <div class="header-top-row">
          <div class="header-title-box">
            <h2>Agente de Formación y Conciencia</h2>
            <p class="header-subtitle">Copiloto de formación, concienciación y evidencia PIMS</p>
          </div>
          <div class="header-badges">
            <span class="badge-pims">ISO 27701 (Control A.3.17)</span>
            <span class="badge-tag">Ley 29733</span>
            <span class="badge-tag">{{ authStore.user?.facultad || 'UNSA' }}</span>
          </div>
        </div>

        <!-- Barra de Navegación Superior -->
        <nav class="app-navbar" aria-label="Navegación del Sistema">
          <button
            class="nav-tab-btn"
            :class="{ active: chatStore.activeTab === 'chat' }"
            @click="chatStore.setActiveTab('chat')"
          >
            Copiloto
          </button>
          <button
            class="nav-tab-btn"
            :class="{ active: chatStore.activeTab === 'brechas' }"
            @click="chatStore.setActiveTab('brechas')"
          >
            Matriz de Brechas (Skill Gap)
          </button>
          <button
            class="nav-tab-btn"
            :class="{ active: chatStore.activeTab === 'heatmap' }"
            @click="chatStore.setActiveTab('heatmap')"
          >
            Mapa de Calor de Riesgos PII
          </button>
          <button
            class="nav-tab-btn"
            :class="{ active: chatStore.activeTab === 'radar' }"
            @click="chatStore.setActiveTab('radar')"
          >
            Radar de Cobertura
          </button>
          <button
            class="nav-tab-btn"
            :class="{ active: chatStore.activeTab === 'evaluaciones' }"
            @click="chatStore.setActiveTab('evaluaciones')"
          >
            Evaluaciones y Calendario
          </button>
          <button
            class="nav-tab-btn"
            :class="{ active: chatStore.activeTab === 'integracion' }"
            @click="chatStore.setActiveTab('integracion')"
          >
            Integración PIMS (JSON)
          </button>
        </nav>
      </header>

      <!-- VISTA 1: CHAT PRINCIPAL -->
      <section v-show="chatStore.activeTab === 'chat'" class="tab-content-section chat-section">
        <!-- Contenedor de Mensajes con Scroll -->
        <div class="chat-messages" ref="messagesContainer">
          <ChatMessage
            v-for="msg in chatStore.mensajes"
            :key="msg.id"
            :message="msg"
          />

          <!-- Tarjeta de Confirmación de Acción (Human-in-the-Loop) -->
          <TarjetaConfirmacion
            v-if="chatStore.pendingApproval"
            :action="chatStore.pendingApproval"
            :loading="chatStore.isStreaming"
            @confirm="handleConfirmApproval"
            @cancel="handleCancelApproval"
          />

          <!-- Indicador de tipeo / streaming -->
          <div v-if="chatStore.isStreaming" class="typing-indicator">
            <span>Agente formulando respuesta</span>
            <span class="typing-dots">...</span>
          </div>
        </div>

        <!-- Barra de Sugerencias y Acciones Rápidas -->
        <div class="quick-actions-bar" v-if="!chatStore.isStreaming">
          <button
            v-for="accion in sugerenciasAcciones"
            :key="accion"
            class="quick-action-btn"
            @click="ejecutarSugerencia(accion)"
          >
            {{ accion }}
          </button>
        </div>

        <!-- Barra Inferior de Entrada de Mensaje -->
        <footer class="chat-input-area">
          <form class="input-container" @submit.prevent="handleSendMessage">
            <textarea
              v-model="inputMessage"
              class="chat-textarea"
              placeholder="Consulta sobre cursos de privacidad, capacitaciones, Ley 29733 o solicita una acción formativa..."
              rows="1"
              :disabled="chatStore.isStreaming"
              @keydown.enter.exact.prevent="handleSendMessage"
              @input="autoResize"
              ref="textareaRef"
            ></textarea>
            <button
              type="submit"
              class="btn-send"
              :disabled="chatStore.isStreaming || !inputMessage.trim()"
              title="Enviar mensaje"
            >
              ➤
            </button>
          </form>
        </footer>
      </section>

      <!-- VISTA 2: MATRIZ DE BRECHAS DE COMPETENCIA (SKILL GAP ANALYSIS ISO 27701) -->
      <section v-show="chatStore.activeTab === 'brechas'" class="tab-content-section analytics-section">
        <div class="analytics-header">
          <div class="analytics-title-group">
            <div class="analytics-header-top">
              <div class="analytics-badges">
                <span class="analytics-badge">Control A.3.17 & Cláusula 7.2 ISO/IEC 27701:2025</span>
                <span class="analytics-badge analytics-badge--neutral">Ley N° 29733 Art. 38</span>
              </div>
              <button
                class="btn-refresh-subtle"
                @click="chatStore.loadMatrizBrechas()"
                :disabled="chatStore.loadingBrechas"
                title="Recargar datos de Matriz de Brechas"
              >
                ↻ {{ chatStore.loadingBrechas ? 'Actualizando...' : 'Actualizar' }}
              </button>
            </div>
            <h3>Matriz de Brechas de Competencia por Rol (Skill Gap Analysis)</h3>
            <p class="analytics-subtitle">
              Evaluación cuantitativa y cualitativa de suficiencia competencial en protección de datos personales y PII,
              contrastando requisitos normativos frente al estado demostrable de la comunidad universitaria.
            </p>
          </div>
          <div class="analytics-actions-toolbar">
            <button class="btn-export-doc" @click="exportarPlan09" :disabled="exportandoDoc">
              {{ exportandoDoc ? 'Generando...' : 'Exportar Plan #09 (DOCX)' }}
            </button>
            <button class="btn-export-pdf" @click="exportarMuestraRegistro" :disabled="exportandoDoc">
              Muestra Registro 3 Filas (DOCX)
            </button>
            <button class="btn-export-pdf" @click="exportarBrechasPdf" :disabled="exportandoDoc">
              Exportar Informe (PDF)
            </button>
          </div>
        </div>

        <div v-if="isCicloHistorico" class="historical-cycle-banner">
          <strong>Ciclo Histórico Cerrado ({{ chatStore.selectedAnio }}):</strong> Registro de solo lectura para auditoría e informes PIMS UNSA (ISO/IEC 27701 Cláusula 9.1 / 9.3). Las medidas correctivas activas se ejecutan en el <strong>Ciclo vigente 2026</strong>.
        </div>

        <!-- Evolución Histórica 2024-2026 (selector único de ciclo en Matriz de Brechas) -->
        <div class="evolucion-strip" v-if="chatStore.matrizBrechas?.evolucion_historica?.length">
          <span class="evolucion-title">Ciclo y Evolución Histórica (SDD):</span>
          <div
            v-for="ev in chatStore.matrizBrechas.evolucion_historica"
            :key="ev.anio"
            class="evolucion-chip"
            :class="{ active: chatStore.selectedAnio === ev.anio }"
            @click="chatStore.setSelectedAnio(ev.anio)"
          >
            <strong>{{ ev.anio }}</strong>: {{ ev.cumplimiento_pct }}% cumpl. ({{ ev.gap_pct }}% gap · {{ ev.cursos_vencidos }} vencidos)
          </div>
        </div>

        <!-- Comparativa Sedes / Filiales, Docentes vs CAS y Evolución Pre vs Post -->
        <div class="brechas-card" v-if="chatStore.matrizBrechas && (chatStore.matrizBrechas?.por_sede?.length || chatStore.matrizBrechas?.evolucion_pre_post?.pre_promedio != null)">
          <div class="brechas-card-header">
            <div class="brechas-card-title-group">
              <h4>Comparativa Institucional UNSA: Pre vs. Post, Docentes vs. CAS y Sedes/Filiales ({{ chatStore.selectedAnio }})</h4>
              <p>
                <span v-if="chatStore.matrizBrechas?.evolucion_pre_post?.pre_promedio != null">
                  <strong>Evolución Pre → Post:</strong>
                  {{ chatStore.matrizBrechas?.evolucion_pre_post?.pre_promedio }}% →
                  {{ chatStore.matrizBrechas?.evolucion_pre_post?.post_promedio }}%
                  (<strong>+{{ chatStore.matrizBrechas?.evolucion_pre_post?.mejora_pts }} pts</strong>)
                </span>
                <span v-if="chatStore.matrizBrechas?.comparativa_docentes_cas">
                  &nbsp;|&nbsp;
                  <strong>Docentes:</strong> {{ chatStore.matrizBrechas?.comparativa_docentes_cas?.docentes?.cumplimiento_pct }}% cumpl.
                  &nbsp;vs.&nbsp;
                  <strong>Administrativos/CAS ({{ chatStore.matrizBrechas?.comparativa_docentes_cas?.administrativos_cas?.cas_total }} CAS):</strong>
                  {{ chatStore.matrizBrechas?.comparativa_docentes_cas?.administrativos_cas?.cumplimiento_pct }}% cumpl.
                </span>
              </p>
            </div>
            <div class="brechas-pills-list">
              <button
                class="filter-pill"
                :class="{ active: chatStore.selectedBrechasSede === 'todas' }"
                @click="chatStore.setSelectedBrechasSede('todas')"
              >
                Todas las Sedes
              </button>
              <button
                v-for="sName in ['Sede Central', 'Filial Camaná', 'Filial Mollendo', 'Filial El Pedregal']"
                :key="sName"
                class="filter-pill"
                :class="{ active: chatStore.selectedBrechasSede === sName }"
                @click="chatStore.setSelectedBrechasSede(sName)"
              >
                {{ sName.replace('Filial ', '') }}
              </button>
            </div>
          </div>
          <div class="heatmap-kpi-grid">
            <div
              v-for="sd in (chatStore.matrizBrechas?.por_sede || [])"
              :key="sd.sede"
              class="heatmap-kpi-card"
              :style="chatStore.selectedBrechasSede === sd.sede ? 'border-color: var(--brand); cursor: pointer;' : 'cursor: pointer;'"
              @click="chatStore.setSelectedBrechasSede(chatStore.selectedBrechasSede === sd.sede ? 'todas' : sd.sede)"
              title="Haz clic para filtrar KPIs, roles y personal por esta Sede/Filial"
            >
              <span class="heatmap-kpi-label">{{ sd.sede }} ({{ sd.usuarios }} pers.)</span>
              <span class="heatmap-kpi-value">{{ sd.cumplimiento_pct }}%</span>
              <span class="heatmap-kpi-hint">
                Brecha: {{ sd.gap_pct }}% · Vencidos: {{ sd.vencidos }}
                <template v-if="sd.pre_promedio != null && sd.post_promedio != null">
                  · Pre {{ sd.pre_promedio }}% → Post {{ sd.post_promedio }}%
                </template>
              </span>
            </div>
          </div>
        </div>

        <!-- 1. KPIs EJECUTIVOS DE LA MATRIZ -->
        <div class="brechas-kpi-grid">
          <div class="brechas-kpi-card">
            <span class="brechas-kpi-label">Roles Auditados</span>
            <span class="brechas-kpi-value">{{ chatStore.matrizBrechas?.kpis?.total_roles_evaluados || 5 }} Estamentos</span>
            <span class="brechas-kpi-hint">{{ chatStore.matrizBrechas?.kpis?.total_usuarios_evaluados || 65 }} usuarios evaluados</span>
          </div>

          <div class="brechas-kpi-card" :class="kpiGapClass">
            <span class="brechas-kpi-label">Brecha Promedio (Skill Gap)</span>
            <span class="brechas-kpi-value">{{ chatStore.matrizBrechas?.kpis?.gap_promedio_pct ?? '--' }}%</span>
            <span class="brechas-kpi-hint">
              Meta institucional: &lt; 15% (Suficiencia &gt; 85%)
            </span>
          </div>

          <div class="brechas-kpi-card" :class="kpiCumplimientoClass">
            <span class="brechas-kpi-label">Cumplimiento Global PIMS</span>
            <span class="brechas-kpi-value">{{ chatStore.matrizBrechas?.kpis?.cumplimiento_global_pct ?? '--' }}%</span>
            <span class="brechas-kpi-hint">Exigencias: {{ chatStore.matrizBrechas?.kpis?.total_exigencias_formativas || 228 }} cursos-persona</span>
          </div>

          <div class="brechas-kpi-card critical-kpi">
            <span class="brechas-kpi-label">Gaps Críticos</span>
            <span class="brechas-kpi-value text-bad">{{ chatStore.matrizBrechas?.kpis?.brechas_criticas_conteo ?? 0 }} Roles</span>
            <span class="brechas-kpi-hint">{{ chatStore.matrizBrechas?.kpis?.total_cursos_vencidos || 0 }} cursos vencidos</span>
          </div>
        </div>

        <!-- 2. TARJETA DE DICTAMEN OFICIAL DEL COPILOTO IA (AGENTE #8) -->
        <div class="brechas-dictamen-card">
          <div class="dictamen-header">
            <div class="dictamen-title-wrap">
              <span class="dictamen-icon" aria-hidden="true"></span>
              <div>
                <h4>Dictamen del Copiloto PIMS UNSA (Agente #8)</h4>
                <div class="dictamen-meta">
                  <span class="dictamen-code" v-if="chatStore.matrizBrechas?.evidencia_documentada_id">
                    ID Evidencia: {{ chatStore.matrizBrechas.evidencia_documentada_id }}
                  </span>
                  <span class="dictamen-date" v-if="chatStore.matrizBrechas?.fecha_diagnostico">
                    Auditado: {{ formatFecha(chatStore.matrizBrechas.fecha_diagnostico) }}
                  </span>
                  <span
                    class="severity-pill"
                    :class="'severity-' + (chatStore.matrizBrechas?.diagnostico_ia?.nivel_exposicion_riesgo?.toLowerCase() || 'critico')"
                  >
                    Exposición: {{ chatStore.matrizBrechas?.diagnostico_ia?.nivel_exposicion_riesgo || 'ALTO' }}
                  </span>
                </div>
              </div>
            </div>

            <div class="dictamen-btn-group">
              <button
                class="btn-ia-refresh"
                :disabled="chatStore.iaDiagnosing"
                @click="forzarDiagnosticoIA"
                title="Ejecuta una nueva evaluación en vivo con el LLM y guarda evidencia documental"
              >
                <span v-if="chatStore.iaDiagnosing" class="spin-icon" aria-hidden="true"></span>
                {{ chatStore.iaDiagnosing ? 'Generando Dictamen IA...' : 'Actualizar Diagnóstico con IA' }}
              </button>
              <button
                class="btn-copiloto-chat"
                @click="consultarCopilotoPor('Analiza en detalle las brechas de competencia identificadas y sugiere la estrategia de mitigación inmediata.')"
              >
                Debatir en chat
              </button>
            </div>
          </div>

          <div class="dictamen-body">
            <p class="dictamen-lead">
              {{ chatStore.matrizBrechas?.diagnostico_ia?.dictamen_ejecutivo || 'Cargando dictamen institucional del Oficial de Protección de Datos...' }}
            </p>

            <div v-if="chatStore.matrizBrechas?.diagnostico_ia?.hallazgos_clave?.length" class="hallazgos-box">
              <h5 class="hallazgos-title">Hallazgos críticos de cumplimiento (Cláusula 7.2)</h5>
              <ul class="hallazgos-list">
                <li v-for="(hallazgo, hIdx) in chatStore.matrizBrechas.diagnostico_ia.hallazgos_clave" :key="hIdx">
                  {{ hallazgo }}
                </li>
              </ul>
            </div>

            <div v-if="!isCicloHistorico && chatStore.matrizBrechas?.diagnostico_ia?.plan_cierre_brechas?.length" class="dictamen-plan-box">
              <h5 class="plan-title">Plan de cierre de brechas (medidas correctivas Cláusula 7.2)</h5>
              <div class="plan-grid">
                <div
                  v-for="(item, pIdx) in chatStore.matrizBrechas.diagnostico_ia.plan_cierre_brechas"
                  :key="pIdx"
                  class="plan-item-card"
                >
                  <div class="plan-item-top">
                    <span class="plan-step-num">Paso {{ item.paso || (pIdx + 1) }}</span>
                    <span class="plan-priority-badge" :class="'priority-' + (item.prioridad?.toLowerCase() || 'alta')">
                      {{ item.prioridad }}
                    </span>
                  </div>
                  <div class="plan-action-text">{{ item.accion }}</div>
                  <div class="plan-meta-row">
                    <span><strong>Objetivo:</strong> {{ item.estamento_objetivo }}</span>
                    <span><strong>Control:</strong> {{ item.control_iso }}</span>
                  </div>
                </div>
              </div>
            </div>

            <div v-if="chatStore.matrizBrechas?.diagnostico_ia?.conclusion_normativa" class="hallazgos-box hallazgos-box--sim mt-14">
              <h5 class="hallazgos-title text-brand">Conclusión normativa PIMS</h5>
              <p class="dictamen-note">{{ chatStore.matrizBrechas.diagnostico_ia.conclusion_normativa }}</p>
            </div>
          </div>

          <div class="dictamen-footer">
            <span class="dictamen-norma-quote">
              "Appropriate documented information shall be available as evidence of competence." — ISO/IEC 27701:2025 Cláusula 7.2
            </span>
          </div>
        </div>

        <!-- 3. FILTROS POR ESTAMENTO Y TABLA MATRICIAL -->
        <div class="brechas-card">
          <div class="brechas-card-header">
            <div class="brechas-card-title-group">
              <h4>Mapeo de Competencias vs. Requisitos por Estamento</h4>
              <p>Contraste detallado de cursos exigidos, completados y déficit competencial (Skill Gap).</p>
            </div>

            <!-- Filtros de Píldoras -->
            <div class="brechas-pills-list">
              <button
                class="filter-pill"
                :class="{ active: selectedRol === 'todos' }"
                @click="selectedRol = 'todos'"
              >
                Todos los Roles ({{ chatStore.matrizBrechas?.roles?.length || 4 }})
              </button>
              <button
                v-for="r in chatStore.matrizBrechas?.roles || []"
                :key="r.rol"
                class="filter-pill"
                :class="{ active: selectedRol === r.rol }"
                @click="selectedRol = r.rol"
              >
                {{ r.nombre_rol.split(' ')[0] }} ({{ r.gap_pct }}% Gap)
              </button>
            </div>
          </div>

          <div class="brechas-table-wrap">
            <table class="brechas-table">
              <thead>
                <tr>
                  <th class="col-role">Estamento / Rol</th>
                  <th class="col-iso">Control ISO / Ley</th>
                  <th class="col-competence">Competencia & Curso PIMS</th>
                  <th class="col-progress">Cumplimiento Actual</th>
                  <th class="col-gap">Brecha (Gap)</th>
                  <th class="col-severity">Severidad</th>
                  <th class="col-action">Acción</th>
                </tr>
              </thead>
              <tbody>
                <tr v-for="(item, idx) in competenciasFiltradas" :key="idx">
                  <td>
                    <span class="table-role-badge">{{ item.nombre_rol }}</span>
                    <div class="cell-note">{{ item.total_usuarios }} usuarios</div>
                  </td>
                  <td>
                    <span class="table-iso-tag">{{ item.control_iso }}</span>
                    <div class="cell-note mt-2">{{ item.clausula_iso }}</div>
                  </td>
                  <td>
                    <div class="table-course-title">
                      <span class="course-code">[{{ item.formacion_id }}]</span>
                      {{ item.titulo }}
                    </div>
                    <div class="table-course-desc">{{ item.competencia }}</div>
                  </td>
                  <td>
                    <div class="table-progress-wrap">
                      <div class="table-progress-bar">
                        <div
                          class="table-progress-fill"
                          :class="item.cumplimiento_pct > 50 ? 'fill-optimo' : 'fill-critico'" :style="{ width: item.cumplimiento_pct + '%' }"
                        ></div>
                      </div>
                      <div class="table-progress-text">
                        <span>{{ item.cumplimiento_pct }}%</span>
                        <span>{{ item.completados }}/{{ item.exigidos }}</span>
                      </div>
                    </div>
                  </td>
                  <td>
                    <span
                      class="gap-value-text"
                      :class="item.gap_pct > 40 ? 'gap-critical' : item.gap_pct > 15 ? 'gap-warning' : 'gap-good'"
                    >
                      {{ item.gap_pct }}%
                    </span>
                  </td>
                  <td>
                    <span class="severity-pill" :class="'severity-' + item.severidad">
                      {{ item.severidad }}
                    </span>
                  </td>
                  <td>
                    <button
                      class="btn-table-action"
                      :class="{ 'btn-disabled-conforme': item.severidad === 'conforme' || item.gap_pct <= 0 || isCicloHistorico || item.remediacion_habilitada === false }"
                      :disabled="item.severidad === 'conforme' || item.gap_pct <= 0 || isCicloHistorico || item.remediacion_habilitada === false"
                      @click="remediarConCopiloto(item.nombre_rol, item.titulo, item.pendientes + item.sin_asignar + item.vencidos)"
                      :title="isCicloHistorico ? 'Ciclo histórico cerrado (solo lectura)' : (item.severidad === 'conforme' || item.gap_pct <= 0 ? 'Sin brecha pendiente (conforme)' : 'Solicitar al copiloto plan de nivelación para este curso')"
                    >
                      {{ isCicloHistorico ? 'Histórico' : (item.severidad === 'conforme' || item.gap_pct <= 0 ? 'Conforme' : 'Remediar') }}
                    </button>
                  </td>
                </tr>
              </tbody>
            </table>
          </div>
        </div>

        <!-- 4. SECCIÓN PERSONAL AFECTADO CON BRECHAS -->
        <div class="personal-afectado-section">
          <div class="afectados-header">
            <div>
              <h4>Personal Universitario con Brechas Formativas Detectadas</h4>
              <p class="section-note">
                Usuarios con cursos obligatorios vencidos o pendientes según los requisitos de ISO 27701.
              </p>
            </div>
            <span class="afectados-count-badge">
              {{ personalAfectadoFiltrado.length }} Usuarios con brecha
            </span>
          </div>

          <div class="afectados-grid">
            <div
              v-for="user in personalAfectadoFiltrado"
              :key="user.user_id"
              class="afectado-card"
            >
              <div class="afectado-top">
                <div>
                  <div class="afectado-nombre">{{ user.nombre }}</div>
                  <div class="afectado-meta">{{ user.email }} • {{ user.facultad || 'UNSA' }}</div>
                  <div class="afectado-meta" style="margin-top: 3px;">
                    <span class="table-iso-tag">{{ user.sede || 'Sede Central' }}</span>
                    <span v-if="user.modalidad_contrato"> · {{ user.modalidad_contrato }}</span>
                  </div>
                </div>
                <span class="table-role-badge">{{ user.rol || 'personal' }}</span>
              </div>

              <div class="afectado-pendientes-list">
                <div
                  v-for="(c, cIdx) in user.cursos_pendientes"
                  :key="cIdx"
                  class="afectado-chip"
                  :class="'chip-' + c.estado"
                >
                  <span><strong>[{{ c.curso_id }}]</strong> {{ c.curso_titulo }}</span>
                  <span class="chip-state">{{ c.estado }}</span>
                </div>
              </div>

              <div class="d-flex gap-6 flex-wrap" style="margin-top: 8px;">
                <button
                  v-if="user.cursos_pendientes.some(c => c.estado === 'sin_asignar')"
                  class="btn-notificar-afectado"
                  style="flex: 1;"
                  :disabled="isCicloHistorico"
                  :title="isCicloHistorico ? 'Ciclo histórico cerrado' : 'Matricular cursos obligatorios sin asignar en BD y LMS'"
                  @click="asignarCursosUsuario(user.user_id, user.nombre)"
                >
                  {{ isCicloHistorico ? 'Histórico' : 'Asignar cursos' }}
                </button>
                <button
                  class="btn-notificar-afectado"
                  style="flex: 1;"
                  :disabled="isCicloHistorico"
                  :title="isCicloHistorico ? 'Ciclo histórico cerrado (las notificaciones operativas aplican al Ciclo 2026)' : 'Enviar correo individual solo a esta persona'"
                  @click="notificarUsuarioIndividual(user.user_id, user.nombre)"
                >
                  {{ isCicloHistorico ? 'Registro histórico (solo lectura)' : 'Enviar correo individual' }}
                </button>
              </div>
            </div>
          </div>
        </div>
      </section>

      <!-- VISTA 3: MAPA DE CALOR DE RIESGOS PII (HEATMAP ISO 27701:2025 CONTROL A.3.17 & A.3.11) -->
      <section v-show="chatStore.activeTab === 'heatmap'" class="tab-content-section analytics-section">
        <div class="analytics-header">
          <div class="analytics-title-group">
            <div class="analytics-header-top">
              <div class="analytics-badges">
                <span class="analytics-badge">Control A.3.17 & Control A.3.11 (ISO/IEC 27701:2025)</span>
                <span class="analytics-badge analytics-badge--warn">Ley N° 29733 Art. 19 (Principio de Seguridad)</span>
              </div>
              <button
                class="btn-refresh-subtle"
                @click="chatStore.loadHeatmap()"
                :disabled="chatStore.loadingHeatmap"
                title="Recargar datos del Mapa de Calor"
              >
                ↻ {{ chatStore.loadingHeatmap ? 'Actualizando...' : 'Actualizar' }}
              </button>
            </div>
            <h3>Mapa de Calor (Heatmap): Índice de Sensibilización sobre Riesgos de PII</h3>
            <p class="analytics-subtitle">
              Distribución termográfica de susceptibilidad, nivel de conciencia y puntos de vulnerabilidad en tratamiento de datos personales por dominio temático y facultad.
            </p>
          </div>
          <div class="analytics-actions-toolbar">
            <div class="year-selector-group" role="group" aria-label="Periodo anual">
              <button
                v-for="yr in [2024, 2025, 2026]"
                :key="yr"
                class="filter-pill"
                :class="{ active: chatStore.selectedAnio === yr }"
                @click="chatStore.setSelectedAnio(yr)"
              >
                Ciclo {{ yr }}
              </button>
            </div>
          </div>
        </div>

        <div v-if="isCicloHistorico" class="historical-cycle-banner">
          <strong>Ciclo Histórico Cerrado ({{ chatStore.selectedAnio }}):</strong> Termografía histórica de auditoría (solo lectura). Las campañas preventivas activas corresponden al <strong>Ciclo vigente 2026</strong>.
        </div>

        <!-- 1. KPIs TÉRMICOS EJECUTIVOS -->
        <div class="heatmap-kpi-grid">
          <div class="heatmap-kpi-card" :class="kpiSensibilizacionClass">
            <span class="heatmap-kpi-label">Índice Global de Sensibilización</span>
            <span class="heatmap-kpi-value">{{ chatStore.heatmapData?.kpis?.indice_global_sensibilizacion ?? '--' }} / 100</span>
            <span class="heatmap-kpi-hint">
              Meta institucional: &gt; 80 pts (Resiliencia PIMS)
            </span>
          </div>

          <div class="heatmap-kpi-card" :class="kpiVulnerabilidadClass">
            <span class="heatmap-kpi-label">Grado de Vulnerabilidad</span>
            <span class="heatmap-kpi-value">{{ chatStore.heatmapData?.kpis?.vulnerabilidad_promedio_pct ?? '--' }}%</span>
            <span class="heatmap-kpi-hint">Temperatura promedio del riesgo institucional</span>
          </div>

          <div class="heatmap-kpi-card termico-critico">
            <span class="heatmap-kpi-label">Zona Térmica Crítica</span>
            <span class="heatmap-kpi-value kpi-value-sm text-bad">
              {{ chatStore.heatmapData?.kpis?.zona_termica_critica || 'Evaluando...' }}
            </span>
            <span class="heatmap-kpi-hint">Mayor temperatura de susceptibilidad</span>
          </div>

          <div class="heatmap-kpi-card termico-alerta">
            <span class="heatmap-kpi-label">Ejes en Alerta Roja</span>
            <span class="heatmap-kpi-value text-warn">
              {{ chatStore.heatmapData?.kpis?.ejes_en_alerta_roja ?? 0 }} de 6
            </span>
            <span class="heatmap-kpi-hint">{{ chatStore.heatmapData?.kpis?.facultades_evaluadas || 5 }} unidades académicas auditadas</span>
          </div>
        </div>

        <!-- 2. DICTAMEN TERMOGRÁFICO OFICIAL DEL COPILOTO IA -->
        <div class="brechas-dictamen-card heatmap-dictamen-card">
          <div class="dictamen-header">
            <div class="dictamen-title-wrap">
              <span class="dictamen-icon" aria-hidden="true"></span>
              <div>
                <h4>Dictamen Termográfico del Copiloto PIMS UNSA (Agente #8)</h4>
                <div class="dictamen-meta">
                  <span class="termico-code" v-if="chatStore.heatmapData?.evidencia_documentada_id">
                    ID Evidencia: {{ chatStore.heatmapData.evidencia_documentada_id }}
                  </span>
                  <span class="dictamen-date" v-if="chatStore.heatmapData?.fecha_diagnostico">
                    Termografía: {{ formatFecha(chatStore.heatmapData.fecha_diagnostico) }}
                  </span>
                  <span class="severity-pill severity-critico">
                    Alerta Máxima: Control A.3.11 & Control A.3.17
                  </span>
                </div>
              </div>
            </div>

            <div class="dictamen-btn-group">
              <button
                class="btn-ia-refresh btn-ia-refresh--warn"
                :disabled="chatStore.iaDiagnosingHeatmap"
                @click="forzarDiagnosticoHeatmapIA"
                title="Ejecuta una nueva evaluación termográfica con el LLM"
              >
                <span v-if="chatStore.iaDiagnosingHeatmap" class="spin-icon" aria-hidden="true"></span>
                {{ chatStore.iaDiagnosingHeatmap ? 'Computando Termografía IA...' : 'Actualizar Termografía con IA' }}
              </button>
              <button
                class="btn-copiloto-chat btn-copiloto-chat--warn"
                @click="consultarCopilotoPor('Analiza el mapa de calor de riesgos de PII y propone el cronograma de mitigación térmica por facultad.')"
              >
                Analizar en chat
              </button>
            </div>
          </div>

          <div class="dictamen-body">
            <p class="dictamen-lead">
              {{ chatStore.heatmapData?.diagnostico_ia?.diagnostico_termografico || 'Procesando diagnóstico térmico de susceptibilidad institucional...' }}
            </p>

            <div v-if="chatStore.heatmapData?.diagnostico_ia?.foco_critico_principal" class="hallazgos-box hallazgos-box--bad">
              <h5 class="hallazgos-title text-bad">Foco térmico principal de exposición</h5>
              <p class="dictamen-note">
                {{ chatStore.heatmapData.diagnostico_ia.foco_critico_principal }}
              </p>
            </div>

            <div v-if="chatStore.heatmapData?.diagnostico_ia?.medidas_preventivas?.length" class="dictamen-plan-box">
              <h5 class="plan-title">Medidas preventivas de mitigación térmica</h5>
              <div class="plan-grid">
                <div
                  v-for="(medida, mIdx) in chatStore.heatmapData.diagnostico_ia.medidas_preventivas"
                  :key="mIdx"
                  class="plan-item-card"
                >
                  <div class="plan-item-top">
                    <span class="plan-step-num">{{ medida.metodo || 'Acción' }}</span>
                    <span class="plan-priority-badge" :class="'priority-' + (medida.prioridad?.toLowerCase() || 'alta')">
                      {{ medida.prioridad }}
                    </span>
                  </div>
                  <div class="plan-action-text">{{ medida.accion }}</div>
                  <div class="plan-meta-row">
                    <span><strong>Eje:</strong> {{ medida.eje_afectado }}</span>
                    <span><strong>Enfoque:</strong> Conciencia Activa</span>
                  </div>
                </div>
              </div>
            </div>

            <div v-if="chatStore.heatmapData?.diagnostico_ia?.dictamen_anpd" class="dictamen-alert">
              <strong>Advertencia regulatoria ANPD:</strong> {{ chatStore.heatmapData.diagnostico_ia.dictamen_anpd }}
            </div>
          </div>

          <div class="dictamen-footer">
            <span class="dictamen-norma-quote">
              "The organization shall evaluate the effectiveness of the awareness and training actions taken." — ISO/IEC 27701:2025 Cláusula 7.2
            </span>
          </div>
        </div>

        <!-- 3. GRILLA DE LOS 6 EJES DE RIESGO DE PRIVACIDAD -->
        <div>
          <div class="section-heading-block">
            <h4 class="section-heading">
              Gradiente Térmico en los 6 Ejes Clave de Privacidad
            </h4>
            <p class="section-note">
              Nivel de susceptibilidad calculado a partir de capacitaciones vencidas, pendientes y cobertura demostrable en cada dominio.
            </p>
          </div>

          <div class="heatmap-ejes-grid">
            <div
              v-for="eje in chatStore.heatmapData?.ejes || []"
              :key="eje.id"
              class="eje-card"
              :class="'eje-card--' + eje.nivel_termico"
            >
              <div class="eje-top-bar">
                <div class="eje-identity">
                  <div class="eje-icon-box" aria-hidden="true"></div>
                  <div class="eje-title-group">
                    <h4>{{ eje.nombre }}</h4>
                    <span>{{ eje.control_iso }} • {{ eje.norma_ref }}</span>
                  </div>
                </div>
                <div class="eje-temp-badge" :class="'temp-badge-' + eje.nivel_termico">
                  {{ eje.temperatura_vulnerabilidad }}°
                </div>
              </div>

              <p class="eje-desc">{{ eje.descripcion }}</p>

              <!-- Termómetro del Eje -->
              <div class="eje-meter-wrap">
                <div class="eje-meter-labels">
                  <span :class="'text-' + (eje.nivel_termico === 'critico' ? 'bad' : eje.nivel_termico === 'alto' ? 'warn' : eje.nivel_termico === 'moderado' ? 'warn' : 'ok')">{{ eje.etiqueta_termica }}</span>
                  <span class="muted">Sensibilización: {{ eje.indice_sensibilizacion }}/100</span>
                </div>
                <div class="eje-meter-bar">
                  <div
                    class="eje-meter-fill"
                    :style="{ width: eje.temperatura_vulnerabilidad + '%', backgroundColor: eje.zona_color }"
                  ></div>
                </div>
              </div>

              <div class="eje-stats-row">
                <span><strong>Cursos:</strong> {{ eje.cursos_asociados?.join(', ') }}</span>
                <span><strong>Vencidos:</strong> {{ eje.vencidos }}</span>
                <span><strong>Pendientes:</strong> {{ eje.pendientes }}</span>
              </div>

              <button
                class="eje-action-btn"
                :disabled="isCicloHistorico"
                :title="isCicloHistorico ? 'Ciclo histórico cerrado (las campañas preventivas se ejecutan en el Ciclo 2026)' : 'Iniciar campaña preventiva focalizada para usuarios con brecha en este eje'"
                @click="simularCampanaEje(eje)"
              >
                {{ isCicloHistorico ? 'Solo lectura (Ciclo cerrado)' : 'Iniciar campaña preventiva' }}
              </button>
            </div>
          </div>
        </div>

        <!-- 4. MATRIZ BIDIMENSIONAL (EJE TEMÁTICO X FACULTAD) -->
        <div class="matrix-card">
          <div class="matrix-header">
            <div>
              <h4>Distribución Térmica Cruzada (Eje Temático vs. Facultad)</h4>
              <p>Gradiente de calor de vulnerabilidad para cada unidad académica de la UNSA.</p>
            </div>

            <!-- Leyenda Térmica -->
            <div class="heatmap-legend">
              <div class="legend-item">
                <span class="legend-color-box legend-critico"></span>
                <span>&gt; 75° Crítico (Rojo)</span>
              </div>
              <div class="legend-item">
                <span class="legend-color-box legend-alto"></span>
                <span>50°-74° Alto (Naranja)</span>
              </div>
              <div class="legend-item">
                <span class="legend-color-box legend-moderado"></span>
                <span>25°-49° Moderado (Ámbar)</span>
              </div>
              <div class="legend-item">
                <span class="legend-color-box legend-bajo"></span>
                <span>&lt; 25° Resiliente (Verde)</span>
              </div>
            </div>
          </div>

          <div class="matrix-table-wrap">
            <table class="thermal-matrix-table">
              <thead>
                <tr>
                  <th>Facultad / Unidad</th>
                  <th v-for="eje in chatStore.heatmapData?.ejes || []" :key="eje.id">
                    {{ eje.nombre.split(' ')[0] }}
                  </th>
                </tr>
              </thead>
              <tbody>
                <tr v-for="row in chatStore.heatmapData?.matriz_bidimensional || []" :key="row.facultad">
                  <td>
                    {{ row.facultad }}
                    <div class="cell-note">{{ row.usuarios }} usuarios</div>
                  </td>
                  <td
                    v-for="eje in chatStore.heatmapData?.ejes || []"
                    :key="eje.id"
                    class="thermal-cell"
                    :style="{ backgroundColor: row.scores[eje.id]?.color || '#dc2626', color: contrastText(row.scores[eje.id]?.color || '#dc2626') }"
                    @click="consultarCopilotoPor('Analiza el riesgo térmico de ' + eje.nombre + ' en la facultad de ' + row.facultad + ' y prepara un plan de nivelación.')"
                    :title="'Click para analizar con el copiloto: ' + eje.nombre + ' en ' + row.facultad"
                  >
                    {{ row.scores[eje.id]?.vulnerabilidad ?? 95 }}°
                    <span class="thermal-cell-sub">
                      {{ row.scores[eje.id]?.vencidos ? row.scores[eje.id].vencidos + ' vencido' : row.scores[eje.id]?.nivel }}
                    </span>
                  </td>
                </tr>
              </tbody>
            </table>
          </div>
        </div>
      </section>

      <!-- VISTA 4: RADAR DE COBERTURA MULTIAXIAL POR ESTAMENTO (CONTROL A.3.17 & CLÁUSULA 7.2 ISO 27701) -->
      <section v-show="chatStore.activeTab === 'radar'" class="tab-content-section analytics-section">
        <div class="analytics-header">
          <div class="analytics-title-group">
            <div class="analytics-header-top">
              <div class="analytics-badges">
                <span class="analytics-badge">Control A.3.17 & Cláusula 7.2 ISO/IEC 27701:2025</span>
                <span class="analytics-badge analytics-badge--sim">Cláusula 7.2 (Competencia y Eficacia)</span>
                <span class="analytics-badge analytics-badge--warn">Ley N° 29733 Art. 19</span>
              </div>
              <button
                class="btn-refresh-subtle"
                @click="chatStore.loadRadar()"
                :disabled="chatStore.loadingRadar"
                title="Recargar datos del Radar de Cobertura"
              >
                ↻ {{ chatStore.loadingRadar ? 'Actualizando...' : 'Actualizar' }}
              </button>
            </div>
            <h3>Gráfico de Radar: Cobertura Multiaxial de Capacitación por Estamento Universitario</h3>
            <p class="analytics-subtitle">
              Evaluación geométrica y multidimensional de alcance formativo, masa crítica y eficacia del programa anual PIMS en la comunidad universitaria de la UNSA.
            </p>
          </div>
          <div class="analytics-actions-toolbar">
            <div class="year-selector-group" role="group" aria-label="Periodo anual">
              <button
                v-for="yr in [2024, 2025, 2026]"
                :key="yr"
                class="filter-pill"
                :class="{ active: chatStore.selectedAnio === yr }"
                @click="chatStore.setSelectedAnio(yr)"
              >
                Ciclo {{ yr }}
              </button>
            </div>
          </div>
        </div>

        <div v-if="isCicloHistorico" class="historical-cycle-banner">
          <strong>Ciclo Histórico Cerrado ({{ chatStore.selectedAnio }}):</strong> Cobertura y eficacia históricas de auditoría (solo lectura). Las convocatorias y nivelaciones operativas se ejecutan en el <strong>Ciclo vigente 2026</strong>.
        </div>

        <!-- 1. KPIs EJECUTIVOS DE COBERTURA -->
        <div class="heatmap-kpi-grid">
          <div class="heatmap-kpi-card" :class="kpiCoberturaClass">
            <span class="heatmap-kpi-label">Cobertura Institucional Ponderada</span>
            <span class="heatmap-kpi-value">{{ chatStore.radarData?.kpis?.cobertura_global_pct ?? '--' }}%</span>
            <span class="heatmap-kpi-hint">
              Meta institucional: &gt; 90% (Certificación ISO)
            </span>
          </div>

          <div class="heatmap-kpi-card" :class="kpiEficaciaClass">
            <span class="heatmap-kpi-label">Eficacia Formativa Global</span>
            <span class="heatmap-kpi-value">{{ chatStore.radarData?.kpis?.eficacia_global_pct ?? '--' }}%</span>
            <span class="heatmap-kpi-hint">Tasa de aprobación efectiva con nota &ge; 14</span>
          </div>

          <div class="heatmap-kpi-card termico-optimo">
            <span class="heatmap-kpi-label">Estamento Líder de Cumplimiento</span>
            <span class="heatmap-kpi-value kpi-value-sm text-ok">
              {{ chatStore.radarData?.kpis?.estamento_lider || 'Evaluando...' }}
            </span>
            <span class="heatmap-kpi-hint">Mayor índice de cobertura y aprobación</span>
          </div>

          <div class="heatmap-kpi-card termico-critico">
            <span class="heatmap-kpi-label">Estamento Rezagado / Brecha Crítica</span>
            <span class="heatmap-kpi-value kpi-value-sm text-bad">
              {{ chatStore.radarData?.kpis?.estamento_rezagado || 'Evaluando...' }}
            </span>
            <span class="heatmap-kpi-hint">Mayor vulnerabilidad operativa por falta de inducción</span>
          </div>
        </div>

        <!-- 2. DICTAMEN OFICIAL DEL COPILOTO IA -->
        <div class="brechas-dictamen-card radar-dictamen-card">
          <div class="dictamen-header">
            <div class="dictamen-title-wrap">
              <span class="dictamen-icon" aria-hidden="true"></span>
              <div>
                <h4>Dictamen de Cobertura Multiaxial del Copiloto PIMS UNSA (Agente #8)</h4>
                <div class="dictamen-meta">
                  <span class="termico-code" v-if="chatStore.radarData?.evidencia_documentada_id">
                    ID Evidencia: {{ chatStore.radarData.evidencia_documentada_id }}
                  </span>
                  <span class="dictamen-date" v-if="chatStore.radarData?.fecha_diagnostico">
                    Auditoría: {{ formatFecha(chatStore.radarData.fecha_diagnostico) }}
                  </span>
                  <span class="severity-pill severity-alta">
                    Alcance: Control A.3.17 & Cláusula 7.2 (Competencia)
                  </span>
                </div>
              </div>
            </div>

            <div class="dictamen-btn-group">
              <button
                class="btn-ia-refresh btn-ia-refresh--sim"
                :disabled="chatStore.iaDiagnosingRadar"
                @click="forzarDiagnosticoRadarIA"
                title="Ejecuta una nueva evaluación multiaxial con el LLM"
              >
                <span v-if="chatStore.iaDiagnosingRadar" class="spin-icon" aria-hidden="true"></span>
                {{ chatStore.iaDiagnosingRadar ? 'Computando Radar IA...' : 'Actualizar Radar con IA' }}
              </button>
              <button
                class="btn-copiloto-chat btn-copiloto-chat--sim"
                @click="consultarCopilotoPor('Analiza el gráfico de radar de cobertura y propone una estrategia para nivelar los estamentos rezagados.')"
              >
                Analizar en chat
              </button>
            </div>
          </div>

          <div class="dictamen-body">
            <p class="dictamen-lead">
              {{ chatStore.radarData?.diagnostico_ia?.diagnostico_cobertura || 'Procesando diagnóstico multiaxial de cobertura estamental con IA...' }}
            </p>

            <div v-if="chatStore.radarData?.diagnostico_ia?.estamento_critico_prioritario" class="hallazgos-box hallazgos-box--bad">
              <h5 class="hallazgos-title text-bad">Estamento crítico prioritario para intervención</h5>
              <p class="dictamen-note">
                {{ chatStore.radarData.diagnostico_ia.estamento_critico_prioritario }}
              </p>
            </div>

            <!-- Plan de nivelación estamental -->
            <div v-if="chatStore.radarData?.diagnostico_ia?.plan_nivelacion_estamental?.length" class="dictamen-plan-box">
              <h5 class="plan-title">Plan de nivelación estamental recomendado</h5>
              <div class="plan-grid">
                <div
                  v-for="(plan, pIdx) in chatStore.radarData.diagnostico_ia.plan_nivelacion_estamental"
                  :key="pIdx"
                  class="plan-item-card"
                >
                  <div class="plan-item-top">
                    <span class="plan-step-num">{{ plan.estamento }}</span>
                    <span class="plan-priority-badge" :class="'priority-' + (plan.prioridad?.toLowerCase() || 'alta')">
                      {{ plan.prioridad }}
                    </span>
                  </div>
                  <div class="plan-action-text">{{ plan.accion }}</div>
                  <div class="plan-meta-row">
                    <span class="plan-meta-pill">⏱️ Plazo: {{ plan.plazo_dias }} días</span>
                    <span class="plan-meta-pill plan-meta-pill--sim">
                      Canal: {{ plan.canal || 'LMS UNSA' }}
                    </span>
                  </div>
                  <div class="plan-actions">
                    <button
                      class="cell-action-btn"
                      :disabled="isCicloHistorico"
                      @click="consultarCopilotoPor(`Prepara una campaña inmediata para el estamento de ${plan.estamento}: ${plan.accion}`)"
                    >
                      Ejecutar plan
                    </button>
                    <button
                      class="cell-action-btn cell-action-btn--sim"
                      :disabled="isCicloHistorico"
                      @click="abrirGoogleFormParaEstamento(plan.estamento)"
                    >
                      Google Form
                    </button>
                  </div>
                </div>
              </div>
            </div>

            <!-- Conclusiones de auditoría -->
            <div v-if="chatStore.radarData?.diagnostico_ia?.conclusiones_auditoria?.length" class="hallazgos-box hallazgos-box--sim mt-14">
              <h5 class="hallazgos-title text-brand">Conclusiones de auditoría normativa PIMS</h5>
              <ul class="hallazgos-list">
                <li v-for="(c, cIdx) in chatStore.radarData.diagnostico_ia.conclusiones_auditoria" :key="cIdx">
                  {{ c }}
                </li>
              </ul>
            </div>
          </div>
        </div>

        <!-- 3. GRÁFICO DE RADAR SVG INTERACTIVO Y PANEL DE CONTROL -->
        <div class="radar-main-layout">
          <!-- Gráfico SVG del Radar -->
          <div class="radar-chart-container">
            <div class="radar-chart-header">
              <h4>Polígono Multiaxial de Cobertura Institucional</h4>
              <span class="radar-subtext">5 Estamentos Auditados vs Meta Institucional (90%)</span>
            </div>

            <div class="radar-svg-wrapper">
              <svg viewBox="0 0 300 300" class="radar-svg" aria-label="Gráfico de Radar de Cobertura">
                <!-- Círculos concéntricos de referencia (20%, 40%, 60%, 80%, 100%) -->
                <circle
                  v-for="anillo in [22, 44, 66, 88, 110]"
                  :key="anillo"
                  cx="150"
                  cy="150"
                  :r="anillo"
                  class="radar-grid-ring"
                />

                <!-- Etiquetas de porcentaje en los anillos -->
                <text x="153" y="129" class="radar-ring-label">20%</text>
                <text x="153" y="107" class="radar-ring-label">40%</text>
                <text x="153" y="85" class="radar-ring-label">60%</text>
                <text x="153" y="63" class="radar-ring-label">80%</text>
                <text x="153" y="41" class="radar-ring-label">100%</text>

                <!-- Rayos radiales a cada vértice -->
                <line
                  v-for="(vert, idx) in radarVertices"
                  :key="'line_' + idx"
                  x1="150"
                  y1="150"
                  :x2="vert.x_label"
                  :y2="vert.y_label"
                  class="radar-axis-line"
                />

                <!-- Polígono de Meta Institucional (90% - Línea dorada punteada) -->
                <polygon
                  v-if="puntosPoligonoMeta"
                  :points="puntosPoligonoMeta"
                  class="radar-meta-polygon"
                />

                <!-- Polígono de Cobertura Actual Real -->
                <polygon
                  v-if="puntosPoligonoReal"
                  :points="puntosPoligonoReal"
                  class="radar-real-polygon"
                />

                <!-- Vértices interactivos reales con tooltip hover -->
                <g v-for="(vert, idx) in radarVertices" :key="'dot_' + idx">
                  <circle
                    :cx="vert.x_real"
                    :cy="vert.y_real"
                    r="5"
                    class="radar-vertex-dot"
                    @mouseenter="hoveredVertex = vert"
                    @mouseleave="hoveredVertex = null"
                  />
                  <!-- Etiqueta externa del estamento -->
                  <text
                    :x="vert.x_label"
                    :y="vert.y_label"
                    class="radar-vertex-label"
                    :text-anchor="vert.x_label > 155 ? 'end' : vert.x_label < 145 ? 'start' : 'middle'"
                  >
                    {{ vert.estamento.split(' ')[0] }} ({{ vert.valor }}%)
                  </text>
                </g>
              </svg>

              <!-- Tooltip flotante de vértice activo -->
              <div v-if="hoveredVertex" class="radar-tooltip">
                <div class="tooltip-title">{{ hoveredVertex.estamento }}</div>
                <div class="tooltip-row">
                  <span>Cobertura Real:</span>
                  <strong>{{ hoveredVertex.valor }}%</strong>
                </div>
                <div class="tooltip-row">
                  <span>Meta Institucional:</span>
                  <span>{{ hoveredVertex.meta }}%</span>
                </div>
                <div class="tooltip-row">
                  <span>Brecha:</span>
                  <span class="text-bad">{{ Math.max(0, hoveredVertex.meta - hoveredVertex.valor).toFixed(1) }}%</span>
                </div>
              </div>
            </div>

            <!-- Leyenda del Gráfico de Radar -->
            <div class="radar-legend-bar">
              <div class="radar-legend-item">
                <span class="legend-color-box real-box"></span>
                <span>Cobertura Actual Auditada (Polígono Real)</span>
              </div>
              <div class="radar-legend-item">
                <span class="legend-color-box meta-box"></span>
                <span>Meta Institucional UNSA 90% (Control A.3.17 & Cláusula 7.2)</span>
              </div>
            </div>
          </div>

          <!-- Comparativa de Facultades -->
          <div class="radar-facultades-panel">
            <div class="panel-header-row">
              <h4>Alcance Formativo por Facultad</h4>
              <span class="panel-badge">5 Sedes Académicas</span>
            </div>

            <div class="facultades-progress-list">
              <div
                v-for="(fac, fIdx) in (chatStore.radarData?.facultades || [])"
                :key="fIdx"
                class="facultad-progress-card"
              >
                <div class="fac-card-top">
                  <span class="fac-name">{{ fac.facultad }}</span>
                  <span class="fac-pct" :class="fac.cobertura_pct >= 80 ? 'text-optimo' : fac.cobertura_pct >= 40 ? 'text-alerta' : 'text-critico'">
                    {{ fac.cobertura_pct }}%
                  </span>
                </div>
                <div class="fac-bar-track">
                  <div
                    class="fac-bar-fill"
                    :style="{ width: Math.min(100, fac.cobertura_pct) + '%' }"
                    :class="fac.cobertura_pct >= 80 ? 'fill-optimo' : fac.cobertura_pct >= 40 ? 'fill-alerta' : 'fill-critico'"
                  ></div>
                </div>
                <div class="fac-card-bottom">
                  <span>Padrón: {{ fac.padron_total }} pers. · Inscritos: {{ fac.inscritos }}</span>
                  <button
                    class="btn-fac-action"
                    :disabled="isCicloHistorico"
                    :title="isCicloHistorico ? 'Ciclo histórico cerrado' : 'Enviar convocatoria formativa a esta unidad'"
                    @click="consultarCopilotoPor(`Prepara una convocatoria formativa urgente para la Facultad de ${fac.facultad}`)"
                  >
                    Convocatoria
                  </button>
                </div>
              </div>
            </div>
          </div>
        </div>

        <!-- 4. TABLA DESGLOSADA POR ESTAMENTO UNIVERSITARIO -->
        <div class="brechas-table-card mt-24">
          <div class="brechas-table-header">
            <div>
              <h4>Padrón y Métricas Multiaxiales por Estamento Universitario</h4>
              <p class="brechas-table-subtitle">
                Supervisión cuantitativa de matrícula, aprobación efectiva y brecha respecto a la meta institucional.
              </p>
            </div>
          </div>

          <div class="table-responsive">
            <table class="brechas-table">
              <thead>
                <tr>
                  <th class="col-estamento">Estamento</th>
                  <th class="text-center col-padron">Padrón</th>
                  <th class="text-center col-inscritos">Inscritos</th>
                  <th class="text-center col-aprobados">Aprobados</th>
                  <th class="text-center col-cobertura">% Cobertura</th>
                  <th class="text-center col-eficacia">% Eficacia</th>
                  <th class="text-center col-brecha">Brecha vs Meta</th>
                  <th class="col-estado">Estado Radar</th>
                  <th class="col-acciones">Acciones Preventivas</th>
                </tr>
              </thead>
              <tbody>
                <tr
                  v-for="(em, eIdx) in (chatStore.radarData?.estamentos || [])"
                  :key="eIdx"
                >
                  <td>
                    <div class="cell-identity">
                      <div>
                        <strong>{{ em.nombre }}</strong>
                        <div class="cell-note">
                          {{ em.descripcion }}
                        </div>
                      </div>
                    </div>
                  </td>
                  <td class="text-center fw-600">
                    {{ em.padron_total }}
                  </td>
                  <td class="text-center">
                    {{ em.inscritos }}
                  </td>
                  <td class="text-center text-ok fw-600">
                    {{ em.completados }}
                  </td>
                  <td class="text-center">
                    <span class="severity-pill" :class="'severity-' + em.severidad">
                      {{ em.cobertura_pct }}%
                    </span>
                  </td>
                  <td class="text-center fw-600">
                    {{ em.eficacia_pct }}%
                  </td>
                  <td class="text-center fw-600" :class="em.gap_pct > 0 ? 'text-bad' : 'text-ok'">
                    {{ em.gap_pct > 0 ? '-' + em.gap_pct + '%' : '0%' }}
                  </td>
                  <td>
                    <span class="temp-badge" :class="'temp-badge-' + (em.severidad === 'optimo' ? 'bajo' : em.severidad === 'moderado' ? 'moderado' : 'critico')">
                      {{ em.estado_radar }}
                    </span>
                  </td>
                  <td>
                    <div class="d-flex gap-6 flex-wrap">
                      <button
                        class="cell-action-btn"
                        :class="{ 'btn-disabled-conforme': isCicloHistorico || (em.cobertura_pct >= 100 && em.eficacia_pct >= 100 && em.gap_pct <= 0) }"
                        :disabled="isCicloHistorico || (em.cobertura_pct >= 100 && em.eficacia_pct >= 100 && em.gap_pct <= 0)"
                        :title="(em.cobertura_pct >= 100 && em.eficacia_pct >= 100 && em.gap_pct <= 0) ? 'Estamento con 100% de cobertura y eficacia' : 'Matricular sin asignar, crear evaluación de refuerzo y citar por correo'"
                        @click="nivelarEstamentoCopiloto(em.nombre)"
                      >
                        {{ isCicloHistorico ? 'Histórico' : ((em.cobertura_pct >= 100 && em.eficacia_pct >= 100 && em.gap_pct <= 0) ? 'Al día' : 'Nivelar') }}
                      </button>
                      <button
                        class="cell-action-btn cell-action-btn--sim"
                        :disabled="isCicloHistorico"
                        @click="abrirGoogleFormParaEstamento(em.nombre)"
                      >
                        Google Form
                      </button>
                      <button
                        class="cell-action-btn cell-action-btn--info"
                        :disabled="isCicloHistorico"
                        @click="agendarCalendarioParaEstamento(em.nombre)"
                      >
                        Calendario
                      </button>
                    </div>
                  </td>
                </tr>
              </tbody>
            </table>
          </div>
        </div>
        <div class="brechas-card" v-if="chatStore.radarData?.sedes?.length">
          <div class="brechas-card-header">
            <div class="brechas-card-title-group">
              <h4>Cobertura y Eficacia por Sede Central y Filiales UNSA ({{ chatStore.selectedAnio }})</h4>
              <p>Alcance formativo comparativo en Sede Central, Camaná, Mollendo y El Pedregal.</p>
            </div>
          </div>
          <div class="heatmap-kpi-grid">
            <div v-for="sd in chatStore.radarData.sedes" :key="sd.sede" class="heatmap-kpi-card">
              <span class="heatmap-kpi-label">{{ sd.sede }}</span>
              <span class="heatmap-kpi-value">{{ sd.cobertura_pct }}%</span>
              <span class="heatmap-kpi-hint">
                Padrón: {{ sd.padron_total }} · Inscritos: {{ sd.inscritos }} · Eficacia: {{ sd.eficacia_pct }}%
              </span>
            </div>
          </div>
        </div>
      </section>

      <!-- VISTA 5: EVALUACIONES NOMINALES Y CALENDARIO .ICS -->
      <section v-show="chatStore.activeTab === 'evaluaciones'" class="tab-content-section analytics-section">
        <div class="analytics-header">
          <div class="analytics-title-group">
            <div class="analytics-header-top">
              <div class="analytics-badges">
                <span class="analytics-badge">Cláusula 7.2 (Evaluación de Eficacia) & Cláusula 7.3</span>
                <span class="analytics-badge analytics-badge--neutral">Ciclo {{ chatStore.selectedAnio }}</span>
              </div>
              <button
                class="btn-refresh-subtle"
                @click="chatStore.loadEvaluacionesYCalendario()"
                title="Recargar evaluaciones y cronograma"
              >
                ↻ Actualizar
              </button>
            </div>
            <h3>Evaluaciones Formativas y Cronograma de Concienciación</h3>
            <p class="analytics-subtitle">
              Gestión nominal de formularios con token único por persona, calificación automática y eventos con enlace directo a calendario.
            </p>
          </div>
          <div class="analytics-actions-toolbar">
            <div class="year-selector-group">
              <button
                v-for="yr in [2024, 2025, 2026]"
                :key="yr"
                class="filter-pill"
                :class="{ active: chatStore.selectedAnio === yr }"
                @click="chatStore.setSelectedAnio(yr)"
              >
                Ciclo {{ yr }}
              </button>
            </div>
          </div>
        </div>

        <div v-if="isCicloHistorico" class="historical-cycle-banner">
          <strong>Ciclo Histórico Cerrado ({{ chatStore.selectedAnio }}):</strong> Evidencia histórica de evaluaciones y eventos realizados. Los eventos y formularios activos corresponden al <strong>Ciclo 2026</strong>.
        </div>

        <!-- Interpretación del Copiloto IA para Evaluaciones y Calendario -->
        <div class="brechas-dictamen-card">
          <div class="dictamen-header">
            <div class="dictamen-title-wrap">
              <span class="dictamen-icon" aria-hidden="true"></span>
              <div>
                <h4>Interpretación de Eficacia y Asistencia — Copiloto PIMS UNSA (Agente #8)</h4>
                <div class="dictamen-meta">
                  <span class="dictamen-code">Cláusula 7.2 & 7.3 ISO/IEC 27701:2025</span>
                  <span class="severity-pill" :class="evaluacionesAnalisisIA.severidadClass">
                    {{ evaluacionesAnalisisIA.etiqueta }}
                  </span>
                </div>
              </div>
            </div>
            <div class="dictamen-btn-group">
              <button
                class="btn-copiloto-chat"
                @click="consultarCopilotoPor(`Analiza los resultados de evaluaciones de eficacia y asistencia a talleres del ciclo ${chatStore.selectedAnio} y recomienda mejoras bajo Cláusula 7.2 ISO 27701.`)"
              >
                Analizar en chat
              </button>
            </div>
          </div>
          <div class="dictamen-body">
            <p class="dictamen-lead">{{ evaluacionesAnalisisIA.resumen }}</p>
            <p class="dictamen-note mt-8 muted">{{ evaluacionesAnalisisIA.recomendacion }}</p>
          </div>
        </div>

        <!-- Mis evaluaciones asignadas (bandeja personal del usuario conectado) -->
        <div class="brechas-card" v-if="chatStore.misEvaluaciones.length">
          <div class="brechas-card-header">
            <div class="brechas-card-title-group">
              <h4>Mis Evaluaciones Asignadas (Bandeja personal de: {{ authStore.user?.nombre }})</h4>
              <p>
                Formularios asignados directamente a tu cuenta personal (<code>{{ authStore.user?.rol }}</code>).
                Para revisar las notas y enlaces de todo el personal UNSA por sede, usa la tabla institucional de abajo.
              </p>
            </div>
          </div>
          <div class="brechas-table-wrap">
            <table class="brechas-table">
              <thead>
                <tr>
                  <th>Evaluación</th>
                  <th>Curso</th>
                  <th>Ciclo</th>
                  <th>Estado</th>
                  <th>Nota</th>
                  <th>Acción</th>
                </tr>
              </thead>
              <tbody>
                <tr v-for="ev in chatStore.misEvaluaciones" :key="ev.form_id">
                  <td><strong>{{ ev.titulo }}</strong></td>
                  <td><code>{{ ev.curso_id }}</code></td>
                  <td>{{ ev.periodo_anio }}</td>
                  <td>
                    <span class="severity-pill" :class="ev.estado_invitacion === 'respondido' ? 'severity-conforme' : 'severity-moderado'">
                      {{ ev.estado_invitacion }}
                    </span>
                  </td>
                  <td>{{ ev.puntaje_obtenido !== null && ev.puntaje_obtenido !== undefined ? ev.puntaje_obtenido + '%' : '--' }}</td>
                  <td>
                    <router-link :to="ev.ruta_evaluacion" class="btn-table-action">
                      {{ ev.estado_invitacion === 'respondido' ? 'Ver Nota' : 'Responder' }}
                    </router-link>
                  </td>
                </tr>
              </tbody>
            </table>
          </div>
        </div>

        <!-- Formularios institucionales y resultados nominales -->
        <div class="brechas-card">
          <div class="brechas-card-header">
            <div class="brechas-card-title-group">
              <h4>Formularios de Capacitación (Ciclo {{ chatStore.selectedAnio }})</h4>
              <p>Seguimiento de participación, promedio de aprobación y registro nominal auditable.</p>
            </div>
          </div>
          <div class="brechas-table-wrap">
            <table class="brechas-table">
              <thead>
                <tr>
                  <th>ID / Título</th>
                  <th>Curso</th>
                  <th>Estado</th>
                  <th>Participación</th>
                  <th>Aprobados</th>
                  <th>Promedio</th>
                  <th>Acciones</th>
                </tr>
              </thead>
              <tbody>
                <tr v-for="f in chatStore.formulariosList" :key="f.id">
                  <td>
                    <code>{{ f.id }}</code>
                    <div style="font-weight: 600;">{{ f.titulo }}</div>
                  </td>
                  <td><code>{{ f.curso_id || 'N/A' }}</code></td>
                  <td><span class="table-iso-tag">{{ f.estado }}</span></td>
                  <td>{{ f.total_respondidos }} / {{ f.total_invitados }}</td>
                  <td>{{ f.aprobados }}</td>
                  <td><strong>{{ f.puntaje_promedio }}%</strong></td>
                  <td>
                    <div class="d-flex gap-6 flex-wrap">
                      <button
                        v-if="authStore.isAdmin || authStore.user?.rol === 'jefe' || authStore.user?.rol === 'auditor'"
                        class="btn-table-action"
                        :disabled="loadingResultadosId === f.id"
                        @click="verResultadosNominales(f.id)"
                      >
                        {{ loadingResultadosId === f.id ? 'Cargando...' : 'Resultados' }}
                      </button>
                      <button
                        v-if="authStore.isAdmin || authStore.user?.rol === 'jefe' || authStore.user?.rol === 'auditor'"
                        class="cell-action-btn cell-action-btn--info"
                        @click="exportarRegistroFormPdf(f.id)"
                      >
                        PDF REG-7.2
                      </button>
                    </div>
                  </td>
                </tr>
              </tbody>
            </table>
          </div>
        </div>

        <!-- Modal de detalle nominal del formulario seleccionado -->
        <div v-if="resultadosDetalle" class="gform-modal-overlay" @click.self="resultadosDetalle = null">
          <div class="gform-modal-card" style="max-width: 900px; width: 95vw;">
            <div class="gform-header">
              <div class="d-flex justify-between align-center gap-8" style="display:flex; justify-content:space-between; align-items:flex-start; gap:12px;">
                <div>
                  <span class="badge-pims">Registro Nominal · {{ resultadosDetalle.formulario.id }}</span>
                  <h3 style="margin-top: 8px;">{{ resultadosDetalle.formulario.titulo }}</h3>
                  <p style="margin-top: 4px; color: var(--mute); font-size: 0.9rem;">
                    Participación: <strong>{{ resultadosDetalle.metricas.tasa_participacion_pct }}%</strong>
                    ({{ resultadosDetalle.metricas.total_respondidos }}/{{ resultadosDetalle.metricas.total_invitados }}) ·
                    Aprobación: <strong>{{ resultadosDetalle.metricas.tasa_aprobacion_pct }}%</strong> ·
                    Promedio: <strong>{{ resultadosDetalle.metricas.puntaje_promedio }}%</strong>
                  </p>
                </div>
                <button class="filter-pill" @click="resultadosDetalle = null">Cerrar</button>
              </div>
            </div>
            <div class="brechas-table-wrap" style="max-height: 60vh; overflow-y: auto; padding: 14px 22px 22px;">
              <table class="brechas-table">
                <thead>
                  <tr>
                    <th>Persona</th>
                    <th>Rol / Facultad</th>
                    <th>Sede / Modalidad</th>
                    <th>Estado</th>
                    <th>Nota</th>
                    <th>Enlace Nominal Único</th>
                  </tr>
                </thead>
                <tbody>
                  <tr v-for="inv in (resultadosDetalle.invitados || [])" :key="inv.user_id">
                    <td><strong>{{ inv.nombre }}</strong><div style="font-size: 0.75rem; color: var(--mute);">{{ inv.email }}</div></td>
                    <td>{{ inv.rol }} · {{ inv.facultad }}</td>
                    <td>
                      <span class="table-iso-tag">{{ inv.sede || 'Sede Central' }}</span>
                      <div style="font-size: 0.74rem; color: var(--mute); margin-top: 2px;">{{ inv.modalidad_contrato || inv.rol }}</div>
                    </td>
                    <td>
                      <span class="severity-pill" :class="inv.estado === 'respondido' ? 'severity-conforme' : 'severity-moderado'">
                        {{ inv.estado }}
                      </span>
                    </td>
                    <td>
                      <strong v-if="resultadosPorUsuario[inv.user_id]">
                        {{ resultadosPorUsuario[inv.user_id].puntaje_obtenido }}%
                      </strong>
                      <span v-else style="color: var(--mute);">--</span>
                    </td>
                    <td>
                      <div class="d-flex gap-6 flex-wrap" style="align-items:center;">
                        <a :href="appPath(`/evaluacion/${resultadosDetalle.formulario.id}?token=${extraerTokenUrl(inv.enlace_personal)}`)" target="_blank">
                          Abrir como {{ inv.user_id }}
                        </a>
                        <button
                          v-if="resultadosPorUsuario[inv.user_id] && !resultadosPorUsuario[inv.user_id].aprobado"
                          class="btn-table-action"
                          :disabled="generandoNivelacionUser === inv.user_id"
                          @click="generarRefuerzoPorFallos(resultadosDetalle.formulario.id, inv.user_id)"
                          title="Crea una nueva evaluación cubriendo los controles/temas que falló en este test"
                        >
                          {{ generandoNivelacionUser === inv.user_id ? 'Creando...' : 'Generar Refuerzo' }}
                        </button>
                      </div>
                    </td>
                  </tr>
                  <tr v-if="!(resultadosDetalle.invitados || []).length">
                    <td colspan="6" style="text-align: center; color: var(--mute); padding: 18px;">
                      No hay invitados registrados en este formulario todavía.
                    </td>
                  </tr>
                </tbody>
              </table>
            </div>
          </div>
        </div>

        <!-- Eventos de calendario y descarga .ics -->
        <div class="brechas-card">
          <div class="brechas-card-header">
            <div class="brechas-card-title-group">
              <h4>Cronograma de Talleres y Simulacros (Ciclo {{ chatStore.selectedAnio }})</h4>
              <p>Eventos institucionales con enlace de reunión, archivo .ics estándar y registro de asistencia.</p>
            </div>
          </div>
          <div class="brechas-table-wrap">
            <table class="brechas-table">
              <thead>
                <tr>
                  <th>Evento</th>
                  <th>Fecha</th>
                  <th>Ubicación</th>
                  <th>Estado</th>
                  <th>Asistencia</th>
                  <th>Acciones</th>
                </tr>
              </thead>
              <tbody>
                <tr v-for="ev in chatStore.eventosList" :key="ev.id">
                  <td><strong>{{ ev.titulo }}</strong></td>
                  <td>{{ formatFecha(ev.fecha_inicio) }}</td>
                  <td>{{ ev.ubicacion }}</td>
                  <td><span class="table-iso-tag">{{ ev.estado }}</span></td>
                  <td>{{ ev.asistencias_resumen?.asistio || 0 }} asist. / {{ (ev.asistencias_resumen?.convocado || 0) + (ev.asistencias_resumen?.asistio || 0) }} conv.</td>
                  <td>
                    <div class="d-flex gap-6 flex-wrap align-center">
                      <template v-if="ev.estado !== 'realizado' && !isCicloHistorico">
                        <a
                          v-if="ev.google_calendar_url"
                          :href="ev.google_calendar_url"
                          target="_blank"
                          rel="noopener"
                          class="btn-table-action"
                        >
                          Google Calendar
                        </a>
                        <a
                          v-if="ev.outlook_calendar_url"
                          :href="ev.outlook_calendar_url"
                          target="_blank"
                          rel="noopener"
                          class="btn-table-action"
                        >
                          Outlook
                        </a>
                        <a
                          v-if="ev.enlace_reunion"
                          :href="ev.enlace_reunion"
                          target="_blank"
                          rel="noopener"
                          class="btn-table-action"
                        >
                          Sala Virtual
                        </a>
                        <button class="cell-action-btn cell-action-btn--sim" @click="marcarMiAsistencia(ev.id)">Confirmar asistencia</button>
                      </template>
                      <span v-else class="severity-pill severity-conforme">Cerrado (Evidencia)</span>
                      <button class="btn-table-action" @click="descargarIcs(ev.id)">.ICS</button>
                    </div>
                  </td>
                </tr>
              </tbody>
            </table>
          </div>
        </div>
      </section>

      <!-- VISTA 6: PUENTE DE INTEGRACIÓN PIMS (JSON + PLANTILLA #09) -->
      <section v-show="chatStore.activeTab === 'integracion'" class="tab-content-section analytics-section">
        <div class="analytics-header">
          <div class="analytics-title-group">
            <div class="analytics-header-top">
              <div class="analytics-badges">
                <span class="analytics-badge">Interoperabilidad Multiagente (G8 / Auditoría / Riesgos → G1)</span>
                <span class="analytics-badge analytics-badge--neutral">Cero PII en Payloads</span>
              </div>
              <button
                class="btn-refresh-subtle"
                @click="chatStore.loadIntegracionData()"
                title="Recargar JSON de interoperabilidad"
              >
                ↻ Actualizar JSON
              </button>
            </div>
            <h3>Puente de Integración PIMS & Plantilla Oficial #09</h3>
            <p class="analytics-subtitle">
              Recepción de incidentes/hallazgos en JSON sin PII, exportación oficial de <code>Plan_de_capacitacion_y_concienciacion_ES.docx</code>
              y salidas JSON para Indicadores y SoA (A.7.2.2 / A.3.17).
            </p>
          </div>
          <div class="analytics-actions-toolbar">
            <button class="btn-export-doc" @click="exportarPlan09" :disabled="exportandoDoc">
              {{ exportandoDoc ? 'Generando...' : 'Descargar Plantilla #09 Llena (DOCX)' }}
            </button>
            <button class="btn-export-pdf" @click="exportarMuestraRegistro" :disabled="exportandoDoc">
              Muestra Registro 3 Filas (DOCX)
            </button>
          </div>
        </div>

        <!-- Simulador de Evento Inter-Agente -->
        <div class="brechas-card">
          <div class="brechas-card-header">
            <div class="brechas-card-title-group">
              <h4>Simulador de Recepción JSON (G8 Incidentes / Auditoría / Riesgos → Agente #1)</h4>
              <p>Prueba en vivo el endpoint <code>POST /integracion/evento-pims</code> sin PII.</p>
            </div>
            <button class="btn-ia-refresh" @click="simularEventoG8" :disabled="simulandoEvento">
              {{ simulandoEvento ? 'Procesando...' : 'Simular Evento G8 → G1' }}
            </button>
          </div>
          <div class="integracion-grid">
            <div class="json-box">
              <div class="json-box-title">Payload Entrada (G8 → G1)</div>
              <pre class="json-pre">{{ JSON.stringify(simPayload, null, 2) }}</pre>
            </div>
            <div class="json-box">
              <div class="json-box-title">Respuesta JSON Estructurada (G1 → PIMS)</div>
              <pre class="json-pre">{{ simResponse ? JSON.stringify(simResponse, null, 2) : 'Haz clic en "Simular Evento G8 → G1" para ejecutar el flujo completo.' }}</pre>
            </div>
          </div>
        </div>

        <!-- Campañas de Integración Registradas -->
        <div class="brechas-card">
          <div class="brechas-card-header">
            <div class="brechas-card-title-group">
              <h4>Campañas Derivadas de Otros Agentes</h4>
              <p>Trazabilidad de planes formativos disparados por incidentes, auditorías o riesgos.</p>
            </div>
          </div>
          <div class="brechas-table-wrap">
            <table class="brechas-table">
              <thead>
                <tr>
                  <th>Referencia / Origen</th>
                  <th>Lección Aprendida (Sin PII)</th>
                  <th>Controles</th>
                  <th>Estado</th>
                  <th>Cierre</th>
                  <th>Acción</th>
                </tr>
              </thead>
              <tbody>
                <tr v-for="c in chatStore.campanasList" :key="c.id">
                  <td>
                    <strong>{{ c.referencia_id }}</strong>
                    <div style="font-size: 0.75rem; color: var(--mute);">{{ c.origen_agente }} ({{ c.periodo_anio }})</div>
                  </td>
                  <td style="max-width: 320px;">{{ c.lecciones_aprendidas }}</td>
                  <td><span class="table-iso-tag">{{ (c.controles_iso || []).join(', ') }}</span></td>
                  <td><span class="severity-pill" :class="c.estado === 'cerrada' ? 'severity-conforme' : 'severity-moderado'">{{ c.estado }}</span></td>
                  <td>{{ c.metricas_cierre?.aprobados || 0 }}/{{ c.metricas_cierre?.convocados || 0 }} ({{ c.metricas_cierre?.tasa_cierre_pct || 0 }}%)</td>
                  <td>
                    <div class="d-flex gap-6 flex-wrap" style="align-items:center;">
                      <button
                        v-if="c.estado === 'pendiente_despacho'"
                        class="btn-table-action"
                        @click="despacharCampanaUI(c.id)"
                      >
                        Aprobar y Despachar
                      </button>
                      <template v-else>
                        <button
                          v-if="c.formulario_id"
                          class="btn-table-action"
                          @click="verResultadosNominales(c.formulario_id)"
                        >
                          Ver Resultados
                        </button>
                        <span style="font-size: 0.78rem; color: var(--mute);">Form: <code>{{ c.formulario_id }}</code></span>
                      </template>
                    </div>
                  </td>
                </tr>
              </tbody>
            </table>
          </div>
        </div>

        <!-- Salidas JSON hacia Indicadores y SoA -->
        <div class="brechas-card">
          <div class="brechas-card-header">
            <div class="brechas-card-title-group">
              <h4>Salidas JSON Estandarizadas hacia el PIMS (Indicadores / Minutas #11 y SoA #06)</h4>
              <p>Contratos consumibles vía <code>GET /integracion/indicadores</code> y <code>GET /integracion/soa/a3-17</code>.</p>
            </div>
          </div>
          <div class="integracion-grid">
            <div class="json-box">
              <div class="json-box-title">SoA Control A.7.2.2 / A.3.17 (Doc #06)</div>
              <pre class="json-pre">{{ JSON.stringify(chatStore.soaA317 || {}, null, 2) }}</pre>
            </div>
            <div class="json-box">
              <div class="json-box-title">Indicadores PIMS (Doc #11 Minutas)</div>
              <pre class="json-pre">{{ JSON.stringify(chatStore.indicadoresIntegracion || {}, null, 2) }}</pre>
            </div>
          </div>
        </div>
      </section>
    </main>

    <!-- Modal Interactivo Estilo Google Forms -->
    <ModalGoogleForm />
  </div>
</template>

<script setup>
import { ref, onMounted, onUnmounted, nextTick, watch, computed } from 'vue';
import { api } from '../api';
import { useAuthStore } from '../stores/auth';
import { useChatStore } from '../stores/chat';
import Sidebar from '../components/Sidebar.vue';
import ChatMessage from '../components/ChatMessage.vue';
import TarjetaConfirmacion from '../components/TarjetaConfirmacion.vue';
import ModalGoogleForm from '../components/ModalGoogleForm.vue';
import { appPath } from '../session';

const authStore = useAuthStore();
const chatStore = useChatStore();

const inputMessage = ref('');
const messagesContainer = ref(null);
const textareaRef = ref(null);
const selectedRol = ref('todos');
const exportandoDoc = ref(false);
const resultadosDetalle = ref(null);
const loadingResultadosId = ref(null);
const generandoNivelacionUser = ref(null);
const resultadosPorUsuario = computed(() => {
  const map = {};
  for (const r of (resultadosDetalle.value?.respuestas || [])) {
    map[r.user_id] = r;
  }
  return map;
});
const simulandoEvento = ref(false);
const simResponse = ref(null);
const simPayload = ref({
  schema_version: '1.0',
  trace_id: 'flow_inc_demo_2026',
  origen_agente: 'G8_incidentes_brechas',
  tipo_evento: 'incidente_lecciones_aprendidas',
  datos: {
    referencia_id: 'INC-2026-099',
    periodo_anio: 2026,
    severidad: 'ALTA',
    riesgo_escala_iso: 4,
    controles_iso: ['A.3.11', 'A.3.17'],
    unidad_afectada: 'Administración Central',
    estamentos_objetivo: ['administrativo', 'docente'],
    lecciones_aprendidas: 'Envío de nóminas académicas sin cifrado y reporte al DPO después de 24 horas.'
  },
  solicitud: {
    accion: 'proponer_plan_y_preparar_evaluacion',
    generar_formulario: true,
    plazo_cierre_dias: 15
  }
});

const sugerenciasAcciones = computed(() => {
  if (authStore.isAdmin) {
    return [
      'Compara la evolución 2024-2026 por sede (Central, Camaná, Mollendo, El Pedregal), docentes vs CAS y notas pre vs post',
      'Detecta desaprobados/inasistentes, en progreso y al día en la BD y envía citaciones diferenciadas por estatus',
      'Genera un formulario de capacitación tipo Google Forms sobre la Ley 29733',
      'Agenda un recordatorio en el calendario para el taller de phishing del lunes',
      'Genera un análisis de brechas de competencia por rol (Skill Gap Analysis)',
      'Inscribe a todos los docentes de Ingeniería en el curso f001'
    ];
  }
  return [
    '¿Qué cursos de privacidad tengo pendientes?',
    '¿Qué dice el control A.3.17 de ISO 27701?',
    '¿Cómo reportar una brecha de datos?',
    '¿Cuáles son mis obligaciones bajo la Ley 29733?'
  ];
});

// Control de ciclo histórico (Normativa PIMS UNSA / ISO 27701 Cláusula 9.1)
const isCicloHistorico = computed(() => Number(chatStore.selectedAnio || 2026) < 2026);

const evaluacionesAnalisisIA = computed(() => {
  const forms = chatStore.formulariosList || [];
  const eventos = chatStore.eventosList || [];
  const invTotal = forms.reduce((acc, f) => acc + (Number(f.total_invitados) || 0), 0);
  const respTotal = forms.reduce((acc, f) => acc + (Number(f.total_respondidos) || 0), 0);
  const aprobTotal = forms.reduce((acc, f) => acc + (Number(f.aprobados) || 0), 0);
  const partPct = invTotal > 0 ? Math.round((respTotal / invTotal) * 1000) / 10 : 0;
  const aprobPct = respTotal > 0 ? Math.round((aprobTotal / respTotal) * 1000) / 10 : 0;

  let convTotal = 0;
  let asistTotal = 0;
  for (const ev of eventos) {
    const r = ev.asistencias_resumen || {};
    const a = Number(r.asistio) || 0;
    const c = Number(r.convocado) || 0;
    asistTotal += a;
    convTotal += a + c;
  }
  const asistPct = convTotal > 0 ? Math.round((asistTotal / convTotal) * 1000) / 10 : 0;

  if (!forms.length && !eventos.length) {
    return {
      etiqueta: 'Sin registros en el ciclo',
      severidadClass: 'severity-moderado',
      resumen: `No se registran evaluaciones nominales ni talleres en el Ciclo ${chatStore.selectedAnio}.`,
      recomendacion: 'Crea una evaluación desde el Copiloto o cambia al Ciclo 2026 para revisar el seguimiento activo.'
    };
  }

  const ok = aprobPct >= 80 && partPct >= 70;
  return {
    etiqueta: ok ? 'Eficacia Conforme (Cláusula 7.2)' : 'Requiere Seguimiento',
    severidadClass: ok ? 'severity-conforme' : 'severity-moderado',
    resumen:
      `En el Ciclo ${chatStore.selectedAnio} se auditan ${forms.length} formularios nominales (${respTotal}/${invTotal} respuestas, ` +
      `${partPct}% participación y ${aprobPct}% de aprobación sobre respondidos) junto con ${eventos.length} sesiones del cronograma ` +
      `(${asistTotal}/${convTotal} asistencias confirmadas, ${asistPct}%).`,
    recomendacion: isCicloHistorico.value
      ? 'Ciclo histórico cerrado: esta interpretación documenta el cumplimiento demostrado para auditorías retrospectivas de ISO 27701.'
      : (ok
          ? 'La tasa de aprobación y participación evidencia toma de conciencia efectiva; exporta los registros PDF REG-7.2 como respaldo.'
          : 'Prioriza recordatorios a convocados pendientes de responder y programa sesiones de refuerzo para elevar la eficacia por encima del 80%.')
  };
});

// KPIs reactivos
const kpiGapClass = computed(() => {
  const gap = chatStore.matrizBrechas?.kpis?.gap_promedio_pct;
  if (gap === undefined || gap === null) return '';
  if (gap > 40) return 'critical-kpi';
  if (gap > 15) return 'warning-kpi';
  return 'success-kpi';
});

const kpiCumplimientoClass = computed(() => {
  const c = chatStore.matrizBrechas?.kpis?.cumplimiento_global_pct;
  if (c === undefined || c === null) return '';
  if (c >= 85) return 'success-kpi';
  if (c >= 50) return 'warning-kpi';
  return 'critical-kpi';
});

// Competencias aplanadas para la tabla matricial
const competenciasFiltradas = computed(() => {
  const roles = chatStore.matrizBrechas?.roles || [];
  const filtrados = (selectedRol.value === 'todos')
    ? roles
    : roles.filter(r => r.rol === selectedRol.value);

  const lista = [];
  for (const r of filtrados) {
    for (const c of (r.competencias || [])) {
      lista.push({
        ...c,
        rol: r.rol,
        nombre_rol: r.nombre_rol,
        total_usuarios: r.total_usuarios
      });
    }
  }
  return lista;
});

// Personal afectado filtrado por rol
const personalAfectadoFiltrado = computed(() => {
  const roles = chatStore.matrizBrechas?.roles || [];
  const filtrados = (selectedRol.value === 'todos')
    ? roles
    : roles.filter(r => r.rol === selectedRol.value);

  const map = new Map();
  for (const r of filtrados) {
    for (const p of (r.personal_afectado || [])) {
      if (!map.has(p.user_id)) {
        map.set(p.user_id, { ...p, rol: r.nombre_rol });
      }
    }
  }
  return Array.from(map.values());
});

function formatFecha(isoStr) {
  if (!isoStr) return '';
  try {
    const d = new Date(isoStr);
    return d.toLocaleDateString('es-PE', {
      day: '2-digit',
      month: 'short',
      year: 'numeric',
      hour: '2-digit',
      minute: '2-digit'
    });
  } catch {
    return isoStr;
  }
}

function contrastText(hex) {
  if (!hex) return '#fff';
  const clean = hex.replace('#', '');
  if (clean.length !== 6) return '#fff';
  const r = parseInt(clean.slice(0, 2), 16) / 255;
  const g = parseInt(clean.slice(2, 4), 16) / 255;
  const b = parseInt(clean.slice(4, 6), 16) / 255;
  const linear = (value) => (value <= 0.03928 ? value / 12.92 : ((value + 0.055) / 1.055) ** 2.4);
  const luminance = 0.2126 * linear(r) + 0.7152 * linear(g) + 0.0722 * linear(b);
  return luminance > 0.2 ? '#0b0e16' : '#fff';
}

async function forzarDiagnosticoIA() {
  try {
    await chatStore.ejecutarDiagnosticoBrechasIA();
  } catch (err) {
    alert(`No se pudo generar el diagnóstico con IA: ${err.message}`);
  }
}

function remediarConCopiloto(nombreRol, cursoTitulo, count) {
  consultarCopilotoPor(
    `Prepara un plan de nivelación urgente para el estamento de ${nombreRol} respecto al curso '${cursoTitulo}' (Control A.3.17 / ISO 27701). Hay ${count} cursos pendientes o sin asignar.`
  );
}

function asignarCursosUsuario(userId, nombre) {
  consultarCopilotoPor(
    `Inscribe y asigna a ${nombre} (${userId}) todos sus cursos obligatorios sin asignar en el PIMS y LMS.`
  );
}

function notificarUsuarioIndividual(userId, nombre) {
  consultarCopilotoPor(
    `Redacta una convocatoria formal por correo para ${nombre} (${userId}) advirtiéndole sobre sus cursos de privacidad pendientes conforme a la Ley 29733 y el control A.3.17 de ISO 27701.`
  );
}

// KPIs reactivos de Heatmap
const kpiSensibilizacionClass = computed(() => {
  const sens = chatStore.heatmapData?.kpis?.indice_global_sensibilizacion;
  if (sens === undefined || sens === null) return '';
  if (sens >= 80) return 'termico-optimo';
  if (sens >= 40) return 'termico-alerta';
  return 'termico-critico';
});

const kpiVulnerabilidadClass = computed(() => {
  const vuln = chatStore.heatmapData?.kpis?.vulnerabilidad_promedio_pct;
  if (vuln === undefined || vuln === null) return '';
  if (vuln > 70) return 'termico-critico';
  if (vuln > 40) return 'termico-alerta';
  return 'termico-optimo';
});

async function forzarDiagnosticoHeatmapIA() {
  try {
    await chatStore.ejecutarDiagnosticoHeatmapIA();
  } catch (err) {
    alert(`No se pudo generar la termografía con IA: ${err.message}`);
  }
}

function simularCampanaEje(eje) {
  const nombre = eje?.nombre || eje;
  const controlIso = eje?.control_iso || 'A.3.17';
  const cursos = Array.isArray(eje?.cursos_asociados) && eje.cursos_asociados.length
    ? eje.cursos_asociados.join(', ')
    : 'f001, f003';
  consultarCopilotoPor(
    `Inicia la campaña preventiva focalizada para el eje '${nombre}' (${controlIso} / cursos ${cursos}) dirigida exclusivamente al personal con brecha o vencimiento en este eje.`
  );
}

// Radar de Cobertura Multiaxial
const hoveredVertex = ref(null);

const kpiCoberturaClass = computed(() => {
  const cob = chatStore.radarData?.kpis?.cobertura_global_pct;
  if (cob === undefined || cob === null) return '';
  if (cob >= 90) return 'termico-optimo';
  if (cob >= 65) return 'termico-alerta';
  return 'termico-critico';
});

const kpiEficaciaClass = computed(() => {
  const ef = chatStore.radarData?.kpis?.eficacia_global_pct;
  if (ef === undefined || ef === null) return '';
  if (ef >= 70) return 'termico-optimo';
  if (ef >= 40) return 'termico-alerta';
  return 'termico-critico';
});

const radarVertices = computed(() => {
  return chatStore.radarData?.radar_chart?.vertices || [];
});

const puntosPoligonoReal = computed(() => {
  const verts = radarVertices.value;
  if (!verts.length) return '';
  return verts.map(v => `${v.x_real},${v.y_real}`).join(' ');
});

const puntosPoligonoMeta = computed(() => {
  const verts = radarVertices.value;
  if (!verts.length) return '';
  return verts.map(v => `${v.x_meta},${v.y_meta}`).join(' ');
});

async function forzarDiagnosticoRadarIA() {
  try {
    await chatStore.ejecutarDiagnosticoRadarIA();
  } catch (err) {
    alert(`No se pudo generar el diagnóstico multiaxial con IA: ${err.message}`);
  }
}

function nivelarEstamentoCopiloto(nombreEstamento) {
  consultarCopilotoPor(
    `Ejecuta nivelación operativa (matrícula de sin asignar, evaluación de refuerzo y citación por correo) para el estamento de ${nombreEstamento}.`
  );
}

function abrirGoogleFormParaEstamento(nombreEstamento) {
  consultarCopilotoPor(
    `Genera un formulario de evaluación y diagnóstico tipo Google Forms para el estamento de ${nombreEstamento} sobre la Ley 29733 e ISO 27701, con preguntas de opción múltiple y escala.`
  );
}

function agendarCalendarioParaEstamento(nombreEstamento) {
  consultarCopilotoPor(
    `Programa un evento y recordatorio en el calendario institucional para el estamento de ${nombreEstamento} sobre el taller de privacidad de datos personales.`
  );
}

function handleWindowRefresh() {
  chatStore.refreshActiveTabData();
}

function handleStorageRefresh(ev) {
  if (ev.key === 'pims_last_eval_update') {
    chatStore.refreshActiveTabData();
    chatStore.loadMatrizBrechas(null, chatStore.selectedAnio, chatStore.selectedBrechasSede);
    chatStore.loadRadar();
    chatStore.loadHeatmap();
    if (resultadosDetalle.value?.formulario?.id) {
      verResultadosNominales(resultadosDetalle.value.formulario.id);
    }
  }
}

onMounted(async () => {
  window.addEventListener('focus', handleWindowRefresh);
  window.addEventListener('storage', handleStorageRefresh);
  await chatStore.loadConversaciones();
  await chatStore.loadMatrizBrechas();
  await chatStore.loadHeatmap();
  await chatStore.loadRadar();
  scrollToBottom();
});

onUnmounted(() => {
  window.removeEventListener('focus', handleWindowRefresh);
  window.removeEventListener('storage', handleStorageRefresh);
});

watch(
  () => chatStore.activeTab,
  (newTab) => {
    chatStore.refreshActiveTabData(newTab);
  }
);

watch(
  () => chatStore.mensajes.length,
  () => {
    nextTick(scrollToBottom);
  }
);

watch(
  () => chatStore.streamingText,
  () => {
    nextTick(scrollToBottom);
  }
);

watch(
  () => chatStore.pendingApproval,
  () => {
    nextTick(scrollToBottom);
  }
);

function scrollToBottom() {
  if (messagesContainer.value) {
    messagesContainer.value.scrollTop = messagesContainer.value.scrollHeight;
  }
}

function autoResize(e) {
  const target = e.target;
  target.style.height = 'auto';
  target.style.height = `${Math.min(target.scrollHeight, 120)}px`;
}

async function handleSendMessage() {
  const text = inputMessage.value.trim();
  if (!text || chatStore.isStreaming) return;

  inputMessage.value = '';
  if (textareaRef.value) {
    textareaRef.value.style.height = 'auto';
  }

  await chatStore.sendUserMessage(text);
}

function ejecutarSugerencia(texto) {
  inputMessage.value = texto;
  handleSendMessage();
}

async function handleConfirmApproval() {
  await chatStore.respondApproval(true);
}

async function handleCancelApproval() {
  await chatStore.respondApproval(false);
}

async function consultarCopilotoPor(texto) {
  chatStore.setActiveTab('chat');
  await nextTick();
  inputMessage.value = texto;
  await handleSendMessage();
}

async function exportarPlan09() {
  exportandoDoc.value = true;
  try {
    await api.descargarArchivoAutenticado(
      `/exportar/plan-capacitacion?anio=${chatStore.selectedAnio}`,
      `Plan_Capacitacion_y_Concienciacion_UNSA_${chatStore.selectedAnio}.docx`
    );
  } catch (err) {
    alert(`Error exportando Plan #09: ${err.message}`);
  } finally {
    exportandoDoc.value = false;
  }
}

async function exportarMuestraRegistro() {
  exportandoDoc.value = true;
  try {
    await api.descargarArchivoAutenticado(
      `/exportar/muestra-registro?anio=${chatStore.selectedAnio}`,
      `Registro_Muestra_3_Filas_PIMS_${chatStore.selectedAnio}.docx`
    );
  } catch (err) {
    alert(`Error exportando muestra de 3 filas: ${err.message}`);
  } finally {
    exportandoDoc.value = false;
  }
}

async function exportarBrechasPdf() {
  exportandoDoc.value = true;
  try {
    await api.descargarArchivoAutenticado(
      `/exportar/brechas?anio=${chatStore.selectedAnio}`,
      `Informe_Matriz_Brechas_${chatStore.selectedAnio}.pdf`
    );
  } catch (err) {
    alert(`Error exportando Informe PDF: ${err.message}`);
  } finally {
    exportandoDoc.value = false;
  }
}

async function exportarRegistroFormPdf(formId) {
  try {
    await api.descargarArchivoAutenticado(
      `/exportar/formulario/${encodeURIComponent(formId)}`,
      `Registro_Evaluacion_${formId}.pdf`
    );
  } catch (err) {
    alert(`Error exportando registro: ${err.message}`);
  }
}

async function verResultadosNominales(formId) {
  loadingResultadosId.value = formId;
  try {
    resultadosDetalle.value = await api.getResultadosFormulario(formId);
  } catch (err) {
    alert(err.message);
  } finally {
    loadingResultadosId.value = null;
  }
}

async function generarRefuerzoPorFallos(formId, targetUserId) {
  generandoNivelacionUser.value = targetUserId;
  try {
    const res = await api.generarNivelacionPorFallos(formId, targetUserId);
    alert(
      `Evaluación de refuerzo creada (${res.form_id}) cubriendo: ${(res.controles_reforzados || []).join(', ')}.\n` +
      `Correo enviado: ${res.correo_enviado ? 'Sí' : 'Registrado'}.`
    );
    await chatStore.loadEvaluacionesYCalendario();
  } catch (err) {
    alert(`Error generando refuerzo: ${err.message}`);
  } finally {
    generandoNivelacionUser.value = null;
  }
}

function extraerTokenUrl(urlStr) {
  if (!urlStr) return '';
  const parts = String(urlStr).split('token=');
  return parts.length > 1 ? parts[1] : '';
}

async function descargarIcs(eventoId) {
  try {
    await api.descargarArchivoAutenticado(
      `/eventos/calendario/${encodeURIComponent(eventoId)}/ics`,
      `Evento_${eventoId}.ics`
    );
  } catch (err) {
    alert(err.message);
  }
}

async function marcarMiAsistencia(eventoId) {
  try {
    await api.confirmarAsistenciaEvento(eventoId, 'asistio');
    await chatStore.loadEvaluacionesYCalendario();
  } catch (err) {
    alert(err.message);
  }
}

async function simularEventoG8() {
  simulandoEvento.value = true;
  try {
    const res = await api.enviarEventoPIMS(simPayload.value);
    simResponse.value = res;
    await chatStore.loadIntegracionData();
  } catch (err) {
    alert(`Error simulando evento: ${err.message}`);
  } finally {
    simulandoEvento.value = false;
  }
}

async function despacharCampanaUI(campanaId) {
  try {
    await api.despacharCampana(campanaId);
    await chatStore.loadIntegracionData();
  } catch (err) {
    alert(`Error despachando campaña: ${err.message}`);
  }
}
</script>
