<script setup>
import { onMounted, ref } from 'vue'
import {
  deleteTelegramSource,
  listTelegramBots,
  listTelegramSources,
  registerTelegramSource,
  updateTelegramSourceStatus,
} from '@/services/telegram'

const bots = ref([])
const sources = ref([])
const botId = ref('')
const chatId = ref('')
const title = ref('')
const username = ref('')
const sourceType = ref('CHANNEL')
const error = ref('')

async function load() {
  bots.value = await listTelegramBots()
  sources.value = await listTelegramSources()
  if (!botId.value && bots.value.length) botId.value = bots.value[0].id
}

async function addSource() {
  error.value = ''
  try {
    await registerTelegramSource({
      bot_id: botId.value,
      telegram_chat_id: Number(chatId.value),
      title: title.value || null,
      username: username.value || null,
      source_type: sourceType.value,
    })
    chatId.value = ''
    title.value = ''
    username.value = ''
    await load()
  } catch (requestError) {
    error.value = requestError?.response?.data?.detail || 'Unable to register source'
  }
}

async function toggle(source) {
  await updateTelegramSourceStatus(source.id, !source.is_active)
  await load()
}

async function removeSource(source) {
  if (window.confirm(`Remove source "${source.title}"?`)) {
    await deleteTelegramSource(source.id)
    await load()
  }
}

onMounted(load)
</script>

<template>
  <section>
    <h1>
      Telegram Sources
    </h1>
    <p class="hint">
      Add the selected bot to the channel or group first and grant it permission to receive channel posts or group
      messages.
    </p>
    <form
      class="form"
      @submit.prevent="addSource"
    >
      <label>
        Bot
        <select
          v-model="botId"
          required
        >
          <option
            v-for="bot in bots"
            :key="bot.id"
            :value="bot.id"
          >
            {{ bot.name }}
          </option>
        </select>
      </label>
      <label>
        Chat ID
        <input v-model="chatId">
      </label>
      <label>
        Title (optional)
        <input v-model="title">
      </label>
      <label>
        Username (optional)
        <input v-model="username">
      </label>
      <label>
        Source type
        <select v-model="sourceType">
          <option value="CHANNEL">
            Channel
          </option>
          <option value="GROUP">
            Group
          </option>
        </select>
      </label>
      <button type="submit">
        Register source
      </button>
    </form>
    <p
      v-if="error"
      class="error"
    >
      {{ error }}
    </p>
    <div class="cards">
      <article
        v-for="source in sources"
        :key="source.id"
      >
        <h2>{{ source.title }}</h2>
        <p>{{ source.source_type }} : {{ source.telegram_chat_id }}</p>
        <p>Status: {{ source.connection_status }}</p>
        <div class="actions">
          <button @click="toggle(source)">
            {{ source.is_active ? 'Deactivate' : 'Activate' }}
          </button>
          <button
            class="danger"
            @click="removeSource(source)"
          >
            Remove
          </button>
        </div>
      </article>
    </div>
  </section>
</template>

<style scoped>
.form {
  display: flex;
  flex-wrap: wrap;
  align-items: flex-end;
  gap: 12px;
}

.form label {
  display: flex;
  flex-direction: column;
  gap: 6px;
  flex: 1 1 160px;
}

.form .submit-btn {
  height: 38px;
  padding: 0 18px;
  white-space: nowrap;
  flex: 0 0 auto;
  align-self: flex-end;
}

.form .submit-btn:disabled {
  opacity: 0.65;
  cursor: not-allowed;
}
</style>
