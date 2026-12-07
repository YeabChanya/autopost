import { flushPromises, mount } from "@vue/test-utils";
import { beforeEach, describe, expect, it, vi } from "vitest";
import PublishingJobsView from "./PublishingJobsView.vue";

const publishingApi = vi.hoisted(() => ({
  approveTikTokPublishing: vi.fn(),
  cancelPublishingJob: vi.fn(),
  getPublishingJob: vi.fn(),
  getTikTokPublishingOptions: vi.fn(),
  listPublishingJobs: vi.fn(),
  retryPublishingJob: vi.fn(),
}));

vi.mock("@/services/publishing", () => publishingApi);

describe("PublishingJobsView", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    publishingApi.listPublishingJobs.mockResolvedValue({
      items: [
        {
          id: "job-1",
          platform: "TIKTOK",
          account_name: "Creator",
          content_type: "VIDEO",
          caption: "A video",
          status: "AWAITING_APPROVAL",
          created_at: "2026-12-06T00:00:00Z",
          scheduled_at: "2026-12-06T00:00:00Z",
          attempt_count: 0,
          retry_count: 0,
          source_post_key: "source:message",
        },
      ],
      total: 1,
    });
    publishingApi.getTikTokPublishingOptions.mockResolvedValue({
      privacy_level_options: ["SELF_ONLY", "PUBLIC_TO_EVERYONE"],
      max_video_post_duration_sec: 60,
    });
  });

  it("shows TikTok approval and confirms consent before queueing", async () => {
    const wrapper = mount(PublishingJobsView);
    await flushPromises();

    expect(wrapper.text()).toContain("AWAITING APPROVAL");
    const reviewButton = wrapper
      .findAll("button")
      .find((button) => button.text() === "Review TikTok post");
    await reviewButton.trigger("click");
    await flushPromises();

    expect(wrapper.text()).toContain("Approve TikTok post");
    expect(publishingApi.getTikTokPublishingOptions).toHaveBeenCalledWith(
      "job-1",
    );
    expect(publishingApi.approveTikTokPublishing).not.toHaveBeenCalled();

    await wrapper.get(".consent input").setValue(true);
    await wrapper.get(".approval-dialog form").trigger("submit");
    await flushPromises();

    expect(publishingApi.approveTikTokPublishing).toHaveBeenCalledWith(
      "job-1",
      expect.objectContaining({
        privacy_level: "SELF_ONLY",
        user_consented: true,
      }),
    );
  });

  it("discloses uncertain outcomes without exposing a retry action", async () => {
    publishingApi.listPublishingJobs.mockResolvedValue({
      items: [
        {
          id: "job-2",
          platform: "FACEBOOK",
          account_name: "Page",
          content_type: "PHOTO",
          caption: "",
          status: "UNKNOWN",
          created_at: "2026-12-06T00:00:00Z",
          scheduled_at: "2026-12-06T00:00:00Z",
          attempt_count: 1,
          retry_count: 0,
          source_post_key: "source:message",
        },
      ],
      total: 1,
    });
    const wrapper = mount(PublishingJobsView);
    await flushPromises();

    expect(wrapper.text()).toContain("outcome is uncertain");
    expect(wrapper.findAll("button").map((button) => button.text())).not.toContain(
      "Retry",
    );
  });
});
