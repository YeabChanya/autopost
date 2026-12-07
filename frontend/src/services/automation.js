import { api } from "@/services/api";

export async function listAutomationRules(params = {}) {
  const { data } = await api.get("/automation/rules", { params });
  return data;
}

export async function createAutomationRule(payload) {
  const { data } = await api.post("/automation/rules", payload);
  return data;
}

export async function updateAutomationRule(ruleId, payload) {
  const { data } = await api.patch(`/automation/rules/${ruleId}`, payload);
  return data;
}

export async function toggleAutomationRule(ruleId, isActive) {
  const { data } = await api.post(`/automation/rules/${ruleId}/toggle`, {
    is_active: isActive,
  });
  return data;
}

export async function duplicateAutomationRule(ruleId) {
  const { data } = await api.post(`/automation/rules/${ruleId}/duplicate`);
  return data;
}

export async function deleteAutomationRule(ruleId) {
  await api.delete(`/automation/rules/${ruleId}`);
}

export async function getAutomationOptions() {
  const { data } = await api.get("/automation/options");
  return data;
}

export async function dryRunAutomation(sourceMessageId, ruleId = null) {
  const endpoint = ruleId
    ? `/automation/rules/${ruleId}/test`
    : "/automation/test";
  const { data } = await api.post(endpoint, {
    source_message_id: sourceMessageId,
  });
  return data;
}

export async function listAutomationExecutions(params = {}) {
  const { data } = await api.get("/automation/executions", { params });
  return data;
}

export async function listAutomationRuleExecutions(ruleId, params = {}) {
  const { data } = await api.get(`/automation/rules/${ruleId}/executions`, {
    params,
  });
  return data;
}
