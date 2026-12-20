import { useState } from "react";
import type { SubmitEvent } from "react";

import { paths, post } from "./api";
import { Prose } from "./components";
import type { LoginResult } from "./types";

type Trying = { status: "idle" } | { status: "checking" } | { status: "error"; message: string };

/**
 * The page a device without a session gets when the service asks for its password. The
 * password goes to the service once, over https, and is not kept here.
 */
export function LoginPage({ text, onLoggedIn }: { text: string; onLoggedIn: () => void }) {
  const [password, setPassword] = useState("");
  const [trying, setTrying] = useState<Trying>({ status: "idle" });

  function submit(event: SubmitEvent<HTMLFormElement>) {
    event.preventDefault();
    if (password === "") return;
    setTrying({ status: "checking" });
    post<LoginResult>(paths.login, { password }).then(onLoggedIn, (error: unknown) => {
      const message = error instanceof Error ? error.message : "Something went wrong.";
      setTrying({ status: "error", message });
    });
  }

  const checking = trying.status === "checking";
  return (
    <main>
      <h1>Log in</h1>
      {text !== "" && (
        <p>
          <Prose text={text} />
        </p>
      )}
      <form className="login" onSubmit={submit}>
        <label htmlFor="password">Password</label>{" "}
        <input
          id="password"
          name="password"
          type="password"
          autoComplete="current-password"
          value={password}
          onChange={(event) => {
            setPassword(event.target.value);
          }}
        />{" "}
        <button type="submit" disabled={checking || password === ""} aria-busy={checking}>
          {checking ? "Logging in…" : "Log in"}
        </button>
        {trying.status === "error" && (
          <p className="error" role="alert">
            <Prose text={trying.message} />
          </p>
        )}
      </form>
    </main>
  );
}
