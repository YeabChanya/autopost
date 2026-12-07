<script setup>
import { onMounted, reactive, ref } from "vue";
import {
  approveTikTokPublishing,
  cancelPublishingJob,
  getPublishingJob,
  getTikTokPublishingOptions,
  listPublishingJobs,
  retryPublishingJob,
} from "@/services/publishing";

const jobs = ref([]);
const total = ref(0);
const offset = ref(0);
const limit = 25;
const loading = ref(false);
const actionError = ref("");
const pageError = ref("");
const actionBusyId = ref("");
const expandedJobId = ref("");
const jobDetails = ref({});
const approvalJob = ref(null);
const approvalOptions = ref(null);
const approvalLoading = ref(false);
const approvalError = ref("");
const approval = reactive({
  privacy_level: "",
  user_consented: false,
  disable_comment: false,
  disable_duet: false,
  disable_stitch: false,
  brand_content_toggle: false,
  brand_organic_toggle: false,
  is_aigc: false,
});
const filters = reactive({ status: "", platform: "" });

function errorText(error) {
  const detail = error?.response?.data?.detail;
  return typeof detail === "string"
    ? detail.replaceAll("_", " ")
    : "The request could not be completed. Please try again.";
}

async function loadJobs() {
  loading.value = true;
  pageError.value = "";
  try {
    const data = await listPublishingJobs({
      limit,
      offset: offset.value,
      ...(filters.status ? { status: filters.status } : {}),
      ...(filters.platform ? { platform: filters.platform } : {}),
    });
    jobs.value = data.items;
    total.value = data.total;
    expandedJobId.value = "";
  } catch (error) {
    pageError.value = errorText(error);
  } finally {
    loading.value = false;
  }
}

async function applyFilters() {
  offset.value = 0;
  await loadJobs();
}

async function changePage(direction) {
  offset.value = Math.max(0, offset.value + direction * limit);
  await loadJobs();
}

async function toggleDetails(job) {
  if (expandedJobId.value === job.id) {
    expandedJobId.value = "";
    return;
  }
  expandedJobId.value = job.id;
  if (jobDetails.value[job.id]) return;
  actionError.value = "";
  try {
    jobDetails.value[job.id] = await getPublishingJob(job.id);
  } catch (error) {
    actionError.value = errorText(error);
  }
}

async function runAction(job, action) {
  actionBusyId.value = job.id;
  actionError.value = "";
  try {
    if (action === "retry") await retryPublishingJob(job.id);
    else await cancelPublishingJob(job.id);
    await loadJobs();
  } catch (error) {
    actionError.value = errorText(error);
  } finally {
    actionBusyId.value = "";
  }
}

async function openTikTokApproval(job) {
  approvalJob.value = job;
  approvalOptions.value = null;
  approvalError.value = "";
  approval.user_consented = false;
  approvalLoading.value = true;
  try {
    approvalOptions.value = await getTikTokPublishingOptions(job.id);
    approval.privacy_level =
      approvalOptions.value.privacy_level_options[0] ?? "";
    approval.disable_comment = Boolean(
      approvalOptions.value.comment_disabled,
    );
    approval.disable_duet = Boolean(approvalOptions.value.duet_disabled);
    approval.disable_stitch = Boolean(approvalOptions.value.stitch_disabled);
    approval.brand_content_toggle = false;
    approval.brand_organic_toggle = false;
    approval.is_aigc = false;
  } catch (error) {
    approvalError.value = errorText(error);
  } finally {
    approvalLoading.value = false;
  }
}

function closeTikTokApproval() {
  approvalJob.value = null;
  approvalOptions.value = null;
  approvalError.value = "";
}

async function submitTikTokApproval() {
  if (!approvalJob.value || !approval.user_consented) return;
  approvalLoading.value = true;
  approvalError.value = "";
  try {
    await approveTikTokPublishing(approvalJob.value.id, { ...approval });
    closeTikTokApproval();
    await loadJobs();
  } catch (error) {
    approvalError.value = errorText(error);
  } finally {
    approvalLoading.value = false;
  }
}

function canCancel(status) {
  return ["PENDING", "SCHEDULED", "AWAITING_APPROVAL", "RETRYING"].includes(
    status,
  );
}

function formatDate(value) {
  return value ? new Date(value).toLocaleString() : "—";
}

onMounted(loadJobs);
</script>

<template>
  <section>
    <h1>Publishing History</h1>
    <p class="hint">
      Track publishing jobs across connected accounts. TikTok posts require
      explicit approval before submission.
    </p>

    <form
      class="filters"
      @submit.prevent="applyFilters"
    >
      <label>
        Status
        <select v-model="filters.status">
          <option value="">All statuses</option>
          <option
            v-for="status in [
              'PENDING',
              'SCHEDULED',
              'AWAITING_APPROVAL',
              'PROCESSING',
              'PUBLISHED',
              'FAILED',
              'RETRYING',
              'CANCELLED',
              'UNSUPPORTED',
              'UNKNOWN',
            ]"
            :key="status"
            :value="status"
          >
            {{ status.replaceAll("_", " ") }}
          </option>
        </select>
      </label>
      <label>
        Platform
        <select v-model="filters.platform">
          <option value="">All platforms</option>
          <option>FACEBOOK</option>
          <option>INSTAGRAM</option>
          <option>TIKTOK</option>
          <option>YOUTUBE</option>
        </select>
      </label>
      <button
        type="submit"
        :disabled="loading"
      >
        Apply filters
      </button>
    </form>

    <p
      v-if="pageError"
      role="alert"
    >
      {{ pageError }}
    </p>
    <p
      v-if="actionError"
      role="alert"
    >
      {{ actionError }}
    </p>
    <p v-if="loading">
      Loading publishing history…
    </p>
    <p
      v-else-if="jobs.length === 0"
      class="hint"
    >
      No publishing jobs found.
    </p>

    <div
      v-else
      class="cards"
    >
      <article
        v-for="job in jobs"
        :key="job.id"
        class="publishing-card"
      >
        <div class="job-heading">
          <div>
            <h2>{{ job.platform }} · {{ job.account_name }}</h2>
            <p class="hint">
              {{ job.content_type }} · {{ formatDate(job.created_at) }}
            </p>
          </div>
          <strong
            class="status"
            :data-status="job.status"
          >
            {{ job.status.replaceAll("_", " ") }}
          </strong>
        </div>
        <p class="caption">
          {{ job.caption || "No caption" }}
        </p>
        <dl class="job-meta">
          <dt>Scheduled</dt>
          <dd>{{ formatDate(job.scheduled_at) }}</dd>
          <dt>Attempts</dt>
          <dd>{{ job.attempt_count }} · retries {{ job.retry_count }}</dd>
          <template v-if="job.error_message">
            <dt>Error</dt>
            <dd role="alert">
              {{ job.error_message }}
            </dd>
          </template>
        </dl>
        <p
          v-if="job.status === 'UNKNOWN'"
          class="hint"
        >
          The platform outcome is uncertain. Automatic retry is disabled to
          prevent duplicate posts.
        </p>
        <div class="actions">
          <button
            type="button"
            @click="toggleDetails(job)"
          >
            {{ expandedJobId === job.id ? "Hide details" : "View details" }}
          </button>
          <a
            v-if="job.external_post_url"
            :href="job.external_post_url"
            target="_blank"
            rel="noopener noreferrer"
          >
            Open published post
          </a>
          <button
            v-if="job.status === 'AWAITING_APPROVAL' && job.platform === 'TIKTOK'"
            type="button"
            :disabled="actionBusyId === job.id"
            @click="openTikTokApproval(job)"
          >
            Review TikTok post
          </button>
          <button
            v-if="job.status === 'FAILED'"
            type="button"
            :disabled="actionBusyId === job.id"
            @click="runAction(job, 'retry')"
          >
            Retry
          </button>
          <button
            v-if="canCancel(job.status)"
            type="button"
            class="danger"
            :disabled="actionBusyId === job.id"
            @click="runAction(job, 'cancel')"
          >
            Cancel
          </button>
        </div>
        <div
          v-if="expandedJobId === job.id"
          class="job-details"
        >
          <p>Source post: {{ job.source_post_key }}</p>
          <p>Published: {{ formatDate(job.published_at) }}</p>
          <ul v-if="jobDetails[job.id]?.logs?.length">
            <li
              v-for="log in jobDetails[job.id].logs"
              :key="log.id"
            >
              {{ formatDate(log.created_at) }} · {{ log.status }} ·
              {{ log.message }}
            </li>
          </ul>
          <p
            v-else-if="jobDetails[job.id]"
            class="hint"
          >
            No event history.
          </p>
        </div>
      </article>
    </div>

    <div class="pagination">
      <button
        type="button"
        :disabled="loading || offset === 0"
        @click="changePage(-1)"
      >
        Previous
      </button>
      <span>{{ total ? offset + 1 : 0 }}–{{ Math.min(offset + limit, total) }} of {{ total }}</span>
      <button
        type="button"
        :disabled="loading || offset + limit >= total"
        @click="changePage(1)"
      >
        Next
      </button>
    </div>

    <div
      v-if="approvalJob"
      class="approval-backdrop"
      @click.self="closeTikTokApproval"
    >
      <section
        class="approval-dialog"
        role="dialog"
        aria-modal="true"
        aria-labelledby="approval-title"
      >
        <h2 id="approval-title">
          Approve TikTok post
        </h2>
        <p>
          Review the available privacy options and explicitly confirm that this
          post may be published to TikTok.
        </p>
        <p
          v-if="approvalError"
          role="alert"
        >
          {{ approvalError }}
        </p>
        <p v-if="approvalLoading && !approvalOptions">
          Loading creator options…
        </p>
        <form
          v-if="approvalOptions"
          @submit.prevent="submitTikTokApproval"
        >
          <label>
            Privacy
            <select
              v-model="approval.privacy_level"
              required
            >
              <option
                v-for="option in approvalOptions.privacy_level_options"
                :key="option"
                :value="option"
              >
                {{ option.replaceAll("_", " ") }}
              </option>
            </select>
          </label>
          <p
            v-if="approvalOptions.max_video_post_duration_sec"
            class="hint"
          >
            Maximum video duration:
            {{ approvalOptions.max_video_post_duration_sec }} seconds
          </p>
          <label v-if="approvalOptions.comment_disabled !== null">
            <input
              v-model="approval.disable_comment"
              type="checkbox"
              :disabled="approvalOptions.comment_disabled"
            >
            Disable comments
          </label>
          <label v-if="approvalOptions.duet_disabled !== null">
            <input
              v-model="approval.disable_duet"
              type="checkbox"
              :disabled="approvalOptions.duet_disabled"
            >
            Disable Duet
          </label>
          <label v-if="approvalOptions.stitch_disabled !== null">
            <input
              v-model="approval.disable_stitch"
              type="checkbox"
              :disabled="approvalOptions.stitch_disabled"
            >
            Disable Stitch
          </label>
          <label>
            <input
              v-model="approval.brand_content_toggle"
              type="checkbox"
            >
            This post contains branded content
          </label>
          <label>
            <input
              v-model="approval.brand_organic_toggle"
              type="checkbox"
            >
            This post promotes my own brand
          </label>
          <label>
            <input
              v-model="approval.is_aigc"
              type="checkbox"
            >
            This post contains AI-generated content
          </label>
          <label class="consent">
            <input
              v-model="approval.user_consented"
              type="checkbox"
              required
            >
            I approve publishing this content to this TikTok account.
          </label>
          <div class="actions">
            <button
              type="submit"
              :disabled="approvalLoading || !approval.user_consented"
            >
              Approve and queue
            </button>
            <button
              type="button"
              @click="closeTikTokApproval"
            >
              Close
            </button>
          </div>
        </form>
      </section>
    </div>
  </section>
</template>

<style scoped>
.publishing-card {
  display: grid;
  gap: 12px;
}

.job-heading {
  display: flex;
  justify-content: space-between;
  gap: 12px;
  align-items: flex-start;
}

.job-heading h2 {
  margin: 0;
  font-size: 1.05rem;
}

.job-heading p,
.caption {
  margin: 6px 0 0;
}

.status {
  white-space: nowrap;
  color: #93c5fd;
}

.job-meta {
  display: grid;
  grid-template-columns: 110px 1fr;
  gap: 6px 12px;
  margin: 0;
}

.job-meta dd {
  margin: 0;
  overflow-wrap: anywhere;
}

.job-details {
  border-top: 1px solid #334155;
  padding-top: 10px;
  overflow-wrap: anywhere;
}

.actions a {
  align-self: center;
  color: #93c5fd;
}

.pagination {
  display: flex;
  align-items: center;
  justify-content: center;
  gap: 16px;
  margin: 20px 0;
}

.pagination button,
.approval-dialog button,
.filters button {
  border: 0;
  border-radius: 8px;
  background: #2563eb;
  color: white;
  padding: 10px 12px;
  cursor: pointer;
}

.pagination button:disabled,
.approval-dialog button:disabled,
.filters button:disabled {
  opacity: 0.6;
  cursor: not-allowed;
}

.approval-backdrop {
  position: fixed;
  inset: 0;
  z-index: 20;
  display: grid;
  place-items: center;
  padding: 20px;
  background: rgb(2 6 23 / 75%);
}

.approval-dialog {
  width: min(520px, 100%);
  padding: 24px;
  border: 1px solid #475569;
  border-radius: 12px;
  background: #111827;
}

.approval-dialog label:not(.consent) {
  display: grid;
  gap: 8px;
  margin: 18px 0;
}

.approval-dialog select {
  padding: 10px;
  border: 1px solid #475569;
  border-radius: 8px;
  background: #0f172a;
  color: white;
}

.consent {
  display: flex;
  align-items: flex-start;
  gap: 10px;
  margin: 18px 0;
}

.danger {
  background: #991b1b !important;
}
</style>
