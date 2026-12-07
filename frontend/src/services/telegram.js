import { api } from "./api";

export async function getTelegramOverview() {
  const { data } = await api.get("/telegram/overview");
  return data;
}

export async function listTelegramBots() {
  const { data } = await api.get("/telegram/bots");
  return data;
}

export async function configureTelegramBot(payload) {
  const { data } = await api.post("/telegram/bots", payload);
  return data;
}

export async function verifyTelegramBot(botId) {
  const { data } = await api.post(`/telegram/bots/${botId}/verify`);
  return data;
}

export async function registerTelegramWebhook(botId) {
  const { data } = await api.post(`/telegram/bots/${botId}/webhook`);
  return data;
}

export async function deleteTelegramWebhook(botId) {
  const { data } = await api.delete(`/telegram/bots/${botId}/webhook`);
  return data;
}

export async function deleteTelegramBot(botId) {
  await api.delete(`/telegram/bots/${botId}`);
}

export async function listTelegramSources() {
  const { data } = await api.get("/telegram/sources");
  return data;
}

export async function registerTelegramSource(payload) {
  const { data } = await api.post("/telegram/sources", payload);
  return data;
}

export async function updateTelegramSourceStatus(sourceId, isActive) {
  const { data } = await api.patch(`/telegram/sources/${sourceId}/status`, {
    is_active: isActive,
  });
  return data;
}

export async function deleteTelegramSource(sourceId) {
  await api.delete(`/telegram/sources/${sourceId}`);
}

export async function listTelegramMessages(params = {}) {
  const { data } = await api.get("/telegram/messages", { params });
  return data;
}

export async function getTelegramMessage(messageId) {
  const { data } = await api.get(`/telegram/messages/${messageId}`);
  return data;
}

export async function getTelegramMessageMedia(messageId) {
  const { data } = await api.get(`/telegram/messages/${messageId}/media`);
  return data;
}
