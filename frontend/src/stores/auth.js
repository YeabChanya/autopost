import { defineStore } from "pinia";
import {
  getMe,
  login as loginRequest,
  logout as logoutRequest,
} from "@/services/auth";

export const useAuthStore = defineStore("auth", {
  state: () => ({
    user: null,
    accessToken: localStorage.getItem("autopost_access_token") || "",
    loading: false,
  }),
  getters: {
    isAuthenticated: (state) => Boolean(state.accessToken && state.user),
  },
  actions: {
    async login(email, password) {
      this.loading = true;
      try {
        const result = await loginRequest(email, password);
        this.storeSession(result);
        return result;
      } finally {
        this.loading = false;
      }
    },
    async restoreSession() {
      if (!this.accessToken) return false;
      try {
        this.user = await getMe();
        return true;
      } catch {
        this.clearSession();
        return false;
      }
    },
    storeSession(result) {
      this.accessToken = result.access_token;
      this.user = result.user;
      localStorage.setItem("autopost_access_token", result.access_token);
    },
    async logout() {
      if (this.accessToken) {
        try {
          await logoutRequest();
        } catch {
          // Local logout is still safe if the refresh-session request fails.
        }
      }
      this.clearSession();
    },
    clearSession() {
      this.user = null;
      this.accessToken = "";
      localStorage.removeItem("autopost_access_token");
    },
  },
});
