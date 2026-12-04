<template>
  <aside class="sidebar">
    <div class="sidebar-header">
      <div class="brand">
        <span class="brand-mark" aria-hidden="true"></span>
        <span class="brand-name">PIMS UNSA</span>
      </div>
      <span class="brand-tag">Agente #8</span>
      <button class="btn-new-chat" type="button" @click="handleNewChat">
        Nueva conversación
      </button>
    </div>

    <nav class="sidebar-nav" aria-label="Secciones del agente">
      <div class="nav-label">Espacios</div>
      <button
        class="side-nav-item"
        :class="{ on: chatStore.activeTab === 'chat' }"
        type="button"
        @click="chatStore.setActiveTab('chat')"
      >
        Copiloto
      </button>
      <button
        class="side-nav-item"
        :class="{ on: chatStore.activeTab === 'brechas' }"
        type="button"
        @click="chatStore.setActiveTab('brechas')"
      >
        Matriz de brechas
      </button>
      <button
        class="side-nav-item"
        :class="{ on: chatStore.activeTab === 'heatmap' }"
        type="button"
        @click="chatStore.setActiveTab('heatmap')"
      >
        Mapa de calor
      </button>
      <button
        class="side-nav-item"
        :class="{ on: chatStore.activeTab === 'radar' }"
        type="button"
        @click="chatStore.setActiveTab('radar')"
      >
        Radar de cobertura
      </button>
      <button
        class="side-nav-item"
        :class="{ on: chatStore.activeTab === 'evaluaciones' }"
        type="button"
        @click="chatStore.setActiveTab('evaluaciones')"
      >
        Evaluaciones y calendario
      </button>
      <button
        class="side-nav-item"
        :class="{ on: chatStore.activeTab === 'integracion' }"
        type="button"
        @click="chatStore.setActiveTab('integracion')"
      >
        Integración PIMS (JSON)
      </button>
    </nav>

    <div class="sidebar-conversations">
      <div class="conversations-title">Historial</div>
      <button
        v-for="conv in chatStore.conversaciones"
        :key="conv.id"
        class="conversation-item"
        :class="{ active: conv.id === chatStore.currentConversacionId }"
        type="button"
        @click="chatStore.selectConversacion(conv.id)"
      >
        <span class="conv-title">{{ conv.titulo || 'Consulta de privacidad' }}</span>
        <span class="conv-date">{{ formatDate(conv.updated_at) }}</span>
      </button>
    </div>

    <div class="sidebar-footer">
      <div class="user-info">
        <span class="user-name">{{ authStore.user?.nombre || 'Usuario' }}</span>
        <span class="user-role-badge">{{ authStore.user?.rol || 'docente' }}</span>
      </div>
      <button class="btn-logout" type="button" title="Cerrar sesión" @click="handleLogout">
        Salir
      </button>
    </div>
  </aside>
</template>

<script setup>
import { useAuthStore } from '../stores/auth';
import { useChatStore } from '../stores/chat';
import { useRouter } from 'vue-router';

const authStore = useAuthStore();
const chatStore = useChatStore();
const router = useRouter();

function handleNewChat() {
  chatStore.createNewConversacion();
}

function handleLogout() {
  authStore.logout();
  router.push('/login');
}

function formatDate(dateStr) {
  if (!dateStr) return '';
  const d = new Date(dateStr);
  return d.toLocaleDateString('es-PE', { day: '2-digit', month: 'short', hour: '2-digit', minute: '2-digit' });
}
</script>
