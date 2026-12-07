<script setup>
import { onMounted, ref } from 'vue'
import { useRoute } from 'vue-router'
import { getTelegramMessage, getTelegramMessageMedia } from '@/services/telegram'

const route = useRoute()
const message = ref(null)
const error = ref('')
const media = ref([])

onMounted(async () => {
  try {
    message.value = await getTelegramMessage(route.params.id)
    const mediaResult = await getTelegramMessageMedia(route.params.id)
    media.value = mediaResult.media
  } catch (requestError) {
    error.value = requestError?.response?.data?.detail || 'Unable to load message'
  }
})
</script>

<template>
  <section v-if="message">
    <h1>
      Telegram Message {{ message.telegram_message_id }}
    </h1>
    <dl class="details">
      <dt>Type</dt>
      <dd>{{ message.message_type }}</dd>
      <dt>Status</dt>
      <dd>{{ message.processing_status }}</dd>
      <dt>Original date</dt>
      <dd>{{ new Date(message.telegram_message_date).toLocaleString() }}</dd>
      <dt>Collected</dt>
      <dd>{{ new Date(message.collected_at).toLocaleString() }}</dd>
      <dt>Text or caption</dt>
      <dd>{{ message.text || message.caption || '(none)' }}</dd>
    </dl>
    <div
      v-if="media.length"
      class="media-grid"
    >
      <a
        v-for="item in media"
        :key="item.media_id"
        :href="item.url"
        target="_blank"
        rel="noopener noreferrer"
      >
        Open {{ item.media_type.toLowerCase() }} (expires in {{ item.expires_seconds }} seconds)
      </a>
    </div>
  </section>
  <p
    v-else-if="error"
    class="error"
  >
    {{ error }}
  </p>
</template>
