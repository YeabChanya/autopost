<script setup>
import { computed, onMounted, ref } from 'vue'
import { useRoute } from 'vue-router'
import {
  connectSocialAccount,
  disconnectSocialAccount,
  listSocialAccountCandidates,
  listSocialAccounts,
  reauthorizeSocialAccount,
  selectSocialAccountCandidate,
  validateSocialAccount,
} from '@/services/socialAccounts'
import { getErrorMessage } from '@/services/api'

const route = useRoute()
const accounts = ref([])
const candidates = ref([])
const transactionId = ref('')
const loading = ref(false)
const busyAccountId = ref('')
const busyCandidateId = ref('')
const error = ref('')
const success = ref('')
const platforms = [
  { value: 'FACEBOOK', label: 'Facebook Pages' },
  { value: 'INSTAGRAM', label: 'Instagram Professional' },
  { value: 'TIKTOK', label: 'TikTok' },
  { value: 'YOUTUBE', label: 'YouTube Channels' },
]

const groupedAccounts = computed(() => platforms.map((platform) => ({
  ...platform,
  accounts: accounts.value.filter((account) => account.platform === platform.value),
})))

const oauthErrors = {
  authorization_denied: 'Authorization was cancelled or denied.',
  invalid_state: 'The authorization response could not be verified. Please try again.',
  invalid_or_expired_state: 'The authorization request expired. Please try again.',
  provider_not_configured: 'This provider is not configured by the administrator.',
  provider_unavailable: 'The provider could not be reached. Please try again later.',
  no_eligible_accounts: 'No eligible account was found for this provider.',
  unsupported_provider: 'The provider returned an unsupported authorization response.',
  oauth_transaction_expired: 'The account selection expired. Please reconnect.',
  reauthorize_identity_mismatch: 'The provider did not return the account being reauthorized.',
  insufficient_scopes: 'Required account permissions were not granted.',
}

async function loadAccounts() {
  accounts.value = await listSocialAccounts()
}

async function loadCandidates(id) {
  transactionId.value = id
  candidates.value = await listSocialAccountCandidates(id)
}

async function connect(platform) {
  loading.value = true
  error.value = ''
  try {
    const result = await connectSocialAccount(platform)
    window.location.assign(result.authorization_url)
  } catch (requestError) {
    error.value = getErrorMessage(requestError)
  } finally {
    loading.value = false
  }
}

async function selectCandidate(candidate) {
  busyCandidateId.value = candidate.id
  error.value = ''
  try {
    await selectSocialAccountCandidate(transactionId.value, candidate.id)
    candidates.value = candidates.value.filter((item) => item.id !== candidate.id)
    success.value = `${candidate.account_name} connected.`
    await loadAccounts()
  } catch (requestError) {
    error.value = getErrorMessage(requestError)
  } finally {
    busyCandidateId.value = ''
  }
}

async function validateAccount(account) {
  busyAccountId.value = account.id
  error.value = ''
  try {
    const result = await validateSocialAccount(account.id)
    accounts.value = accounts.value.map((item) => item.id === result.id ? result : item)
    success.value = result.connection_status === 'CONNECTED'
      ? 'Connection verified with the provider.'
      : `Connection requires attention: ${result.connection_status}.`
  } catch (requestError) {
    error.value = getErrorMessage(requestError)
  } finally {
    busyAccountId.value = ''
  }
}

async function reauthorize(account) {
  error.value = ''
  try {
    const result = await reauthorizeSocialAccount(account.id)
    window.location.assign(result.authorization_url)
  } catch (requestError) {
    error.value = getErrorMessage(requestError)
  }
}

async function disconnect(account) {
  if (!window.confirm(`Disconnect ${account.account_name}?`)) return
  busyAccountId.value = account.id
  error.value = ''
  try {
    const response = await disconnectSocialAccount(account.id)
    accounts.value = accounts.value.map((item) =>
      item.id === account.id ? response.data : item,
    )
    success.value = response.data.connection_error === 'REVOCATION_FAILED'
      ? 'Disconnected locally, but the provider could not confirm token revocation.'
      : 'Account disconnected.'
  } catch (requestError) {
    error.value = getErrorMessage(requestError)
  } finally {
    busyAccountId.value = ''
  }
}

onMounted(async () => {
  loading.value = true
  const oauthError = route.query.oauth_error
  error.value = oauthErrors[oauthError] || ''
  try {
    await loadAccounts()
    if (typeof route.query.transaction === 'string') {
      await loadCandidates(route.query.transaction)
    }
  } catch (requestError) {
    error.value = getErrorMessage(requestError)
  } finally {
    loading.value = false
  }
})
</script>

<template>
  <section class="social-accounts">
    <h1>Social Accounts</h1>
    <p class="intro">
      Connect and manage authorized social accounts. Tokens are never shown.
    </p>
    <p
      v-if="error"
      class="error"
      role="alert"
    >
      {{ error }}
    </p>
    <p
      v-if="success"
      class="success"
      role="status"
    >
      {{ success }}
    </p>
    <p
      v-if="loading"
      class="loading"
      aria-live="polite"
    >
      Loading social accounts...
    </p>

    <section
      v-if="candidates.length"
      class="selection-panel"
      aria-labelledby="selection-title"
    >
      <h2 id="selection-title">
        Choose accounts to connect
      </h2>
      <p>Only the accounts you select will be added to your workspace.</p>
      <ul class="candidate-list">
        <li
          v-for="candidate in candidates"
          :key="candidate.id"
        >
          <img
            v-if="candidate.profile_image_url"
            :src="candidate.profile_image_url"
            alt=""
            class="avatar"
          >
          <div class="candidate-info">
            <strong>{{ candidate.account_name }}</strong>
            <span>{{ candidate.platform }} · {{ candidate.account_type || 'Account' }}</span>
            <small v-if="candidate.username">{{ candidate.username }}</small>
          </div>
          <button
            type="button"
            :disabled="busyCandidateId === candidate.id"
            @click="selectCandidate(candidate)"
          >
            {{ busyCandidateId === candidate.id ? 'Connecting...' : 'Select' }}
          </button>
        </li>
      </ul>
    </section>

    <div class="platform-grid">
      <article
        v-for="platform in groupedAccounts"
        :key="platform.value"
        class="platform-card"
      >
        <h2>{{ platform.label }}</h2>
        <template v-if="platform.accounts.length">
          <div
            v-for="account in platform.accounts"
            :key="account.id"
            class="account-row"
          >
            <img
              v-if="account.profile_image_url"
              :src="account.profile_image_url"
              alt=""
              class="avatar"
            >
            <div class="account-info">
              <strong>{{ account.account_name }}</strong>
              <span :class="['status', account.connection_status.toLowerCase()]">
                {{ account.connection_status.replaceAll('_', ' ') }}
              </span>
              <small>Account ID: {{ account.external_account_id }}</small>
              <small v-if="account.username">{{ account.username }}</small>
              <small v-if="account.connected_at">
                Connected: {{ new Date(account.connected_at).toLocaleString() }}
              </small>
              <small v-if="account.token_expires_at">
                Token expiry: {{ new Date(account.token_expires_at).toLocaleString() }}
              </small>
              <small v-if="account.refresh_token_expires_at">
                Refresh token expiry: {{ new Date(account.refresh_token_expires_at).toLocaleString() }}
              </small>
              <small v-if="account.last_validated_at">
                Last checked: {{ new Date(account.last_validated_at).toLocaleString() }}
              </small>
              <small v-if="account.last_refreshed_at">
                Last refreshed: {{ new Date(account.last_refreshed_at).toLocaleString() }}
              </small>
              <small v-if="account.scopes.length">
                Permissions: {{ account.scopes.join(', ') }}
              </small>
              <small
                v-if="account.connection_error"
                class="warning"
              >
                {{ account.connection_error }}
              </small>
            </div>
            <div class="actions">
              <button
                type="button"
                :disabled="busyAccountId === account.id || !account.is_active"
                @click="validateAccount(account)"
              >
                {{ busyAccountId === account.id ? 'Checking...' : 'Validate' }}
              </button>
              <button
                v-if="account.connection_status !== 'CONNECTED'"
                type="button"
                @click="reauthorize(account)"
              >
                Reauthorize
              </button>
              <button
                type="button"
                :disabled="busyAccountId === account.id || !account.is_active"
                @click="disconnect(account)"
              >
                Disconnect
              </button>
            </div>
          </div>
        </template>
        <p
          v-else
          class="empty"
        >
          No connected accounts
        </p>
        <button
          type="button"
          :disabled="loading"
          @click="connect(platform.value)"
        >
          Connect
        </button>
      </article>
    </div>
  </section>
</template>

<style scoped>
.social-accounts { max-width: 1100px; }
.intro, .empty, .loading { color: #94a3b8; }
.platform-grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(260px, 1fr)); gap: 16px; }
.platform-card, .selection-panel { border: 1px solid #334155; border-radius: 12px; padding: 16px; background: #111827; }
.account-row, .candidate-list li { display: flex; align-items: center; gap: 12px; padding: 12px 0; border-top: 1px solid #334155; }
.account-info, .candidate-info { display: grid; gap: 4px; min-width: 0; }
.account-info { flex: 1; }
.account-info small, .candidate-info span, .candidate-info small { color: #94a3b8; overflow-wrap: anywhere; }
.candidate-list { list-style: none; padding: 0; }
.candidate-info { flex: 1; }
.avatar { width: 40px; height: 40px; border-radius: 50%; object-fit: cover; }
.status { color: #fbbf24; font-size: 12px; }
.status.connected { color: #86efac; }
.warning, .error { color: #fca5a5; }
.success { color: #86efac; }
.actions { display: flex; flex-wrap: wrap; gap: 6px; justify-content: flex-end; }
button { border: 1px solid #475569; border-radius: 8px; background: #1e293b; color: white; padding: 8px 12px; cursor: pointer; }
button:disabled { opacity: 0.6; cursor: wait; }
@media (max-width: 520px) { .account-row, .candidate-list li { align-items: flex-start; flex-wrap: wrap; } .actions { width: 100%; } }
</style>
