<script setup>
import { onMounted, ref } from 'vue'
import { api, getErrorMessage } from '@/services/api'

const statistics = ref(null)
const loading = ref(true)
const error = ref('')

onMounted(async () => {
  try {
    const { data } = await api.get('/dashboard/statistics')
    statistics.value = data
  } catch (requestError) {
    error.value = getErrorMessage(requestError)
  } finally {
    loading.value = false
  }
})
</script>

<template>
  <main class="shell">
    <section class="card">
      <p class="eyebrow">
        Publishing overview
      </p>
      <h1>Dashboard</h1>
      <p v-if="loading">
        Loading dashboard...
      </p>
      <p
        v-else-if="error"
        class="error"
      >
        {{ error }}
      </p>
      <div
        v-else
        class="stats"
      >
        <article
          v-for="(value, name) in statistics"
          :key="name"
        >
          <span>{{ name.replaceAll('_', ' ') }}</span>
          <strong>{{ value }}</strong>
        </article>
      </div>
    </section>
  </main>
</template>

<style scoped>
.shell {
  min-height: 100vh;
  display: grid;
  place-items: center;
  padding: 24px;
}

.card {
  width: min(680px, 100%);
  padding: 32px;
  border: 1px solid #334155;
  border-radius: 16px;
  background: #111827;
  box-shadow: 0 20px 60px rgb(0 0 0 / 30%);
}

.eyebrow {
  color: #60a5fa;
  text-transform: uppercase;
  letter-spacing: .14em;
  font-size: 12px;
}

h1 {
  margin-top: 8px;
  font-size: clamp(24px, 5vw, 40px);
}

.stats {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(150px, 1fr));
  gap: 10px;
}

.stats article {
  display: grid;
  gap: 8px;
  padding: 14px 16px;
  background: #1f2937;
  border-radius: 10px;
  text-transform: capitalize;
}

.stats strong {
  font-size: 24px;
}

.ok {
  color: #4ade80;
}

.error {
  color: #f87171;
}
</style>
