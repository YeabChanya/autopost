import { api } from "@/services/api";

export async function listPublishingJobs(params = {}) {
  const { data } = await api.get("/publishing/jobs", { params });
  return data;
}

export async function getPublishingJob(jobId) {
  const { data } = await api.get(`/publishing/jobs/${jobId}`);
  return data;
}

export async function retryPublishingJob(jobId) {
  const { data } = await api.post(`/publishing/jobs/${jobId}/retry`);
  return data;
}

export async function cancelPublishingJob(jobId) {
  const { data } = await api.post(`/publishing/jobs/${jobId}/cancel`);
  return data;
}

export async function getTikTokPublishingOptions(jobId) {
  const { data } = await api.get(
    `/publishing/jobs/${jobId}/tiktok-options`,
  );
  return data;
}

export async function approveTikTokPublishing(jobId, payload) {
  const { data } = await api.post(
    `/publishing/jobs/${jobId}/tiktok-approval`,
    payload,
  );
  return data;
}
