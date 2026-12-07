<script setup>
import { onMounted, ref } from 'vue'
import { getTelegramOverview } from '@/services/telegram'

const overview = ref({})
const loading = ref(true)
const error = ref('')

onMounted(async () => {
  try {
    overview.value = await getTelegramOverview()
  } catch (requestError) {
    error.value = requestError?.response?.data?.detail || 'Unable to load Telegram overview'
  } finally {
    loading.value = false
  }
})
</script>

<template>
  <section>
    <h1>
      Telegram Overview
    </h1>
    <p v-if="loading">
      Loading...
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
        v-for="(value, name) in overview"
        :key="name"
      >
        <span>{{ name.replaceAll('_', ' ') }}</span>
        <strong>{{ value }}</strong>
      </article>
    </div>
  </section>
</template>

<style scoped>
.stats {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(160px, 1fr));
  gap: 12px;
}

.stats article {
  display: grid;
  gap: 8px;
  padding: 18px;
  background: #111827;
  border: 1px solid #334155;
  border-radius: 12px;
  text-transform: capitalize;
}

.stats strong {
  font-size: 28px;
}

.error {
  color: #f87171;
}
</style>
