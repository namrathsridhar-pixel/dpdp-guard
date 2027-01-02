import { useState } from "react";
import { useNavigate } from "react-router-dom";

import { asJson, read } from "../server.js";

export default function SignIn() {
  const go = useNavigate();
  const [sent, setSent] = useState(false);

  async function ask(event) {
    event.preventDefault();
    const { email } = Object.fromEntries(new FormData(event.target));
    await read(await fetch("/api/sign-in", asJson("POST", { email })));
    setSent(true);
  }

  async function enter(event) {
    event.preventDefault();
    const { code } = Object.fromEntries(new FormData(event.target));
    if (await read(await fetch("/api/sign-in/code", asJson("POST", { code })))) go("/my-courses");
  }

  return (
    <>
      <h1>Sign in</h1>
      {sent ? (
        <form key="code" onSubmit={enter}>
          <label>
            The code from our e-mail
            <input name="code" inputMode="numeric" autoComplete="one-time-code" required />
          </label>
          <button>Sign in</button>
        </form>
      ) : (
        <form key="email" onSubmit={ask}>
          <label>
            E-mail
            <input name="email" type="email" autoComplete="email" required />
          </label>
          <button>Send me a code</button>
        </form>
      )}
    </>
  );
}
