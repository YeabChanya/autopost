<script setup>
import { computed, onMounted, reactive, ref } from "vue";
import {
  createAutomationRule,
  deleteAutomationRule,
  dryRunAutomation,
  duplicateAutomationRule,
  getAutomationOptions,
  listAutomationExecutions,
  listAutomationRules,
  toggleAutomationRule,
  updateAutomationRule,
} from "@/services/automation";
import { listSocialAccounts } from "@/services/socialAccounts";
import { listTelegramMessages } from "@/services/telegram";

const loading = ref(false);
const saving = ref(false);
const actionError = ref("");
const pageError = ref("");
const rules = ref([]);
const totalRules = ref(0);
const accounts = ref([]);
const messages = ref([]);
const executions = ref([]);
const options = ref(null);
const totalExecutions = ref(0);
const activeTab = ref("rules");
const editorOpen = ref(false);
const editingRuleId = ref(null);
const selectedMessageId = ref("");
const dryRunResult = ref(null);
const dryRunLoading = ref(false);
const executionLoading = ref(false);
const ruleOffset = ref(0);
const executionOffset = ref(0);
const pageSize = 50;

const form = reactive({
  name: "",
  description: "",
  content_types: ["PHOTO", "ALBUM", "VIDEO"],
  source_ids: [],
  text_contains: "",
  priority: 0,
  publishing_delay_seconds: 0,
  automatic_publishing: true,
  is_active: true,
  destinations: [],
});

const allAccounts = computed(() => {
  const byId = new Map(accounts.value.map((account) => [account.id, account]));
  for (const rule of rules.value) {
    for (const destination of rule.destinations) {
      if (!byId.has(destination.social_account_id)) {
        byId.set(destination.social_account_id, {
          ...destination,
          id: destination.social_account_id,
          scopes: [],
        });
      }
    }
  }
  return [...byId.values()];
});

function errorText(error) {
  const detail = error?.response?.data?.detail;
  return typeof detail === "string"
    ? detail
    : "The request could not be completed. Please try again.";
}

async function loadExecutions() {
  executionLoading.value = true;
  try {
    const data = await listAutomationExecutions({
      limit: pageSize,
      offset: executionOffset.value,
    });
    executions.value = data.items;
    totalExecutions.value = data.total;
  } catch (error) {
    actionError.value = errorText(error);
  } finally {
    executionLoading.value = false;
  }
}

async function loadPage() {
  loading.value = true;
  pageError.value = "";
  try {
    const [rulePage, socialAccounts, telegramMessages, automationOptions] =
      await Promise.all([
        listAutomationRules({ limit: pageSize, offset: ruleOffset.value }),
        listSocialAccounts(),
        listTelegramMessages({ processing_status: "COMPLETED", limit: 100 }),
        getAutomationOptions(),
      ]);
    rules.value = rulePage.items;
    totalRules.value = rulePage.total;
    accounts.value = socialAccounts;
    messages.value = telegramMessages;
    options.value = automationOptions;
    if (!selectedMessageId.value && telegramMessages.length) {
      selectedMessageId.value = telegramMessages[0].id;
    }
    await loadExecutions();
  } catch (error) {
    pageError.value = errorText(error);
  } finally {
    loading.value = false;
  }
}

function resetForm() {
  Object.assign(form, {
    name: "",
    description: "",
    content_types: ["PHOTO", "ALBUM", "VIDEO"],
    source_ids: [],
    text_contains: "",
    priority: 0,
    publishing_delay_seconds: 0,
    automatic_publishing: true,
    is_active: true,
    destinations: [],
  });
}

function openEditor(rule = null) {
  actionError.value = "";
  dryRunResult.value = null;
  editingRuleId.value = rule?.id ?? null;
  resetForm();
  if (rule) {
    Object.assign(form, {
      name: rule.name,
      description: rule.description ?? "",
      content_types: [...(rule.conditions.content_types ?? [])],
      source_ids: [...(rule.conditions.source_ids ?? [])],
      text_contains: rule.conditions.text_contains ?? "",
      priority: rule.priority,
      publishing_delay_seconds: rule.publishing_delay_seconds,
      automatic_publishing: rule.automatic_publishing,
      is_active: rule.is_active,
      destinations: rule.destinations.map((destination) => ({
        social_account_id: destination.social_account_id,
        account_name: destination.account_name,
        platform: destination.platform,
        is_active: destination.is_active,
        connection_status: destination.connection_status,
        is_enabled: destination.is_enabled,
        caption_mode: destination.caption_mode,
        caption_template: destination.caption_template ?? "",
        caption_prefix: destination.caption_prefix ?? "",
        caption_suffix: destination.caption_suffix ?? "",
        hashtags: (destination.hashtags ?? []).join(" "),
        hashtag_mode: destination.hashtag_mode,
      })),
    });
  }
  editorOpen.value = true;
}

function isAccountSelectable(account) {
  return account.is_active && account.connection_status === "CONNECTED";
}

function selectedDestination(accountId) {
  return form.destinations.find(
    (destination) => destination.social_account_id === accountId,
  );
}

function toggleDestination(account) {
  const existing = selectedDestination(account.id);
  if (existing) {
    form.destinations = form.destinations.filter(
      (destination) => destination.social_account_id !== account.id,
    );
    return;
  }
  if (!isAccountSelectable(account)) return;
  form.destinations.push({
    social_account_id: account.id,
    account_name: account.account_name,
    platform: account.platform,
    is_enabled: true,
    caption_mode: "ORIGINAL",
    caption_template: "",
    caption_prefix: "",
    caption_suffix: "",
    hashtags: "",
    hashtag_mode: "APPEND",
  });
}

function splitHashtags(value) {
  return value
    .split(/[\s,]+/)
    .map((tag) => tag.trim())
    .filter(Boolean);
}

function buildPayload() {
  return {
    name: form.name.trim(),
    description: form.description.trim() || null,
    trigger_type: "NEW_TELEGRAM_POST",
    conditions: {
      content_types: form.content_types,
      source_ids: form.source_ids,
      text_contains: form.text_contains.trim() || null,
    },
    priority: Number(form.priority),
    publishing_delay_seconds: Number(form.publishing_delay_seconds),
    automatic_publishing: form.automatic_publishing,
    is_active: form.is_active,
    destinations: form.destinations.map((destination) => ({
      social_account_id: destination.social_account_id,
      is_enabled: destination.is_enabled,
      caption_mode: destination.caption_mode,
      caption_template: destination.caption_template || null,
      caption_prefix: destination.caption_prefix || null,
      caption_suffix: destination.caption_suffix || null,
      hashtags: splitHashtags(destination.hashtags),
      hashtag_mode: destination.hashtag_mode,
    })),
  };
}

async function saveRule() {
  actionError.value = "";
  if (!form.name.trim()) {
    actionError.value = "Enter a rule name.";
    return;
  }
  if (!form.content_types.length) {
    actionError.value = "Select at least one content type.";
    return;
  }
  if (!form.destinations.length) {
    actionError.value = "Select at least one connected destination account.";
    return;
  }
  saving.value = true;
  try {
    const payload = buildPayload();
    if (editingRuleId.value) {
      await updateAutomationRule(editingRuleId.value, payload);
    } else {
      await createAutomationRule(payload);
    }
    editorOpen.value = false;
    await loadPage();
  } catch (error) {
    actionError.value = errorText(error);
  } finally {
    saving.value = false;
  }
}

async function changeRuleStatus(rule) {
  actionError.value = "";
  try {
    await toggleAutomationRule(rule.id, !rule.is_active);
    await loadPage();
  } catch (error) {
    actionError.value = errorText(error);
  }
}

async function copyRule(rule) {
  actionError.value = "";
  try {
    await duplicateAutomationRule(rule.id);
    await loadPage();
  } catch (error) {
    actionError.value = errorText(error);
  }
}

async function removeRule(rule) {
  if (!window.confirm(`Delete "${rule.name}"? Existing jobs and execution records are retained.`)) {
    return;
  }
  actionError.value = "";
  try {
    await deleteAutomationRule(rule.id);
    await loadPage();
  } catch (error) {
    actionError.value = errorText(error);
  }
}

async function runDryRun(ruleId = null) {
  actionError.value = "";
  dryRunResult.value = null;
  activeTab.value = "test";
  if (!selectedMessageId.value) {
    actionError.value = "Select a completed Telegram post to test.";
    return;
  }
  dryRunLoading.value = true;
  try {
    dryRunResult.value = await dryRunAutomation(selectedMessageId.value, ruleId);
  } catch (error) {
    actionError.value = errorText(error);
  } finally {
    dryRunLoading.value = false;
  }
}

async function viewRuleExecutions(rule) {
  actionError.value = "";
  activeTab.value = "executions";
  executionOffset.value = 0;
  executionLoading.value = true;
  try {
    const data = await listAutomationExecutions({
      limit: pageSize,
      offset: 0,
      rule_id: rule.id,
    });
    executions.value = data.items;
    totalExecutions.value = data.total;
  } catch (error) {
    actionError.value = errorText(error);
  } finally {
    executionLoading.value = false;
  }
}

async function changeExecutionPage(direction) {
  executionOffset.value = Math.max(0, executionOffset.value + direction * pageSize);
  await loadExecutions();
}

function formatDate(value) {
  return value ? new Date(value).toLocaleString() : "Never";
}

onMounted(loadPage);
</script>

<template>
  <section class="automation-page">
    <header class="page-header">
      <div>
        <p class="eyebrow">
          Telegram-first workflows
        </p>
        <h1>Automation Rules</h1>
        <p class="muted">
          Match collected Telegram posts and prepare idempotent publishing jobs.
          No external posts are published in this phase.
        </p>
      </div>
      <button
        class="primary"
        type="button"
        @click="openEditor()"
      >
        Create rule
      </button>
    </header>

    <p
      v-if="pageError"
      class="alert error"
      role="alert"
    >
      {{ pageError }}
    </p>
    <p
      v-if="actionError"
      class="alert error"
      role="alert"
    >
      {{ actionError }}
    </p>

    <nav
      class="tabs"
      aria-label="Automation sections"
    >
      <button
        type="button"
        :aria-current="activeTab === 'rules' ? 'page' : undefined"
        @click="activeTab = 'rules'"
      >
        Rules
      </button>
      <button
        type="button"
        :aria-current="activeTab === 'test' ? 'page' : undefined"
        @click="activeTab = 'test'; dryRunResult = null"
      >
        Dry run
      </button>
      <button
        type="button"
        :aria-current="activeTab === 'executions' ? 'page' : undefined"
        @click="activeTab = 'executions'; loadExecutions()"
      >
        Execution history
      </button>
    </nav>

    <div
      v-if="loading"
      class="panel muted"
      role="status"
    >
      Loading automation data…
    </div>

    <section
      v-else-if="activeTab === 'rules'"
      class="panel"
    >
      <div class="section-heading">
        <div>
          <h2>Your rules</h2>
          <p class="muted">
            Higher priority runs first; matching rules all run.
          </p>
        </div>
      </div>
      <div
        v-if="rules.length"
        class="table-wrap"
      >
        <table>
          <thead>
            <tr>
              <th>Rule</th>
              <th>Trigger / content</th>
              <th>Destinations</th>
              <th>Delay</th>
              <th>Priority</th>
              <th>Status</th>
              <th>Last execution</th>
              <th>Actions</th>
            </tr>
          </thead>
          <tbody>
            <tr
              v-for="rule in rules"
              :key="rule.id"
            >
              <td>
                <strong>{{ rule.name }}</strong>
                <small v-if="rule.description">{{ rule.description }}</small>
              </td>
              <td>
                <span>{{ rule.trigger_type }}</span>
                <small>{{ rule.conditions.content_types.join(", ") }}</small>
              </td>
              <td>
                <span
                  v-for="destination in rule.destinations"
                  :key="destination.id"
                  class="chip"
                >
                  {{ destination.platform }} · {{ destination.account_name }}
                </span>
              </td>
              <td>{{ rule.publishing_delay_seconds }} sec</td>
              <td>{{ rule.priority }}</td>
              <td>
                <span :class="['status', rule.is_active ? 'active' : 'paused']">
                  {{ rule.is_active ? "Active" : "Paused" }}
                </span>
              </td>
              <td>
                {{ formatDate(rule.last_execution_at) }}
                <small v-if="rule.last_execution_status">{{ rule.last_execution_status }}</small>
              </td>
              <td class="actions">
                <button
                  type="button"
                  @click="openEditor(rule)"
                >
                  Edit
                </button>
                <button
                  type="button"
                  @click="viewRuleExecutions(rule)"
                >
                  History
                </button>
                <button
                  type="button"
                  @click="runDryRun(rule.id)"
                >
                  Test
                </button>
                <button
                  type="button"
                  @click="copyRule(rule)"
                >
                  Duplicate
                </button>
                <button
                  type="button"
                  @click="changeRuleStatus(rule)"
                >
                  {{ rule.is_active ? "Pause" : "Activate" }}
                </button>
                <button
                  class="danger-text"
                  type="button"
                  @click="removeRule(rule)"
                >
                  Delete
                </button>
              </td>
            </tr>
          </tbody>
        </table>
      </div>
      <div
        v-else
        class="empty-state"
      >
        <h3>No automation rules yet</h3>
        <p>Create a rule to preview how Telegram posts map to connected accounts.</p>
        <button
          class="primary"
          type="button"
          @click="openEditor()"
        >
          Create your first rule
        </button>
      </div>
      <div class="pagination">
        <button
          type="button"
          :disabled="ruleOffset === 0"
          @click="ruleOffset = Math.max(0, ruleOffset - pageSize); loadPage()"
        >
          Previous
        </button>
        <span>Showing {{ rules.length }} of {{ totalRules }} rules</span>
        <button
          type="button"
          :disabled="ruleOffset + rules.length >= totalRules"
          @click="ruleOffset += pageSize; loadPage()"
        >
          Next
        </button>
      </div>
    </section>

    <section
      v-else-if="activeTab === 'test'"
      class="panel"
    >
      <h2>Dry-run a Telegram post</h2>
      <p class="muted">
        This evaluates rules and previews job payloads without creating jobs or publishing content.
      </p>
      <div class="inline-form">
        <label for="dry-run-post">Completed Telegram post</label>
        <select
          id="dry-run-post"
          v-model="selectedMessageId"
        >
          <option value="">
            Select a post
          </option>
          <option
            v-for="message in messages"
            :key="message.id"
            :value="message.id"
          >
            {{ message.caption || message.text || message.message_type }} ·
            {{ formatDate(message.telegram_message_date) }}
          </option>
        </select>
        <button
          class="primary"
          type="button"
          :disabled="dryRunLoading"
          @click="runDryRun()"
        >
          {{ dryRunLoading ? "Testing…" : "Run dry run" }}
        </button>
      </div>
      <p
        v-if="!messages.length"
        class="empty-state"
      >
        No completed Telegram messages are available to test.
      </p>
      <div
        v-if="dryRunResult"
        class="dry-run-results"
      >
        <h3>
          {{ dryRunResult.content_type }} ·
          {{ dryRunResult.ready ? "Ready" : "Not ready" }}
        </h3>
        <article
          v-for="item in dryRunResult.items"
          :key="item.rule_id"
          class="result-card"
        >
          <div class="section-heading">
            <strong>{{ item.rule_name }}</strong>
            <span class="status">{{ item.status }}</span>
          </div>
          <p>Matched: {{ item.matched ? "Yes" : "No" }}</p>
          <ul
            v-if="item.warnings.length"
            class="warning-list"
          >
            <li
              v-for="warning in item.warnings"
              :key="warning"
            >
              {{ warning }}
            </li>
          </ul>
          <div
            v-for="destination in item.destinations"
            :key="destination.social_account_id"
            class="preview"
          >
            <strong>{{ destination.platform }} · {{ destination.account_name }}</strong>
            <p>Will create job: {{ destination.eligible ? "Yes" : "No" }}</p>
            <p
              v-if="destination.reason"
              class="muted"
            >
              Reason: {{ destination.reason }}
            </p>
            <p
              v-if="destination.missing_permissions.length"
              class="muted"
            >
              Missing permissions: {{ destination.missing_permissions.join(", ") }}
            </p>
            <p><strong>Caption:</strong> {{ destination.caption || "(empty)" }}</p>
            <p><strong>Hashtags:</strong> {{ destination.hashtags.join(" ") || "(none)" }}</p>
            <p><strong>Intended time:</strong> {{ formatDate(destination.scheduled_at) }}</p>
          </div>
        </article>
        <p
          v-if="!dryRunResult.items.length"
          class="empty-state"
        >
          No active rules are configured.
        </p>
      </div>
    </section>

    <section
      v-else
      class="panel"
    >
      <div class="section-heading">
        <div>
          <h2>Execution history</h2>
          <p class="muted">
            Evaluations and job creation outcomes. External publishing is not performed here.
          </p>
        </div>
      </div>
      <p
        v-if="executionLoading"
        role="status"
      >
        Loading executions…
      </p>
      <div
        v-else-if="executions.length"
        class="table-wrap"
      >
        <table>
          <thead>
            <tr>
              <th>Time</th>
              <th>Rule</th>
              <th>Source key</th>
              <th>Result</th>
              <th>Jobs / warnings</th>
            </tr>
          </thead>
          <tbody>
            <tr
              v-for="execution in executions"
              :key="execution.id"
            >
              <td>{{ formatDate(execution.created_at) }}</td>
              <td>{{ execution.rule_name }}</td>
              <td class="source-key">
                {{ execution.source_post_key }}
              </td>
              <td><span class="status">{{ execution.status }}</span></td>
              <td>
                <p
                  v-for="job in execution.result.jobs || []"
                  :key="job.publishing_job_id"
                >
                  {{ job.platform }} · {{ job.status }} · {{ formatDate(job.scheduled_at) }}
                </p>
                <p
                  v-for="warning in execution.result.warnings || []"
                  :key="`${warning.platform}-${warning.reason}`"
                  class="warning-text"
                >
                  {{ warning.platform }}: {{ warning.reason }}
                  <span v-if="warning.missing_permissions?.length">
                    ({{ warning.missing_permissions.join(", ") }})
                  </span>
                </p>
                <span v-if="!execution.result.jobs?.length && !execution.result.warnings?.length">No jobs created</span>
                <p
                  v-if="execution.error_message"
                  class="warning-text"
                >
                  {{ execution.error_message }}
                </p>
              </td>
            </tr>
          </tbody>
        </table>
      </div>
      <p
        v-else-if="!executionLoading"
        class="empty-state"
      >
        No executions recorded yet.
      </p>
      <div class="pagination">
        <button
          type="button"
          :disabled="executionOffset === 0 || executionLoading"
          @click="changeExecutionPage(-1)"
        >
          Previous
        </button>
        <span>{{ totalExecutions }} executions</span>
        <button
          type="button"
          :disabled="executionOffset + executions.length >= totalExecutions || executionLoading"
          @click="changeExecutionPage(1)"
        >
          Next
        </button>
      </div>
    </section>

    <div
      v-if="editorOpen"
      class="modal-backdrop"
      role="presentation"
    >
      <section
        class="editor-modal"
        role="dialog"
        aria-modal="true"
        aria-labelledby="editor-title"
      >
        <header class="section-heading">
          <div>
            <p class="eyebrow">
              Rule builder
            </p>
            <h2 id="editor-title">
              {{ editingRuleId ? "Edit rule" : "Create rule" }}
            </h2>
          </div>
          <button
            type="button"
            aria-label="Close"
            @click="editorOpen = false"
          >
            ×
          </button>
        </header>
        <form @submit.prevent="saveRule">
          <div class="form-grid">
            <label>
              Rule name
              <input
                v-model="form.name"
                required
                minlength="2"
                maxlength="200"
              >
            </label>
            <label>
              Description
              <input
                v-model="form.description"
                maxlength="2000"
              >
            </label>
            <label>
              Priority (higher runs first)
              <input
                v-model.number="form.priority"
                type="number"
                min="-1000"
                max="1000"
              >
            </label>
            <label>
              Publishing delay (seconds)
              <input
                v-model.number="form.publishing_delay_seconds"
                type="number"
                min="0"
                max="31536000"
              >
            </label>
            <label class="wide">
              Telegram source (leave empty for all owned sources)
              <select
                v-model="form.source_ids"
                multiple
                size="4"
              >
                <option
                  v-for="source in options?.sources || []"
                  :key="source.id"
                  :value="source.id"
                >
                  {{ source.title }}
                </option>
              </select>
            </label>
            <label class="wide">
              Caption/text contains
              <input
                v-model="form.text_contains"
                maxlength="500"
                placeholder="Optional phrase filter"
              >
            </label>
          </div>
          <fieldset>
            <legend>Trigger and content types</legend>
            <p class="muted">
              Trigger: New Telegram post. Selected content types are alternatives; other filters are
              combined with AND.
            </p>
            <label
              v-for="contentType in options?.content_types || []"
              :key="contentType"
              class="check"
            >
              <input
                v-model="form.content_types"
                type="checkbox"
                :value="contentType"
              >
              {{ contentType }}
            </label>
          </fieldset>
          <fieldset>
            <legend>Connected destination accounts</legend>
            <p
              v-if="!accounts.length"
              class="muted"
            >
              Connect social accounts before selecting destinations.
            </p>
            <label
              v-for="account in allAccounts"
              :key="account.id"
              class="account-option"
            >
              <input
                type="checkbox"
                :checked="Boolean(selectedDestination(account.id))"
                :disabled="!isAccountSelectable(account) && !selectedDestination(account.id)"
                @change="toggleDestination(account)"
              >
              <span>
                <strong>{{ account.platform }} · {{ account.account_name }}</strong>
                <small>{{ account.connection_status }}{{ !account.is_active ? " · inactive" : "" }}</small>
              </span>
            </label>
            <p class="warning-text">
              Phase 4 connections currently request identity/read scopes. Publishing permissions must be granted before
              eligible jobs can be created.
            </p>
          </fieldset>
          <section
            v-for="destination in form.destinations"
            :key="destination.social_account_id"
            class="destination-editor"
          >
            <h3>{{ destination.platform }} · {{ destination.account_name }}</h3>
            <label class="check">
              <input
                v-model="destination.is_enabled"
                type="checkbox"
              >
              Destination enabled
            </label>
            <div class="form-grid">
              <label>
                Caption mode
                <select v-model="destination.caption_mode">
                  <option value="ORIGINAL">Original Telegram caption</option>
                  <option value="CUSTOM">Custom caption</option>
                  <option value="PREFIX_SUFFIX">Prefix and suffix</option>
                  <option value="TEMPLATE">Template</option>
                </select>
              </label>
              <label v-if="['CUSTOM', 'TEMPLATE'].includes(destination.caption_mode)">
                {{ destination.caption_mode === "TEMPLATE" ? "Caption template" : "Custom caption" }}
                <textarea
                  v-model="destination.caption_template"
                  rows="3"
                  maxlength="5000"
                />
              </label>
              <template v-if="destination.caption_mode === 'PREFIX_SUFFIX'">
                <label>Prefix<textarea
                  v-model="destination.caption_prefix"
                  rows="2"
                  maxlength="2000"
                /></label>
                <label>Suffix<textarea
                  v-model="destination.caption_suffix"
                  rows="2"
                  maxlength="2000"
                /></label>
              </template>
              <label>
                Hashtags
                <input
                  v-model="destination.hashtags"
                  placeholder="#social #news"
                >
              </label>
              <label>
                Hashtag handling
                <select v-model="destination.hashtag_mode">
                  <option value="APPEND">Keep original and add these</option>
                  <option value="REPLACE">Replace original hashtags</option>
                  <option value="REMOVE">Remove matching original hashtags</option>
                </select>
              </label>
            </div>
            <p
              v-if="destination.caption_mode === 'TEMPLATE'"
              class="muted"
            >
              Available placeholders: {original_caption}, {channel_name}, {post_date}, {hashtags}
            </p>
          </section>
          <fieldset class="inline-options">
            <label class="check"><input
              v-model="form.automatic_publishing"
              type="checkbox"
            > Create jobs
              automatically</label>
            <label class="check"><input
              v-model="form.is_active"
              type="checkbox"
            > Rule active</label>
          </fieldset>
          <p
            v-if="actionError"
            class="alert error"
            role="alert"
          >
            {{ actionError }}
          </p>
          <footer class="modal-actions">
            <button
              type="button"
              @click="editorOpen = false"
            >
              Cancel
            </button>
            <button
              class="primary"
              type="submit"
              :disabled="saving"
            >
              {{ saving ? "Saving…" : "Save rule" }}
            </button>
          </footer>
        </form>
      </section>
    </div>
  </section>
</template>

<style scoped>
.automation-page {
  display: grid;
  gap: 20px;
  color: #e2e8f0;
}

.page-header,
.section-heading,
.modal-actions,
.pagination {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 16px;
}

.page-header h1,
h2,
h3,
p {
  margin-top: 0;
}

.muted,
small {
  color: #94a3b8;
}

.eyebrow {
  color: #60a5fa;
  text-transform: uppercase;
  letter-spacing: .08em;
  font-size: .75rem;
  margin-bottom: 6px;
}

.panel,
.result-card,
.destination-editor {
  background: #111827;
  border: 1px solid #334155;
  border-radius: 12px;
  padding: 20px;
}

.tabs {
  display: flex;
  gap: 8px;
  border-bottom: 1px solid #334155;
}

button,
input,
select,
textarea {
  font: inherit;
}

button {
  cursor: pointer;
  border: 1px solid #475569;
  background: #1e293b;
  color: #e2e8f0;
  padding: 8px 12px;
  border-radius: 8px;
}

button:disabled {
  opacity: .5;
  cursor: not-allowed;
}

.tabs button[aria-current="page"] {
  color: #93c5fd;
  border-color: #3b82f6;
}

.primary {
  background: #2563eb;
  border-color: #2563eb;
  color: white;
}

.danger-text,
.warning-text {
  color: #fca5a5;
}

.table-wrap {
  overflow-x: auto;
}

table {
  border-collapse: collapse;
  width: 100%;
  min-width: 900px;
}

th,
td {
  text-align: left;
  vertical-align: top;
  border-bottom: 1px solid #334155;
  padding: 12px 10px;
}

td small {
  display: block;
  margin-top: 4px;
  max-width: 220px;
  overflow-wrap: anywhere;
}

.actions {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
  max-width: 280px;
}

.actions button {
  padding: 5px 8px;
  font-size: .8rem;
}

.chip,
.status {
  display: inline-block;
  border-radius: 999px;
  padding: 4px 8px;
  margin: 2px;
  background: #1e293b;
  font-size: .8rem;
  white-space: nowrap;
}

.active {
  color: #86efac;
}

.paused {
  color: #fcd34d;
}

.empty-state {
  text-align: center;
  padding: 36px 12px;
  color: #94a3b8;
}

.pagination {
  margin-top: 18px;
}

.inline-form {
  display: flex;
  align-items: end;
  gap: 12px;
  flex-wrap: wrap;
}

label {
  display: grid;
  gap: 6px;
  color: #cbd5e1;
}

input,
select,
textarea {
  width: 100%;
  box-sizing: border-box;
  border: 1px solid #475569;
  background: #0f172a;
  color: #e2e8f0;
  border-radius: 7px;
  padding: 8px;
}

select[multiple] {
  min-height: 100px;
}

.inline-form select {
  min-width: min(460px, 72vw);
}

.dry-run-results {
  display: grid;
  gap: 12px;
  margin-top: 24px;
}

.result-card {
  padding: 16px;
}

.preview {
  border-top: 1px solid #334155;
  margin-top: 12px;
  padding-top: 12px;
  overflow-wrap: anywhere;
}

.warning-list {
  color: #fcd34d;
}

.alert {
  padding: 12px;
  border-radius: 8px;
}

.error {
  background: #451a1a;
  color: #fecaca;
}

.modal-backdrop {
  position: fixed;
  inset: 0;
  z-index: 20;
  display: grid;
  place-items: center;
  background: rgb(2 6 23 / 75%);
  padding: 16px;
}

.editor-modal {
  width: min(900px, 100%);
  max-height: 92vh;
  overflow-y: auto;
  background: #0f172a;
  border: 1px solid #475569;
  border-radius: 14px;
  padding: 22px;
  box-shadow: 0 24px 80px rgb(0 0 0 / 45%);
}

.form-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 14px;
}

.wide {
  grid-column: 1 / -1;
}

fieldset {
  border: 1px solid #334155;
  border-radius: 10px;
  margin: 20px 0;
  padding: 14px;
}

legend {
  padding: 0 8px;
  color: #93c5fd;
}

.check {
  display: inline-flex;
  align-items: center;
  gap: 8px;
  margin: 6px 12px 6px 0;
}

.check input,
.account-option input {
  width: auto;
}

.account-option {
  display: flex;
  grid-template-columns: auto 1fr;
  align-items: center;
  gap: 10px;
  padding: 8px 0;
}

.account-option small {
  display: block;
}

.destination-editor {
  margin: 14px 0;
}

.source-key {
  max-width: 220px;
  overflow-wrap: anywhere;
}

.modal-actions {
  justify-content: flex-end;
  margin-top: 18px;
}

@media (max-width: 720px) {
  .page-header {
    align-items: flex-start;
    flex-direction: column;
  }

  .form-grid {
    grid-template-columns: 1fr;
  }

  .wide {
    grid-column: auto;
  }

  .panel {
    padding: 14px;
  }

  .inline-form {
    align-items: stretch;
    flex-direction: column;
  }

  .inline-form select {
    min-width: 0;
  }
}
</style>
