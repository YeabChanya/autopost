import { flushPromises, mount } from "@vue/test-utils";
import { beforeEach, describe, expect, it, vi } from "vitest";
import AutomationView from "./AutomationView.vue";

const automationApi = vi.hoisted(() => ({
  createAutomationRule: vi.fn(),
  deleteAutomationRule: vi.fn(),
  dryRunAutomation: vi.fn(),
  duplicateAutomationRule: vi.fn(),
  getAutomationOptions: vi.fn(),
  listAutomationExecutions: vi.fn(),
  listAutomationRules: vi.fn(),
  toggleAutomationRule: vi.fn(),
  updateAutomationRule: vi.fn(),
}));
const socialApi = vi.hoisted(() => ({ listSocialAccounts: vi.fn() }));
const telegramApi = vi.hoisted(() => ({ listTelegramMessages: vi.fn() }));

vi.mock("@/services/automation", () => automationApi);
vi.mock("@/services/socialAccounts", () => socialApi);
vi.mock("@/services/telegram", () => telegramApi);

describe("AutomationView", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    automationApi.listAutomationRules.mockResolvedValue({
      items: [
        {
          id: "rule-1",
          name: "Telegram photos",
          description: null,
          trigger_type: "NEW_TELEGRAM_POST",
          conditions: { content_types: ["PHOTO"], source_ids: [] },
          priority: 2,
          publishing_delay_seconds: 0,
          automatic_publishing: true,
          is_active: true,
          destinations: [],
          last_execution_at: null,
          last_execution_status: null,
        },
      ],
      total: 1,
    });
    automationApi.listAutomationExecutions.mockResolvedValue({
      items: [],
      total: 0,
    });
    automationApi.getAutomationOptions.mockResolvedValue({
      content_types: ["TEXT", "PHOTO", "ALBUM", "VIDEO", "DOCUMENT"],
      sources: [],
    });
    automationApi.dryRunAutomation.mockResolvedValue({
      source_message_id: "message-1",
      source_post_key: "source:message",
      content_type: "PHOTO",
      ready: true,
      items: [
        {
          rule_id: "rule-1",
          rule_name: "Telegram photos",
          status: "JOBS_WOULD_BE_CREATED",
          matched: true,
          matched_conditions: { content_type: true },
          warnings: [],
          destinations: [
            {
              social_account_id: "account-1",
              platform: "FACEBOOK",
              account_name: "Page",
              eligible: true,
              reason: null,
              missing_permissions: [],
              caption: "Test post",
              hashtags: [],
              scheduled_at: "2026-12-06T00:00:00Z",
            },
          ],
        },
      ],
    });
    socialApi.listSocialAccounts.mockResolvedValue([]);
    telegramApi.listTelegramMessages.mockResolvedValue([
      {
        id: "message-1",
        message_type: "PHOTO",
        caption: "Test post",
        telegram_message_date: "2026-12-06T00:00:00Z",
      },
    ]);
  });

  it("renders saved rules and exposes the rule builder", async () => {
    const wrapper = mount(AutomationView);
    await flushPromises();

    expect(wrapper.text()).toContain("Telegram photos");
    await wrapper.get(".page-header .primary").trigger("click");
    expect(wrapper.text()).toContain("Rule builder");
    expect(wrapper.text()).toContain("Create rule");
  });

  it("shows a real dry-run response without creating a rule or publishing", async () => {
    const wrapper = mount(AutomationView);
    await flushPromises();
    const testButton = wrapper.findAll("tbody button").find((button) => button.text() === "Test");
    await testButton.trigger("click");
    await flushPromises();

    expect(automationApi.dryRunAutomation).toHaveBeenCalledWith("message-1", "rule-1");
    expect(wrapper.text()).toContain("JOBS_WOULD_BE_CREATED");
    expect(wrapper.text()).toContain("Will create job: Yes");
    expect(automationApi.createAutomationRule).not.toHaveBeenCalled();
  });
});
