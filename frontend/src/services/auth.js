import { api } from "./api";

export async function login(email, password) {
  const { data } = await api.post("/auth/login", { email, password });
  return data;
}

export async function register(email, fullName, password) {
  const { data } = await api.post("/auth/register", {
    email,
    full_name: fullName,
    password,
  });
  return data;
}

export async function getMe() {
  const { data } = await api.get("/auth/me");
  return data;
}

export async function logout(refreshToken) {
  await api.post(
    "/auth/logout",
    refreshToken ? { refresh_token: refreshToken } : {},
  );
}

export async function refresh() {
  const { data } = await api.post("/auth/refresh");
  return data;
}
