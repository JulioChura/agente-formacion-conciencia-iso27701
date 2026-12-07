import { defineStore } from 'pinia';
import { api } from '../api';
import { session } from '../session';

export const useAuthStore = defineStore('auth', {
  state: () => ({
    token: session.getToken() || null,
    user: JSON.parse(session.getUserRaw() || 'null')
  }),
  getters: {
    isAuthenticated: (state) => !!state.token,
    isAdmin: (state) => state.user?.rol === 'admin',
    isJefe: (state) => state.user?.rol === 'jefe'
  },
  actions: {
    async login(email, password) {
      const data = await api.login(email, password);
      this.token = data.access_token;
      this.user = data.user;
      session.set(data.access_token, data.user);
      return data;
    },
    async checkAuth() {
      if (!this.token) return false;
      try {
        const user = await api.getMe();
        this.user = user;
        session.setUser(user);
        return true;
      } catch (err) {
        this.logout();
        return false;
      }
    },
    logout() {
      this.token = null;
      this.user = null;
      session.clear();
    }
  }
});
