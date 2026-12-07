import { createRouter, createWebHistory } from "vue-router";
import { useAuthStore } from "@/stores/auth";
import AdminLayout from "@/layouts/AdminLayout.vue";
import LoginView from "@/views/auth/LoginView.vue";
import DashboardView from "@/views/dashboard/DashboardView.vue";
import UsersView from "@/views/users/UsersView.vue";
import TelegramOverviewView from "@/views/telegram/TelegramOverviewView.vue";
import TelegramBotsView from "@/views/telegram/TelegramBotsView.vue";
import TelegramSourcesView from "@/views/telegram/TelegramSourcesView.vue";
import CollectedMessagesView from "@/views/telegram/CollectedMessagesView.vue";
import MessageDetailView from "@/views/telegram/MessageDetailView.vue";
import SocialAccountsView from "@/views/social-accounts/SocialAccountsView.vue";
import AutomationView from "@/views/automation/AutomationView.vue";
import PublishingJobsView from "@/views/publishing/PublishingJobsView.vue";

const router = createRouter({
  history: createWebHistory(),
  routes: [
    {
      path: "/login",
      name: "login",
      component: LoginView,
      meta: { public: true },
    },
    {
      path: "/",
      component: AdminLayout,
      children: [
        { path: "", name: "dashboard", component: DashboardView },
        { path: "users", name: "users", component: UsersView },
        {
          path: "telegram",
          name: "telegram-overview",
          component: TelegramOverviewView,
        },
        {
          path: "telegram/bots",
          name: "telegram-bots",
          component: TelegramBotsView,
        },
        {
          path: "telegram/sources",
          name: "telegram-sources",
          component: TelegramSourcesView,
        },
        {
          path: "telegram/messages",
          name: "telegram-messages",
          component: CollectedMessagesView,
        },
        {
          path: "telegram/messages/:id",
          name: "telegram-message-detail",
          component: MessageDetailView,
        },
        {
          path: "social-accounts",
          name: "social-accounts",
          component: SocialAccountsView,
        },
        {
          path: "automation",
          name: "automation",
          component: AutomationView,
        },
        {
          path: "publishing",
          name: "publishing",
          component: PublishingJobsView,
        },
      ],
    },
  ],
});

router.beforeEach(async (to) => {
  const authStore = useAuthStore();
  if (to.meta.public) {
    if (to.name === "login" && authStore.accessToken) {
      const restored = await authStore.restoreSession();
      if (restored) return "/";
    }
    return true;
  }
  if (!authStore.accessToken)
    return { name: "login", query: { redirect: to.fullPath } };
  if (!authStore.user) {
    const restored = await authStore.restoreSession();
    if (!restored) return { name: "login", query: { redirect: to.fullPath } };
  }
  return true;
});

export default router;
