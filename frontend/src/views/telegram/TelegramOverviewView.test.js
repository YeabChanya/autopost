import { mount } from "@vue/test-utils";
import { beforeEach, describe, expect, it, vi } from "vitest";
import TelegramOverviewView from "./TelegramOverviewView.vue";

vi.mock("@/services/telegram", () => ({
  getTelegramOverview: vi.fn(),
}));

import { getTelegramOverview } from "@/services/telegram";

describe("TelegramOverviewView", () => {
  beforeEach(() => {
    vi.clearAllMocks();
  });

  it("renders live Telegram statistics", async () => {
    getTelegramOverview.mockResolvedValue({
      total_bots: 2,
      verified_bots: 1,
      total_sources: 3,
      active_sources: 2,
      total_messages: 12,
    });
    const wrapper = mount(TelegramOverviewView);
    await vi.waitFor(() => expect(wrapper.text()).toContain("total bots"));
    expect(wrapper.text()).toContain("2");
  });
});
