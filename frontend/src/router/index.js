import { createRouter, createWebHistory } from 'vue-router';
import LoginView from '../views/LoginView.vue';
import ChatView from '../views/ChatView.vue';
import EvaluacionView from '../views/EvaluacionView.vue';
import { session } from '../session';

const routes = [
  {
    path: '/login',
    name: 'login',
    component: LoginView
  },
  {
    path: '/chat',
    name: 'chat',
    component: ChatView,
    meta: { requiresAuth: true }
  },
  {
    path: '/evaluacion/:formId',
    name: 'evaluacion',
    component: EvaluacionView
  },
  {
    path: '/:pathMatch(.*)*',
    redirect: '/chat'
  }
];

const router = createRouter({
  history: createWebHistory(import.meta.env.BASE_URL),
  routes
});

router.beforeEach((to, from, next) => {
  const token = session.getToken();
  if (to.name === 'evaluacion' && (to.query.token || token)) {
    next();
  } else if (to.meta.requiresAuth && !token) {
    next('/login');
  } else if (to.path === '/login' && token) {
    next('/chat');
  } else {
    next();
  }
});

export default router;
