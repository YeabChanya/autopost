<script setup>
import { onMounted, ref } from 'vue'
import { listTelegramMessages, listTelegramSources } from '@/services/telegram'

const sources = ref([])
const messages = ref([])
const sourceId = ref('')
const messageType = ref('')
const search = ref('')
const error = ref('')

async function load() {
  error.value = ''
  try {
    messages.value = await listTelegramMessages({
      source_id: sourceId.value || undefined,
      message_type: messageType.value || undefined,
      search: search.value || undefined,
      limit: 100,
    })
  } catch (requestError) {
    error.value = requestError?.response?.data?.detail || 'Unable to load messages'
  }
}

onMounted(async () => {
  sources.value = await listTelegramSources()
  await load()
})
</script>

<template>
  <section>
    <h1>
      Collected Messages
    </h1>
    <div class="filters">
      <input
        v-model="search"
        placeholder="Search text"
        @input="load"
      >
      <select
        v-model="sourceId"
        @change="load"
      >
        <option value="">
          All sources
        </option>
        <option
          v-for="source in sources"
          :key="source.id"
          :value="source.id"
        >
          {{ source.title }}
        </option>
      </select>
      <select
        v-model="messageType"
        @change="load"
      >
        <option value="">
          All types
        </option>
        <option value="TEXT">
          Text
        </option>
        <option value="PHOTO">
          Photo
        </option>
        <option value="VIDEO">
          Video
        </option>
        <option value="DOCUMENT">
          Document
        </option>
        <option value="AUDIO">
          Audio
        </option>
        <option value="VOICE">
          Voice
        </option>
      </select>
    </div>
    <p
      v-if="error"
      class="error"
    >
      {{ error }}
    </p>
    <div class="cards">
      <RouterLink
        v-for="message in messages"
        :key="message.id"
        :to="{ name: 'telegram-message-detail', params: { id: message.id } }"
        class="message-card"
      >
        <span>{{ message.message_type }}</span>
        <p>{{ message.text || message.caption || '(no text)' }}</p>
        <small>{{ new Date(message.telegram_message_date).toLocaleString() }} · {{ message.processing_status }}</small>
      </RouterLink>
    </div>
  </section>
</template>
