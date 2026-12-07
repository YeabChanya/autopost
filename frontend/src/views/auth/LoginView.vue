<script setup>
import { ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { useAuthStore } from '@/stores/auth'
import { getErrorMessage } from '@/services/api'

const authStore = useAuthStore()
const router = useRouter()
const route = useRoute()
const email = ref('')
const password = ref('')
const error = ref('')

async function submit() {
  error.value = ''
  try {
    await authStore.login(email.value, password.value)
    await router.replace(route.query.redirect || '/')
  } catch (requestError) {
    error.value = getErrorMessage(requestError)
  }
}
</script>

<template>
  <main class="login-shell">
    <form
      class="login-card"
      @submit.prevent="submit"
    >
      <p class="eyebrow">
        Administration
      </p>
      <h1>Sign in</h1>
      <label>Email<input
        v-model="email"
        type="email"
        required
        autocomplete="email"
      ></label>
      <label>Password<input
        v-model="password"
        type="password"
        required
        minlength="8"
        autocomplete="current-password"
      ></label>
      <p
        v-if="error"
        class="error"
      >
        {{ error }}
      </p>
      <button
        type="submit"
        :disabled="authStore.loading"
      >
        {{ authStore.loading ? 'Signing in...' : 'Sign in' }}
      </button>
    </form>
  </main>
</template>

<style scoped>
.login-shell {
  min-height: 100vh;
  display: grid;
  place-items: center;
  padding: 24px;
}

.login-card {
  width: min(420px, 100%);
  display: grid;
  gap: 18px;
  padding: 32px;
  border: 1px solid #334155;
  border-radius: 16px;
  background: #111827;
}

.eyebrow {
  color: #60a5fa;
  text-transform: uppercase;
  letter-spacing: .14em;
  font-size: 12px;
}

h1 {
  margin: 0;
}

label {
  display: grid;
  gap: 8px;
  color: #cbd5e1;
}

input {
  width: 100%;
  border: 1px solid #475569;
  border-radius: 8px;
  background: #0f172a;
  color: white;
  padding: 12px;
}

button {
  border: 0;
  border-radius: 8px;
  background: #2563eb;
  color: white;
  padding: 12px;
  cursor: pointer;
}

button:disabled {
  opacity: .6;
}

.error {
  color: #f87171;
}
</style>
