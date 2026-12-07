import { api } from "@/services/api";

export function listSocialAccounts() {
  return api.get("/social-accounts").then((response) => response.data);
}

export function connectSocialAccount(platform) {
  return api
    .post("/social-accounts/connect", { platform })
    .then((response) => response.data);
}

export function listSocialAccountCandidates(transactionId) {
  return api
    .get(`/social-accounts/pending/${transactionId}`)
    .then((response) => response.data);
}

export function selectSocialAccountCandidate(transactionId, candidateId) {
  return api
    .post(`/social-accounts/pending/${transactionId}/select`, {
      candidate_id: candidateId,
    })
    .then((response) => response.data);
}

export function validateSocialAccount(accountId) {
  return api
    .post(`/social-accounts/${accountId}/validate`)
    .then((response) => response.data);
}

export function reauthorizeSocialAccount(accountId) {
  return api
    .post(`/social-accounts/${accountId}/reauthorize`)
    .then((response) => response.data);
}

export function disconnectSocialAccount(accountId) {
  return api.delete(`/social-accounts/${accountId}`);
}
