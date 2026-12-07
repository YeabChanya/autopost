import { beforeEach, describe, expect, it, vi } from "vitest";

const { api } = vi.hoisted(() => ({
  api: {
    get: vi.fn(),
    post: vi.fn(),
    patch: vi.fn(),
    delete: vi.fn(),
  },
}));

vi.mock("@/services/api", () => ({ api }));

import {
  createAutomationRule,
  dryRunAutomation,
  listAutomationExecutions,
  toggleAutomationRule,
} from "@/services/automation";

describe("automation API service", () => {
  beforeEach(() => {
    vi.clearAllMocks();
  });

  it("creates rules through the versioned API client", async () => {
    api.post.mockResolvedValue({ data: { id: "rule-1" } });
    const payload = { name: "Telegram to page", destinations: [] };

    await expect(createAutomationRule(payload)).resolves.toEqual({ id: "rule-1" });
    expect(api.post).toHaveBeenCalledWith("/automation/rules", payload);
  });

  it("runs a dry-run without using a publishing endpoint", async () => {
    api.post.mockResolvedValue({ data: { items: [] } });

    await dryRunAutomation("message-1", "rule-1");

    expect(api.post).toHaveBeenCalledWith("/automation/rules/rule-1/test", {
      source_message_id: "message-1",
    });
  });

  it("passes pagination and status filters to execution history", async () => {
    api.get.mockResolvedValue({ data: { items: [], total: 0 } });
    const params = { limit: 20, offset: 10, status_filter: "COMPLETED" };

    await listAutomationExecutions(params);

    expect(api.get).toHaveBeenCalledWith("/automation/executions", { params });
  });

  it("sends the requested active state when toggling a rule", async () => {
    api.post.mockResolvedValue({ data: { id: "rule-1", is_active: false } });

    await toggleAutomationRule("rule-1", false);

    expect(api.post).toHaveBeenCalledWith("/automation/rules/rule-1/toggle", {
      is_active: false,
    });
  });
});
