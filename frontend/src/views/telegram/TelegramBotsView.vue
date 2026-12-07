<script setup>
import { onMounted, ref } from 'vue'
import {
  configureTelegramBot,
  deleteTelegramBot,
  deleteTelegramWebhook,
  listTelegramBots,
  registerTelegramWebhook,
  verifyTelegramBot,
} from '@/services/telegram'

const bots = ref([])
const name = ref('')
const token = ref('')
const error = ref('')
const busyId = ref('')

async function load() {
  bots.value = await listTelegramBots()
}

async function addBot() {
  error.value = ''
  try {
    await configureTelegramBot({ name: name.value, token: token.value })
    name.value = ''
    token.value = ''
    await load()
  } catch (requestError) {
    error.value = requestError?.response?.data?.detail || 'Unable to configure bot'
  }
}

async function runAction(action, botId) {
  busyId.value = botId
  error.value = ''
  try {
    await action(botId)
    await load()
  } catch (requestError) {
    error.value = requestError?.response?.data?.detail || 'Telegram action failed'
  } finally {
    busyId.value = ''
  }
}

async function removeBot(bot) {
  if (window.confirm(`Remove bot "${bot.name}"?`)) {
    await runAction(deleteTelegramBot, bot.id)
  }
}

onMounted(load)
</script>

<template>
  <section>
    <h1>
      Telegram Bots
    </h1>
    <form
      class="form"
      @submit.prevent="addBot"
    >
      <label>
        Bot name
        <input
          v-model="name"
          required
          minlength="2"
        >
      </label>
      <label>
        Bot token
        <input
          v-model="token"
          type="password"
          required
          minlength="20"
        >
      </label>
      <button type="submit">
        Add bot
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
        v-for="bot in bots"
        :key="bot.id"
      >
        <h2>{{ bot.name }}</h2>
        <p>@{{ bot.bot_username || 'not verified' }}</p>
        <p>Status: {{ bot.connection_status }}</p>
        <div class="actions">
          <button
            :disabled="busyId === bot.id"
            @click="runAction(verifyTelegramBot, bot.id)"
          >
            Verify
          </button>
          <button
            :disabled="busyId === bot.id"
            @click="runAction(registerTelegramWebhook, bot.id)"
          >
            Register webhook
          </button>
          <button
            :disabled="busyId === bot.id"
            @click="runAction(deleteTelegramWebhook, bot.id)"
          >
            Remove webhook
          </button>
          <button
            class="danger"
            :disabled="busyId === bot.id"
            @click="removeBot(bot)"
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
  flex: 1 1 200px;
}

.form .add-btn {
  height: 38px;
  padding: 0 18px;
  white-space: nowrap;
  flex: 0 0 auto;
  align-self: flex-end;
}

.form .add-btn:disabled {
  opacity: 0.65;
  cursor: not-allowed;
}
</style>