<template>
  <div class="eval-page">
    <div class="eval-container">
      <div class="eval-top-accent"></div>

      <header class="eval-header">
        <div>
          <span class="eval-badge">PIMS UNSA · ISO/IEC 27701:2025 (A.3.17 / Cláusula 7.2)</span>
          <h1>{{ formulario?.titulo || 'Evaluación de Toma de Conciencia en Privacidad' }}</h1>
          <p class="eval-desc">{{ formulario?.descripcion }}</p>
        </div>
        <button class="eval-btn-secondary" @click="volverAlPortal">
          Volver al portal PIMS
        </button>
      </header>

      <div v-if="cargando" class="eval-card">
        Cargando evaluación nominal...
      </div>

      <div v-else-if="errorMsg" class="eval-card eval-error">
        <strong>No se pudo abrir la evaluación:</strong> {{ errorMsg }}
      </div>

      <template v-else>
        <!-- Identidad verificada de la persona -->
        <div class="eval-card eval-user-banner" v-if="evaluado">
          <div>
            <strong>Evaluado identificado:</strong> {{ evaluado.nombre }}
            <span class="eval-meta">({{ evaluado.email }} · {{ evaluado.rol }} · {{ evaluado.facultad || 'UNSA' }})</span>
          </div>
          <span class="eval-meta">Curso: <code>{{ formulario?.curso_id || 'N/A' }}</code> | Nota mínima: {{ formulario?.puntaje_minimo || 70 }}%</span>
        </div>

        <!-- Resultado ya enviado (nuevo o previo) -->
        <div v-if="resultadoFinal" class="eval-card eval-result-card">
          <div class="eval-result-header">
            <span :class="resultadoFinal.aprobado ? 'eval-pill-ok' : 'eval-pill-bad'">
              {{ resultadoFinal.aprobado ? 'APROBADO' : 'REQUIERE REFUERZO' }}
            </span>
            <h2>Calificación obtenida: {{ resultadoFinal.puntaje_obtenido }} / 100</h2>
          </div>

          <p class="eval-meta" style="margin-top: 8px;">
            Registrado el {{ resultadoFinal.submitted_at }} · Integridad SHA-256:
            <code>{{ resultadoFinal.hash_sha256 }}</code>
          </p>

          <div v-if="resultadoFinal.curso_completado" class="eval-success-box">
            Curso completado automáticamente en el PIMS y LMS: <strong>{{ resultadoFinal.curso_completado }}</strong>
          </div>

          <div
            v-else-if="!resultadoFinal.aprobado && (resultadoFinal.temas_fallados || []).length"
            class="eval-error"
            style="margin-top: 12px; padding: 12px; border-radius: 8px;"
          >
            <strong>Temas y controles que requieren refuerzo (fallos detectados):</strong>
            <ul style="margin: 6px 0 0 18px;">
              <li v-for="(tf, idx) in resultadoFinal.temas_fallados" :key="idx">
                <strong>{{ tf.control_iso || 'A.3.17' }}:</strong> {{ tf.pregunta }}
              </li>
            </ul>
            <p class="eval-meta" style="margin-top: 8px;">
              El DPO o tu Jefatura pueden generarte desde <em>Evaluaciones → Resultados → Generar Refuerzo</em> una nueva evaluación adaptativa enfocada en estos temas.
            </p>
          </div>

          <div v-if="resultadoFinal.certificado_download_url" style="margin-top: 14px;">
            <button class="eval-btn-primary" @click="descargarCertificado">
              Descargar Certificado PDF Oficial (SHA-256)
            </button>
          </div>

          <div class="eval-detalle-list" v-if="resultadoFinal.detalle?.length">
            <h4>Detalle de respuestas registradas</h4>
            <div v-for="(d, idx) in resultadoFinal.detalle" :key="idx" class="eval-detalle-item">
              <div><strong>{{ idx + 1 }}. {{ d.pregunta }}</strong></div>
              <div class="eval-meta">
                Tu respuesta: <strong>{{ d.respuesta_usuario ?? 'Sin respuesta' }}</strong>
                <template v-if="d.es_correcta === true"> · Correcta</template>
                <template v-else-if="d.es_correcta === false">
                  · Incorrecta (Correcta: {{ d.respuesta_correcta }})
                </template>
              </div>
            </div>
          </div>
        </div>

        <!-- Preguntas activas por responder -->
        <form v-else @submit.prevent="enviarRespuestas">
          <div
            v-for="(preg, pIdx) in (formulario?.preguntas || [])"
            :key="preg.id || pIdx"
            class="eval-card"
          >
            <div class="eval-q-title">
              <span class="eval-q-num">{{ pIdx + 1 }}.</span>
              <span>{{ preg.pregunta }}</span>
              <span class="eval-q-iso" v-if="preg.control_iso">{{ preg.control_iso }}</span>
            </div>

            <div v-if="preg.tipo === 'opcion_multiple' || preg.opciones" class="eval-options">
              <label v-for="(opc, oIdx) in (preg.opciones || [])" :key="oIdx" class="eval-option-row">
                <input
                  type="radio"
                  :name="'q_' + (preg.id || pIdx)"
                  :value="opc"
                  v-model="respuestas[preg.id || ('p' + (pIdx + 1))]"
                  required
                />
                <span>{{ opc }}</span>
              </label>
            </div>

            <div v-else-if="preg.tipo === 'escala'" class="eval-scale">
              <span class="eval-meta">{{ preg.etiqueta_min || '1' }}</span>
              <label v-for="num in [1, 2, 3, 4, 5]" :key="num" class="eval-scale-item">
                <input
                  type="radio"
                  :name="'q_' + (preg.id || pIdx)"
                  :value="num"
                  v-model="respuestas[preg.id || ('p' + (pIdx + 1))]"
                  required
                />
                <span>{{ num }}</span>
              </label>
              <span class="eval-meta">{{ preg.etiqueta_max || '5' }}</span>
            </div>

            <div v-else>
              <input
                type="text"
                class="eval-text-input"
                placeholder="Escribe tu respuesta..."
                v-model="respuestas[preg.id || ('p' + (pIdx + 1))]"
                required
              />
            </div>
          </div>

          <div class="eval-actions">
            <button type="submit" class="eval-btn-primary" :disabled="enviando">
              {{ enviando ? 'Calificando y registrando evidencia...' : 'Enviar evaluación nominal' }}
            </button>
          </div>
        </form>
      </template>
    </div>
  </div>
</template>

<script setup>
import { ref, onMounted } from 'vue';
import { useRoute, useRouter } from 'vue-router';
import { api } from '../api';
import { session } from '../session';

const route = useRoute();
const router = useRouter();

const cargando = ref(true);
const enviando = ref(false);
const errorMsg = ref('');
const formulario = ref(null);
const evaluado = ref(null);
const tokenAcceso = ref(null);
const respuestas = ref({});
const resultadoFinal = ref(null);

onMounted(async () => {
  const formId = route.params.formId;
  const token = route.query.token ? String(route.query.token) : null;
  try {
    const data = await api.getFormularioParaResponder(formId, token);
    formulario.value = data.formulario;
    evaluado.value = data.evaluado;
    tokenAcceso.value = data.token_acceso || token;
    if (data.ya_respondido && data.resultado_previo) {
      resultadoFinal.value = data.resultado_previo;
    }
  } catch (err) {
    errorMsg.value = err.message;
  } finally {
    cargando.value = false;
  }
});

async function enviarRespuestas() {
  enviando.value = true;
  errorMsg.value = '';
  try {
    const formId = route.params.formId;
    const token = route.query.token ? String(route.query.token) : tokenAcceso.value;
    const data = await api.responderFormulario(formId, respuestas.value, route.query.token ? token : null);
    resultadoFinal.value = data.resultado;
    localStorage.setItem('pims_last_eval_update', String(Date.now()));
  } catch (err) {
    errorMsg.value = err.message;
  } finally {
    enviando.value = false;
  }
}

async function descargarCertificado() {
  if (!resultadoFinal.value?.certificado_download_url) return;
  try {
    await api.descargarArchivoAutenticado(
      resultadoFinal.value.certificado_download_url,
      `Certificado_${formulario.value?.curso_id || 'PIMS'}.pdf`
    );
  } catch (err) {
    alert(err.message);
  }
}

function volverAlPortal() {
  const hasToken = session.getToken();
  router.push(hasToken ? '/chat' : '/login');
}
</script>

<style scoped>
.eval-page {
  min-height: 100vh;
  overflow-y: auto;
  background: var(--bg);
  color: var(--ink);
  padding: 28px 16px 48px;
}
.eval-container {
  max-width: 780px;
  margin: 0 auto;
}
.eval-top-accent {
  height: 6px;
  background: #8b1524;
  border-radius: 6px 6px 0 0;
}
.eval-header {
  background: var(--panel);
  border: 1px solid var(--line);
  border-top: none;
  border-radius: 0 0 10px 10px;
  padding: 20px 24px;
  display: flex;
  justify-content: space-between;
  align-items: flex-start;
  gap: 16px;
  margin-bottom: 16px;
}
.eval-badge {
  display: inline-block;
  font-size: 12px;
  font-weight: 600;
  color: #8b1524;
  background: #fde8eb;
  padding: 3px 10px;
  border-radius: 99px;
  margin-bottom: 8px;
}
.eval-desc {
  color: var(--mute);
  margin-top: 6px;
}
.eval-card {
  background: var(--panel);
  border: 1px solid var(--line);
  border-radius: 10px;
  padding: 18px 22px;
  margin-bottom: 14px;
}
.eval-user-banner {
  display: flex;
  flex-wrap: wrap;
  justify-content: space-between;
  gap: 8px;
  border-left: 4px solid #8b1524;
}
.eval-meta {
  font-size: 13px;
  color: var(--mute);
}
.eval-q-title {
  display: flex;
  align-items: baseline;
  gap: 8px;
  font-weight: 600;
  margin-bottom: 12px;
}
.eval-q-num {
  color: #8b1524;
}
.eval-q-iso {
  margin-left: auto;
  font-size: 11px;
  padding: 2px 8px;
  border-radius: 6px;
  background: var(--brand-soft);
  color: var(--brand);
}
.eval-options {
  display: flex;
  flex-direction: column;
  gap: 8px;
}
.eval-option-row {
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 8px 10px;
  border: 1px solid var(--line);
  border-radius: 8px;
  cursor: pointer;
}
.eval-option-row input[type="radio"],
.eval-scale-item input[type="radio"] {
  width: auto;
  flex-shrink: 0;
  margin: 0;
  accent-color: #8b1524;
}
.eval-scale {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  padding: 8px 0;
}
.eval-scale-item {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 4px;
  cursor: pointer;
}
.eval-text-input {
  width: 100%;
  padding: 10px 12px;
  border: 1px solid var(--line);
  border-radius: 8px;
  background: var(--bg);
  color: var(--ink);
}
.eval-actions {
  display: flex;
  justify-content: flex-end;
  margin-top: 12px;
}
.eval-btn-primary {
  background: #8b1524;
  color: #fff;
  border: none;
  border-radius: 8px;
  padding: 10px 20px;
  font-weight: 600;
}
.eval-btn-secondary {
  background: transparent;
  color: var(--ink);
  border: 1px solid var(--line);
  border-radius: 8px;
  padding: 8px 14px;
  white-space: nowrap;
}
.eval-pill-ok {
  display: inline-block;
  padding: 4px 12px;
  border-radius: 99px;
  background: var(--ok-bg);
  color: var(--ok);
  font-weight: 700;
  font-size: 12px;
  margin-bottom: 6px;
}
.eval-pill-bad {
  display: inline-block;
  padding: 4px 12px;
  border-radius: 99px;
  background: var(--bad-bg);
  color: var(--bad);
  font-weight: 700;
  font-size: 12px;
  margin-bottom: 6px;
}
.eval-success-box {
  margin-top: 12px;
  padding: 10px 14px;
  border-radius: 8px;
  background: var(--ok-bg);
  color: var(--ok);
}
.eval-detalle-list {
  margin-top: 18px;
  border-top: 1px solid var(--line);
  padding-top: 14px;
}
.eval-detalle-item {
  padding: 8px 0;
  border-bottom: 1px solid var(--line);
}
.eval-error {
  border-left: 4px solid var(--bad);
  color: var(--bad);
}
</style>
