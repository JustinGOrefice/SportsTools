import { fireEvent, screen, waitFor } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import { notLoggedIn, notLoggedInOnServer, overview, settings, settingsOnNetwork } from "./fixtures";
import { bodiesSent, headersSent, open, Refusal, serve } from "./testing";

const WRONG = "That is not the password set for this service.";
const LOGGED_IN = "Logged in on this device until Sat Jan 16 2027, 12:00 PM UTC. A login lasts 30 days.";

/** Type a password and press Log in. */
function logIn(password: string) {
  fireEvent.change(screen.getByLabelText("Password"), { target: { value: password } });
  fireEvent.click(screen.getByRole("button", { name: "Log in" }));
}

describe("the login page", () => {
  it.each([
    ["on a network", notLoggedIn],
    ["on a server", notLoggedInOnServer],
  ])("shows when a service %s asks for the password, in its words", async (_, said) => {
    serve({ "/api/overview": new Refusal(401, said) });

    open("");

    expect(await screen.findByRole("heading", { name: "Log in" })).toBeTruthy();
    expect(screen.getByText(/so it asks for a password/).textContent).toBe(
      said.replaceAll("`", ""),
    );
    // Nothing else of the app is offered until the password is given.
    expect(screen.queryByRole("navigation")).toBeNull();
    expect(screen.getByText(/1-800-GAMBLER/)).toBeTruthy();
    const field = screen.getByLabelText("Password");
    expect(field.getAttribute("type")).toBe("password");
    expect(field.getAttribute("autocomplete")).toBe("current-password");
    expect(screen.getByRole("button", { name: "Log in" }).hasAttribute("disabled")).toBe(true);
  });

  it("sends the password once, as the app, and then shows the page asked for", async () => {
    serve({ "/api/overview": new Refusal(401, notLoggedIn) });
    open("");
    await screen.findByRole("heading", { name: "Log in" });
    const asked = serve({ "/api/overview": overview, "POST /api/login": { text: LOGGED_IN } });

    logIn("made-up horse battery staple");

    expect(await screen.findByRole("link", { name: /Synthetic League/ })).toBeTruthy();
    expect(asked).toEqual(["POST /api/login", "/api/overview"]);
    expect(bodiesSent()[0]).toBe(JSON.stringify({ password: "made-up horse battery staple" }));
    expect(headersSent()[0]).toMatchObject({ "X-SportsTools": "1" });
    expect(screen.queryByRole("heading", { name: "Log in" })).toBeNull();
    expect(screen.getByRole("navigation")).toBeTruthy();
  });

  it("says so when the password is wrong, and stays", async () => {
    serve({
      "/api/overview": new Refusal(401, notLoggedIn),
      "POST /api/login": new Refusal(401, WRONG),
    });
    open("");
    await screen.findByRole("heading", { name: "Log in" });

    logIn("not the made-up password");

    expect((await screen.findByRole("alert")).textContent).toBe(WRONG);
    expect(screen.getByRole("heading", { name: "Log in" })).toBeTruthy();
    // The page still says why it asks, not what went wrong.
    expect(screen.getByText(/so it asks for a password/)).toBeTruthy();
  });

  it("says what to do when the service stops answering before the password is sent", async () => {
    serve({ "/api/overview": new Refusal(401, notLoggedInOnServer) });
    open("");
    await screen.findByRole("heading", { name: "Log in" });
    // What Caddy answers while the service starts again after an update.
    vi.spyOn(globalThis, "fetch").mockResolvedValue(new Response("", { status: 502 }));

    logIn("made-up horse battery staple");

    expect((await screen.findByRole("alert")).textContent).toContain("wait a minute and try again");
    expect(screen.getByRole("heading", { name: "Log in" })).toBeTruthy();
  });

  it("says how long to wait after too many wrong passwords", async () => {
    const wait = "Too many wrong passwords in a row. Try again in 64 seconds.";
    serve({
      "/api/overview": new Refusal(401, notLoggedIn),
      "POST /api/login": new Refusal(429, wait),
    });
    open("");
    await screen.findByRole("heading", { name: "Log in" });

    logIn("made-up horse battery staple");

    expect((await screen.findByRole("alert")).textContent).toBe(wait);
  });
});

describe("the login on the settings page", () => {
  it("says no password is asked for on this computer, with nothing to log out of", async () => {
    serve({ "/api/settings": settings });

    open("#/settings");

    expect(await screen.findByText(settings.login)).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Log out" })).toBeNull();
  });

  it.each([
    ["done", "Logged out on this device."],
    [
      "not deleted",
      "Logged out on this device. The service could not delete this login from its file, though. If someone else may have a copy, set a new password with `sportstools password`.",
    ],
  ])("says until when this device is logged in, and then how logging out went: %s", async (_, loggedOut) => {
    const asked = serve({
      "/api/settings": settingsOnNetwork,
      "POST /api/logout": { text: loggedOut },
    });
    open("#/settings");
    expect(await screen.findByText(LOGGED_IN)).toBeTruthy();

    fireEvent.click(screen.getByRole("button", { name: "Log out" }));

    expect(await screen.findByRole("heading", { name: "Log in" })).toBeTruthy();
    // Every word of the answer is on the page that takes this one's place.
    expect(screen.getByText(/^Logged out/).textContent).toBe(loggedOut.replaceAll("`", ""));
    expect(asked).toEqual(["/api/settings", "POST /api/logout"]);
    expect(headersSent()[1]).toMatchObject({ "X-SportsTools": "1" });
  });

  it("says why when logging out fails, and stays", async () => {
    serve({
      "/api/settings": settingsOnNetwork,
      "POST /api/logout": new Refusal(502, "Made-up failure."),
    });
    open("#/settings");
    await screen.findByText(LOGGED_IN);

    fireEvent.click(screen.getByRole("button", { name: "Log out" }));

    await waitFor(() => {
      expect(screen.getByRole("alert").textContent).toBe("Made-up failure.");
    });
    expect(screen.getByRole("button", { name: "Log out" })).toBeTruthy();
  });
});
