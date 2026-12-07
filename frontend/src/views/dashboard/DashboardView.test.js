import { mount } from "@vue/test-utils";
import { beforeEach, describe, expect, it, vi } from "vitest";
import DashboardView from "./DashboardView.vue";

vi.mock("@/services/api", () => ({
  api: { get: vi.fn() },
  getErrorMessage: vi.fn(),
}));

import { api } from "@/services/api";

describe("DashboardView", () => {
  beforeEach(() => {
    vi.clearAllMocks();
  });

  it("renders service statuses", async () => {
    api.get.mockResolvedValue({
      data: { total_posts: 0 },
    });

    const wrapper = mount(DashboardView);
    await vi.waitFor(() => expect(wrapper.text()).toContain("total posts"));
    expect(wrapper.text()).toContain("0");
  });
});
