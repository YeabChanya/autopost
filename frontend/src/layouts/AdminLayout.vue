<script setup>
import { RouterLink, RouterView, useRouter } from 'vue-router'
import { useAuthStore } from '@/stores/auth'

const authStore = useAuthStore()
const router = useRouter()

async function logout() {
  await authStore.logout()
  await router.replace('/login')
}
</script>

<template>
  <div class="admin-shell">
    <aside>
      <strong class="brand">Autopost</strong>
      <nav>
        <RouterLink to="/">
          Dashboard
        </RouterLink>
        <RouterLink to="/users">
          Users
        </RouterLink>
        <RouterLink to="/telegram">
          Telegram Overview
        </RouterLink>
        <RouterLink to="/telegram/bots">
          Telegram Bots
        </RouterLink>
        <RouterLink to="/telegram/sources">
          Telegram Sources
        </RouterLink>
        <RouterLink to="/telegram/messages">
          Collected Messages
        </RouterLink>
        <RouterLink to="/social-accounts">
          Social Accounts
        </RouterLink>
        <RouterLink to="/automation">
          Automation Rules
        </RouterLink>
        <RouterLink to="/publishing">
          Publishing History
        </RouterLink>
      </nav>
    </aside>
    <section class="content">
      <header>
        <span>{{ authStore.user?.email }}</span>
        <button
          type="button"
          @click="logout"
        >
          Log out
        </button>
      </header>
      <main>
        <RouterView />
      </main>
    </section>
  </div>
</template>

<style scoped>
.admin-shell {
  min-height: 100vh;
  display: grid;
  grid-template-columns: 220px 1fr;
}

aside {
  background: #111827;
  border-right: 1px solid #334155;
  padding: 24px;
  display: flex;
  flex-direction: column;
  gap: 32px;
}

.brand {
  color: #60a5fa;
}

nav {
  display: grid;
  gap: 8px;
}

nav a {
  color: #cbd5e1;
  text-decoration: none;
  padding: 10px 12px;
  border-radius: 8px;
}

nav a.router-link-active {
  background: #1e3a8a;
  color: white;
}

.content {
  min-width: 0;
}

header {
  height: 64px;
  border-bottom: 1px solid #334155;
  display: flex;
  align-items: center;
  justify-content: flex-end;
  gap: 16px;
  padding: 0 24px;
}

header button {
  border: 1px solid #475569;
  background: transparent;
  color: #cbd5e1;
  border-radius: 8px;
  padding: 8px 12px;
}

main {
  padding: 24px;
}

@media (max-width:760px) {
  .admin-shell {
    grid-template-columns: 1fr;
  }

  aside {
    display: none;
  }
}
</style>
