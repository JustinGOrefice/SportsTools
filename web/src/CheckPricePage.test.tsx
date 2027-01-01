import { act, fireEvent, screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { checkPrice, priceChecked } from "./fixtures";
import { links } from "./router";
import { AWAY, bodiesSent, headersSent, held, open, Refusal, serve } from "./testing";
import type { BetChanged, PriceCheck, ToLog } from "./types";

const PAGE = "/api/check-price";
const CHECK = "POST /api/check-price";
const LOG = "POST /api/check-price/log";
const HELPLINE = "Bet only what you can afford to lose. Free, confidential help: 1-800-GAMBLER.";
const WORTH = "Worth a stake: Kansas City Chiefs -3 +104 at Fanatics";
const IN_THE_LOG = "This bet is in your log, as bet #7.";
const LOGGED: BetChanged = {
  lines: [{ text: "Logged bet #7: Kansas City Chiefs -3 +104 at Fanatics, $0.96", items: [] }],
};

/** The answer to a check, with `changes` to what the form that logs the bet starts from. */
function checkedWith(changes: Partial<ToLog>): PriceCheck {
  const { to_log: bet } = priceChecked;
  if (bet === null) throw new Error("the fixture has no bet to log");
  return { ...priceChecked, to_log: { ...bet, ...changes } };
}

function box(label: string): HTMLInputElement {
  return screen.getByLabelText<HTMLInputElement>(label);
}

function type(label: string, value: string) {
  fireEvent.change(box(label), { target: { value } });
}

function choose(label: string, option: string) {
  const list = screen.getByRole<HTMLSelectElement>("combobox", { name: label });
  const found = within(list).getByRole<HTMLOptionElement>("option", { name: option });
  fireEvent.change(list, { target: { value: found.value } });
}

/** The labels of the form's boxes, top to bottom. */
function boxes(): string[] {
  const form = screen.getByRole("form", { name: "Check a price" });
  return [...form.querySelectorAll("label")].map((label) => label.textContent);
}

function button(): HTMLButtonElement {
  return screen.getByRole<HTMLButtonElement>("button", { name: /^(Check this price|Checking)/ });
}

/** The body of the last request, as it was sent. */
function lastBody(): unknown {
  const body = bodiesSent().at(-1);
  return typeof body === "string" ? JSON.parse(body) : body;
}

/** The page, with a spread typed in and not checked yet. */
async function typedSpread(answers: Record<string, unknown>): Promise<string[]> {
  const asked = serve({ [PAGE]: checkPrice, ...answers });
  open(links.checkPrice);
  await screen.findByRole("heading", { name: "Check a price" });
  choose("Market", "Spread");
  type("Team", "chiefs");
  type("Line", "-3");
  type("Price", "+104");
  return asked;
}

describe("the check a price page", () => {
  it("opens on Fanatics without reading a price, with the line on betting within your means", async () => {
    const asked = serve({ [PAGE]: checkPrice });

    open(links.checkPrice);

    expect(await screen.findByRole("heading", { name: "Check a price" })).toBeTruthy();
    expect(screen.getByRole<HTMLSelectElement>("combobox", { name: "Book" }).value).toBe("fanatics");
    expect(screen.getByText("Opening this page reads no prices.")).toBeTruthy();
    expect(screen.getByText(HELPLINE)).toBeTruthy();
    const link = screen.getByRole("link", { name: "Check a price" });
    expect(link.getAttribute("aria-current")).toBe("page");
    expect(asked).toEqual([PAGE]);
  });

  it("shows the boxes each market needs, and the most a check in it can cost", async () => {
    const asked = serve({ [PAGE]: checkPrice });
    open(links.checkPrice);
    await screen.findByRole("heading", { name: "Check a price" });
    const always = ["Book", "Sport", "Market"];
    const ending = ["Price", "Day of the game"];

    expect(boxes()).toEqual([...always, "Team", ...ending]);
    expect(button().textContent).toBe("Check this price (at most 1 credit)");

    choose("Market", "Spread");
    expect(boxes()).toEqual([...always, "Team", "Line", ...ending]);
    expect(button().textContent).toBe("Check this price (at most 2 credits)");

    choose("Market", "Total");
    expect(boxes()).toEqual([...always, "Team", "Pick", "Line", ...ending]);

    choose("Market", "Passing yards");
    expect(boxes()).toEqual([...always, "Team", "Player", "Pick", "Line", ...ending]);
    expect(screen.getByText("Such as 24.5. An app's 25+ is over 24.5.")).toBeTruthy();

    choose("Market", "Anytime touchdown");
    expect(boxes()).toEqual([...always, "Team", "Player", "Pick", ...ending]);
    expect(button().textContent).toBe("Check this price (at most 1 credit)");

    choose("Market", "Another player prop");
    const all = ["Market name", "Team", "Player", "Pick", "Line"];
    expect(boxes()).toEqual([...always, ...all, ...ending]);

    // A sport has markets of its own, and choosing either calls nothing.
    choose("Sport", "MLB");
    expect(boxes()).toEqual([...always, "Team", ...ending]);
    expect(asked).toEqual([PAGE]);
  });

  it("checks a price in one press, sends the signs as typed, and keeps what was typed", async () => {
    const asked = await typedSpread({ [CHECK]: priceChecked });

    fireEvent.click(button());

    expect(await screen.findByRole("heading", { name: WORTH })).toBeTruthy();
    expect(screen.getByText("Stake: $0.96, which is 25% of the Kelly amount.")).toBeTruthy();
    expect(screen.getByText("This read used 1 credit of The Odds API.")).toBeTruthy();
    expect(screen.getByText(HELPLINE)).toBeTruthy();
    expect(asked).toEqual([PAGE, CHECK]);
    expect(headersSent().at(-1)).toMatchObject({ "X-SportsTools": "1" });
    expect(lastBody()).toEqual({
      book: "fanatics",
      sport: "americanfootball_nfl",
      market: "spreads",
      game: "chiefs",
      point: "-3",
      odds: "+104",
    });
    const kept = ["Team", "Line", "Price"].map((label) => box(label).value);
    expect(kept).toEqual(["chiefs", "-3", "+104"]);
  });

  it("sends a prop's player, side and day, and the name typed for another prop", async () => {
    serve({ [PAGE]: checkPrice, [CHECK]: priceChecked });
    open(links.checkPrice);
    await screen.findByRole("heading", { name: "Check a price" });
    choose("Book", "DraftKings");
    choose("Market", "Another player prop");
    type("Market name", " player_sacks ");
    type("Team", "chiefs");
    type("Player", "backer");
    choose("Pick", "Over");
    type("Line", "0.5");
    type("Price", "-120");
    type("Day of the game", "2026-12-13");

    fireEvent.click(button());
    await screen.findByRole("heading", { name: WORTH });

    expect(lastBody()).toEqual({
      book: "draftkings",
      sport: "americanfootball_nfl",
      market: "player_sacks",
      game: "chiefs",
      kickoff: "2026-12-13",
      pick: "Over",
      player: "backer",
      point: "0.5",
      odds: "-120",
    });
  });

  it("empties a price and a line that were typed for another market, and keeps the team", async () => {
    await typedSpread({ [CHECK]: priceChecked });

    choose("Market", "Moneyline");
    expect([box("Team").value, box("Price").value]).toEqual(["chiefs", ""]);
    type("Price", "-150");
    fireEvent.click(button());
    await screen.findByRole("heading", { name: WORTH });

    expect(lastBody()).toEqual({
      book: "fanatics",
      sport: "americanfootball_nfl",
      market: "h2h",
      game: "chiefs",
      odds: "-150",
    });
  });

  it("drops the answer once a box changes", async () => {
    await typedSpread({ [CHECK]: priceChecked });
    fireEvent.click(button());
    await screen.findByRole("heading", { name: WORTH });

    type("Line", "-3.5");

    expect(screen.queryByRole("heading", { name: WORTH })).toBeNull();
    expect(screen.queryByRole("button", { name: /^Log this bet/ })).toBeNull();
    expect(screen.queryByText("This read used 1 credit of The Odds API.")).toBeNull();
    expect(screen.getByText(HELPLINE)).toBeTruthy();
  });

  it("does not show an answer to what the boxes said before", async () => {
    const late = held();
    await typedSpread({ [CHECK]: late.answer });
    fireEvent.click(button());
    expect(button().disabled).toBe(true);
    expect(button().textContent).toBe("Checking…");

    type("Price", "-104");
    await act(async () => {
      late.give(priceChecked);
      await late.answer;
    });

    expect(screen.queryByRole("heading", { name: WORTH })).toBeNull();
    expect(button().disabled).toBe(false);
  });

  it("shows the service's own words when it refuses a price, until a box changes", async () => {
    const refusal = new Refusal(409, "Price needs its sign, as the app shows it: +104 or -104");
    await typedSpread({ [CHECK]: refusal });

    fireEvent.click(button());

    expect((await screen.findByRole("alert")).textContent).toBe(refusal.detail);
    type("Price", "-104");
    expect(screen.queryByRole("alert")).toBeNull();
  });

  it("says to try again when the answer is lost, as a check changes nothing", async () => {
    await typedSpread({ [CHECK]: AWAY });

    fireEvent.click(button());

    const said = (await screen.findByRole("alert")).textContent;
    expect(said).toContain("wait a minute and try again");
    expect(said).not.toContain("This may have gone through");
  });

  it("cannot check without a key", async () => {
    serve({ [PAGE]: { ...checkPrice, can_check: false, lines: ["No API key is set."] } });

    open(links.checkPrice);

    expect(await screen.findByText("No API key is set.")).toBeTruthy();
    expect(button().disabled).toBe(true);
  });

  it("shows why a price could not be judged, with no form to log it", async () => {
    const cannot: PriceCheck = {
      answer: {
        text: "Cannot judge: Kansas City Chiefs -3 +104 at Fanatics",
        items: [{ text: "No other book has this market on the game yet.", items: [] }],
      },
      to_log: null,
      notes: [HELPLINE],
    };
    await typedSpread({ [CHECK]: cannot });

    fireEvent.click(button());

    expect(await screen.findByText("No other book has this market on the game yet.")).toBeTruthy();
    expect(screen.queryByRole("button", { name: /^Log this bet/ })).toBeNull();
  });
});

describe("logging a bet whose price was checked", () => {
  const OPEN = /^Log this bet: Kansas City Chiefs -3 at Fanatics/;

  /** The page with its answer, and the addresses asked. `answers` can change afterwards. */
  async function checked(answers: Record<string, unknown>): Promise<string[]> {
    answers[PAGE] = checkPrice;
    answers[CHECK] ??= priceChecked;
    const asked = serve(answers);
    open(links.checkPrice);
    fireEvent.click(await screen.findByRole("button", { name: /^Check this price/ }));
    await screen.findByRole("heading", { name: WORTH });
    return asked;
  }

  it("starts from the price typed and the stake worked out, and sends the bet as it was named", async () => {
    const asked = await checked({ [LOG]: LOGGED });

    fireEvent.click(screen.getByRole("button", { name: OPEN }));
    expect([box("Odds").value, box("Stake").value]).toEqual(["+104", "0.96"]);
    type("Odds", "+102");
    type("Stake", "1");
    fireEvent.click(screen.getByRole("button", { name: "Log it" }));

    expect(await screen.findByText(/^Logged bet #7/)).toBeTruthy();
    expect(asked).toEqual([PAGE, CHECK, LOG]);
    expect(lastBody()).toEqual({ bet: priceChecked.to_log?.takes, odds: 102, stake: 1 });
    // One press cannot become two bets.
    expect(screen.queryByRole("button", { name: OPEN })).toBeNull();
  });

  it("leaves the stake empty when the check gives none", async () => {
    await checked({ [CHECK]: checkedWith({ stake: "" }) });

    fireEvent.click(screen.getByRole("button", { name: OPEN }));

    expect(box("Stake").value).toBe("");
  });

  it("says when the bet is in the log already, in place of the form", async () => {
    await checked({ [CHECK]: checkedWith({ logged: IN_THE_LOG }) });

    expect(screen.getByText(IN_THE_LOG)).toBeTruthy();
    expect(screen.queryByRole("button", { name: OPEN })).toBeNull();
  });

  it("starts a new form with each answer, so a stake typed under the last is not logged", async () => {
    await checked({});
    fireEvent.click(screen.getByRole("button", { name: OPEN }));
    type("Stake", "50");

    fireEvent.click(button());

    fireEvent.click(await screen.findByRole("button", { name: OPEN }));
    expect(box("Stake").value).toBe("0.96");
  });

  it("holds the boxes while the bet is sent, so that a refusal of it is seen", async () => {
    const late = held();
    await checked({ [LOG]: late.answer });
    const heldBoxes = () => box("Price").closest("fieldset")?.disabled;
    expect(heldBoxes()).toBe(false);

    fireEvent.click(screen.getByRole("button", { name: OPEN }));
    fireEvent.click(screen.getByRole("button", { name: "Log it" }));
    expect(heldBoxes()).toBe(true);
    await act(async () => {
      late.give(new Refusal(422, "The bet needs its stake."));
      await late.answer;
    });

    expect((await screen.findByRole("alert")).textContent).toBe("The bet needs its stake.");
    expect(heldBoxes()).toBe(false);
  });

  it("keeps saying that an answer was lost once the form has gone", async () => {
    await checked({ [LOG]: AWAY });
    fireEvent.click(screen.getByRole("button", { name: OPEN }));
    fireEvent.click(screen.getByRole("button", { name: "Log it" }));
    await screen.findByRole("alert");

    type("Price", "+110");

    const said = await screen.findByRole("alert");
    expect(said.textContent).toContain("Kansas City Chiefs -3 at Fanatics");
    expect(said.textContent).toContain("This may have gone through. Look before you try again.");
    expect(within(said).getByRole("link", { name: "Bets page" })).toBeTruthy();
  });

  it("lets go of a lost answer once a check finds the bet in the log", async () => {
    const answers: Record<string, unknown> = { [LOG]: AWAY };
    await checked(answers);
    fireEvent.click(screen.getByRole("button", { name: OPEN }));
    fireEvent.click(screen.getByRole("button", { name: "Log it" }));
    await screen.findByRole("alert");

    answers[CHECK] = checkedWith({ logged: IN_THE_LOG });
    fireEvent.click(button());

    expect(await screen.findByText(IN_THE_LOG)).toBeTruthy();
    await waitFor(() => {
      expect(screen.queryByRole("alert")).toBeNull();
    });
  });
});
