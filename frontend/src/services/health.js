import axios from "axios";

const api = axios.create({ baseURL: "/api/v1" });

export async function getReadiness() {
  const { data } = await api.get("/health/ready");
  return data;
}
