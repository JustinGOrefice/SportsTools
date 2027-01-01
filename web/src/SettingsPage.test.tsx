import { act, fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import { ANSWER_LOST, ApiError } from "./api";
import { pushKey, settings, settingsWithPush, settingsWithServices } from "./fixtures";
import { useInstall } from "./install";
import { pushState, sendTest, turnOff, turnOn } from "./push";
import { BLOCKED, NOT_ALLOWED, ON, SettingsPage, UNSUPPORTED } from "./SettingsPage";
import { held, serve } from "./testing";
import type { Notifications, NotificationsChanged } from "./types";

// The browser's part is played here. install.test.ts and push.test.ts cover the real thing.
vi.mock("./install", () => ({ useInstall: vi.fn() }));
vi.mock("./push", () => ({
  pushState: vi.fn(),
  turnOn: vi.fn(),
  turnOff: vi.fn(),
  sendTest: vi.fn(),
}));

/** A browser in some state. One that `offers` installs is Chrome, Edge or Android's. */
function browser(state: {
  canInstall: boolean;
  installed: boolean;
  offers?: boolean;
  offered?: boolean;
}) {
  const install = vi.fn(() => Promise.resolve());
  vi.mocked(useInstall).mockReturnValue({ offers: true, offered: false, ...state, install });
  return install;
}

describe("installing from the settings page", () => {
  it("offers a button when the browser can install the app", async () => {
    const install = browser({ canInstall: true, installed: false });
    serve({ "/api/settings": settings });

    render(<SettingsPage />);

    fireEvent.click(screen.getByRole("button", { name: "Install on this device" }));
    expect(install).toHaveBeenCalledTimes(1);
    expect(screen.queryByText(/Add to Home Screen/)).toBeNull();
    expect(await screen.findByText("test_manager")).toBeTruthy();
  });

  it("says so when the app is installed", async () => {
    browser({ canInstall: false, installed: true });
    serve({ "/api/settings": settings });

    render(<SettingsPage />);

    expect(screen.getByText("Installed on this device.")).toBeTruthy();
    expect(screen.queryByRole("button")).toBeNull();
    expect(await screen.findByText("test_manager")).toBeTruthy();
  });

  it("says why there is no button when the browser has not offered to install", async () => {
    browser({ canInstall: false, installed: false, offers: true });
    serve({ "/api/settings": settings });

    render(<SettingsPage />);

    expect(screen.queryByRole("button")).toBeNull();
    expect(screen.getByText(/^This browser has not offered to install the app/).textContent).toContain(
      "It does not once the app is installed on this device, so look for SportsTools among your apps.",
    );
    // The steps follow, with the browser's own ways to install.
    expect(screen.getByText(/install icon at the right of the address bar/).textContent).toContain(
      "install entry in its menu under Cast, save, and share. Edge has one in its menu under Apps.",
    );
    expect(screen.queryByText("To put the app on a home screen:")).toBeNull();
    expect(await screen.findByText("test_manager")).toBeTruthy();
  });

  it("does not claim there was no offer after the prompt was turned down", async () => {
    // The button was pressed and the prompt cancelled: the offer is spent, nothing installed.
    browser({ canInstall: false, installed: false, offers: true, offered: true });
    serve({ "/api/settings": settings });

    render(<SettingsPage />);

    expect(screen.getByText("To put the app on a home screen:")).toBeTruthy();
    expect(screen.queryByText(/has not offered/)).toBeNull();
    expect(screen.getByText(/install icon at the right of the address bar/)).toBeTruthy();
    expect(await screen.findByText("test_manager")).toBeTruthy();
  });

  it("gives the steps even when the service cannot be reached", async () => {
    // Safari, say: it makes no offer, so there is no reason to give for the missing button.
    browser({ canInstall: false, installed: false, offers: false });
    vi.spyOn(globalThis, "fetch").mockRejectedValue(new TypeError("Failed to fetch"));

    render(<SettingsPage />);

    expect(screen.getByText("To put the app on a home screen:")).toBeTruthy();
    expect(screen.getByText(/tap Share, then Add to Home Screen/)).toBeTruthy();
    expect(screen.queryByText(/has not offered/)).toBeNull();
    expect((await screen.findByRole("alert")).textContent).toContain("cannot be reached");
  });
});

/** The notifications as the service says they stand once `devices` have them on. */
function standing(devices: number): Notifications {
  return {
    ...settingsWithPush.notifications,
    text: `While \`sportstools alerts --watch\` runs, the lineup alerts are sent. ${String(devices)} device(s) have them on.`,
    devices,
  };
}

function answer(text: string, devices: number, on = true): NotificationsChanged {
  return { text, on, notifications: standing(devices) };
}

/** Open the settings of a service with a key, on a device that stands as `state` says. */
async function settingsOn(state: Awaited<ReturnType<typeof pushState>>) {
  browser({ canInstall: false, installed: true });
  vi.mocked(pushState).mockResolvedValue(state);
  serve({ "/api/settings": settingsWithPush });
  render(<SettingsPage />);
  await screen.findByText(/No device has them on\./);
}

/** Press the button that turns them on, and lose the answer. */
async function loseTurnOn() {
  const lost = new ApiError(502, "This may have gone through.", null, null, performance.now());
  vi.mocked(turnOn).mockImplementation(() => {
    window.dispatchEvent(new CustomEvent(ANSWER_LOST, { detail: lost.lostAt }));
    return Promise.reject(lost);
  });
  fireEvent.click(await screen.findByRole("button", { name: "Turn on notifications on this device" }));
  expect((await screen.findByRole("alert")).textContent).toBe(lost.message);
}

describe("notifications on the settings page", () => {
  it("gives the service's reason when it has no key, and no button", async () => {
    browser({ canInstall: false, installed: true });
    serve({ "/api/settings": settings });

    render(<SettingsPage />);

    const reason = await screen.findByText(/has no key to sign notifications with/);
    expect(reason.querySelector("code")?.textContent).toBe("sportstools push-key");
    expect(screen.queryByRole("button")).toBeNull();
    expect(pushState).not.toHaveBeenCalled();
  });

  it("says when the browser cannot get notifications", async () => {
    await settingsOn("unsupported");

    expect(await screen.findByText(UNSUPPORTED)).toBeTruthy();
    expect(screen.queryByRole("button")).toBeNull();
    expect(pushState).toHaveBeenCalledWith(pushKey);
  });

  it("says when notifications are blocked", async () => {
    await settingsOn("blocked");

    expect(await screen.findByText(BLOCKED)).toBeTruthy();
    expect(screen.queryByRole("button")).toBeNull();
  });

  it("treats a browser that cannot say where it stands as off", async () => {
    browser({ canInstall: false, installed: true });
    vi.mocked(pushState).mockRejectedValue(new Error("no worker"));
    serve({ "/api/settings": settingsWithPush });

    render(<SettingsPage />);

    expect(await screen.findByRole("button", { name: "Turn on notifications on this device" })).toBeTruthy();
  });

  it("turns them on and shows what the service says", async () => {
    await settingsOn("off");
    vi.mocked(turnOn).mockResolvedValue({
      state: "on",
      changed: answer("Notifications are on for this device. Send a test to see one.", 1),
    });

    fireEvent.click(await screen.findByRole("button", { name: "Turn on notifications on this device" }));

    expect((await screen.findByRole("status")).textContent).toBe(
      "Notifications are on for this device. Send a test to see one.",
    );
    expect(turnOn).toHaveBeenCalledWith(pushKey);
    expect(screen.getByText(/1 device\(s\) have them on/)).toBeTruthy();
    expect(screen.getByRole("button", { name: "Send a test" })).toBeTruthy();
    expect(screen.getByRole("button", { name: "Turn off" })).toBeTruthy();
    // The service's words stand in for the page's own.
    expect(screen.queryByText(ON)).toBeNull();
  });

  it("shows the button busy while turning on", async () => {
    await settingsOn("off");
    vi.mocked(turnOn).mockReturnValue(new Promise(() => undefined));

    fireEvent.click(await screen.findByRole("button", { name: "Turn on notifications on this device" }));

    const button = await screen.findByRole("button", { name: "Turning on…" });
    expect(button.getAttribute("aria-busy")).toBe("true");
    expect((button as HTMLButtonElement).disabled).toBe(true);
  });

  it("says so when the browser was not allowed to show them", async () => {
    await settingsOn("off");
    vi.mocked(turnOn).mockResolvedValue({ state: "off", changed: null });

    fireEvent.click(await screen.findByRole("button", { name: "Turn on notifications on this device" }));

    expect((await screen.findByRole("status")).textContent).toBe(NOT_ALLOWED);
    expect(screen.getByRole("button", { name: "Turn on notifications on this device" })).toBeTruthy();
  });

  it("says they are blocked when the person says no", async () => {
    await settingsOn("off");
    vi.mocked(turnOn).mockResolvedValue({ state: "blocked", changed: null });

    fireEvent.click(await screen.findByRole("button", { name: "Turn on notifications on this device" }));

    expect(await screen.findByText(BLOCKED)).toBeTruthy();
    expect(screen.queryByRole("status")).toBeNull();
    expect(screen.queryByRole("button")).toBeNull();
  });

  it("shows why they could not be turned on", async () => {
    await settingsOn("off");
    vi.mocked(turnOn).mockRejectedValue(
      new ApiError(422, "This browser's push service is not one the app sends to: those of Chrome, Firefox, Safari and Edge."),
    );

    fireEvent.click(await screen.findByRole("button", { name: "Turn on notifications on this device" }));

    expect((await screen.findByRole("alert")).textContent).toContain("is not one the app sends to");
    expect(screen.getByRole("button", { name: "Turn on notifications on this device" })).toBeTruthy();
  });

  it("asks again where this device stands after an answer was lost", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    try {
      await settingsOn("off");
      await loseTurnOn();

      // The service has it after all.
      vi.mocked(pushState).mockResolvedValue("on");
      serve({ "/api/settings": { ...settingsWithPush, notifications: standing(1) } });
      await act(() => vi.advanceTimersByTimeAsync(5000));

      expect(await screen.findByRole("button", { name: "Turn off" })).toBeTruthy();
      expect(screen.getByText(/1 device\(s\) have them on/)).toBeTruthy();
      expect(screen.queryByRole("button", { name: "Turn on notifications on this device" })).toBeNull();
    } finally {
      vi.useRealTimers();
    }
  });

  it("keeps what a button said when settings asked for before that come in after it", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    try {
      await settingsOn("off");
      await loseTurnOn();
      const slow = held();
      serve({ "/api/settings": slow.answer });
      await act(() => vi.advanceTimersByTimeAsync(5000));

      // While the settings are read again, a second try goes through.
      vi.mocked(turnOn).mockResolvedValue({
        state: "on",
        changed: answer(ON, 1),
      });
      fireEvent.click(screen.getByRole("button", { name: "Turn on notifications on this device" }));
      expect(await screen.findByText(/1 device\(s\) have them on/)).toBeTruthy();
      slow.give({ ...settingsWithPush, notifications: standing(0) });
      await act(() => vi.advanceTimersByTimeAsync(100));

      expect(screen.getByText(/1 device\(s\) have them on/)).toBeTruthy();
      expect(screen.getByRole("button", { name: "Turn off" })).toBeTruthy();

      // Settings asked for after it are newer.
      serve({ "/api/settings": { ...settingsWithPush, notifications: standing(2) } });
      await act(() => vi.advanceTimersByTimeAsync(5000));
      expect(screen.getByText(/2 device\(s\) have them on/)).toBeTruthy();
    } finally {
      vi.useRealTimers();
    }
  });

  it("says something went wrong when the browser fails without a message", async () => {
    await settingsOn("off");
    vi.mocked(turnOn).mockRejectedValue("refused");

    fireEvent.click(await screen.findByRole("button", { name: "Turn on notifications on this device" }));

    expect((await screen.findByRole("alert")).textContent).toBe("Something went wrong.");
  });

  it("sends a test and says what came of it", async () => {
    await settingsOn("on");
    vi.mocked(sendTest).mockResolvedValue(answer("Sent to 1 device.", 1));

    expect(await screen.findByText(ON)).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Send a test" }));

    expect((await screen.findByRole("status")).textContent).toBe("Sent to 1 device.");
    expect(sendTest).toHaveBeenCalledTimes(1);
    expect(screen.getByRole("button", { name: "Send a test" })).toBeTruthy();
    expect(screen.queryByText(ON)).toBeNull();
  });

  it("offers to turn them on again when a test finds that they had ended", async () => {
    await settingsOn("on");
    vi.mocked(sendTest).mockResolvedValue(
      answer("Not sent: this device's push service said that its notifications have ended.", 0, false),
    );

    fireEvent.click(await screen.findByRole("button", { name: "Send a test" }));

    // In the service's words, both of the test and of the devices left.
    expect((await screen.findByRole("status")).textContent).toBe(
      "Not sent: this device's push service said that its notifications have ended.",
    );
    expect(screen.getByText(/0 device\(s\) have them on/)).toBeTruthy();
    expect(screen.getByRole("button", { name: "Turn on notifications on this device" })).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Send a test" })).toBeNull();
    expect(screen.queryByText(ON)).toBeNull();
  });

  it("offers to turn them on again when the service does not have this device", async () => {
    await settingsOn("on");
    vi.mocked(sendTest).mockRejectedValue(
      new ApiError(409, "This device does not have notifications turned on here. Turn them on first."),
    );

    fireEvent.click(await screen.findByRole("button", { name: "Send a test" }));

    expect((await screen.findByRole("alert")).textContent).toContain("Turn them on first.");
    expect(screen.getByRole("button", { name: "Turn on notifications on this device" })).toBeTruthy();
  });

  it("keeps them on when a test cannot be sent for another reason", async () => {
    await settingsOn("on");
    vi.mocked(sendTest).mockRejectedValue(new ApiError(0, "The service cannot be reached."));

    fireEvent.click(await screen.findByRole("button", { name: "Send a test" }));

    expect((await screen.findByRole("alert")).textContent).toBe("The service cannot be reached.");
    expect(screen.getByRole("button", { name: "Send a test" })).toBeTruthy();
    expect(screen.queryByText(ON)).toBeNull();
  });

  it("turns them off", async () => {
    await settingsOn("on");
    vi.mocked(turnOff).mockResolvedValue(answer("Notifications are off for this device.", 0, false));

    fireEvent.click(await screen.findByRole("button", { name: "Turn off" }));

    expect((await screen.findByRole("status")).textContent).toBe("Notifications are off for this device.");
    expect(screen.getByRole("button", { name: "Turn on notifications on this device" })).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Send a test" })).toBeNull();
  });
});

describe("the backups and watches on the settings page", () => {
  it("shows what each last did in the service's words, in its order", async () => {
    browser({ canInstall: false, installed: true });
    serve({ "/api/settings": settingsWithServices });

    render(<SettingsPage />);

    expect(await screen.findByRole("heading", { name: "Backups and watches" })).toBeTruthy();
    const cards = screen.getAllByRole("listitem");
    expect(cards.map((card) => card.textContent)).toEqual(
      settingsWithServices.services.map(({ name, text }) => name + text.replaceAll("`", "")),
    );
    // The command to run is shown as code, as elsewhere.
    expect(screen.getByText("docker compose logs alerts-watch").tagName).toBe("CODE");
  });

  it("marks one that needs a look at its edge and in bold, and no other", async () => {
    browser({ canInstall: false, installed: true });
    serve({ "/api/settings": settingsWithServices });

    render(<SettingsPage />);

    const flagged = await screen.findByText(/seems to have stopped/);
    expect(flagged.tagName).toBe("STRONG");
    expect(flagged.closest("li")?.className).toBe("card alert");
    const fine = screen.getByText(/^The last backup was made/);
    expect(fine.closest("strong")).toBeNull();
    expect(fine.closest("li")?.className).toBe("card");
  });

  it("says nothing of them where none has a record", async () => {
    browser({ canInstall: false, installed: true });
    serve({ "/api/settings": settings });

    render(<SettingsPage />);

    expect(await screen.findByText("test_manager")).toBeTruthy();
    expect(screen.queryByRole("heading", { name: "Backups and watches" })).toBeNull();
    expect(screen.queryByRole("listitem")).toBeNull();
  });
});
