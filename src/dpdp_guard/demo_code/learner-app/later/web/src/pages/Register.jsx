import { useState } from "react";
import { useNavigate } from "react-router-dom";

import { asJson, read } from "../server.js";

export default function Register() {
  const go = useNavigate();
  const [wrong, setWrong] = useState("");

  async function send(event) {
    event.preventDefault();
    const form = new FormData(event.target);
    const learner = {
      full_name: form.get("full_name"),
      email: form.get("email"),
      mobile: form.get("mobile"),
    };
    try {
      await read(await fetch("/app/learners", asJson("POST", learner)));
      if (form.get("recommendations")) {
        await read(await fetch("/api/consents", asJson("POST", { purpose: "recommendations" })));
      }
      go("/my-courses");
    } catch (problem) {
      setWrong(problem.message);
    }
  }

  return (
    <>
      <h1>Create your learner account</h1>
      <p>
        We use your name, e-mail and mobile number to enrol you in courses and to send you your certificate. Read our{" "}
        <a href="https://academy.example/privacy.html">privacy notice</a>.
      </p>
      {wrong && <p role="alert">{wrong}</p>}
      <form onSubmit={send}>
        <label>
          Full name
          <input name="full_name" autoComplete="name" required />
        </label>
        <label>
          E-mail
          <input name="email" type="email" autoComplete="email" required />
        </label>
        <label>
          Mobile number
          <input name="mobile" type="tel" autoComplete="tel" required />
        </label>
        <label>
          <input name="recommendations" type="checkbox" /> Tell me about new courses
        </label>
        <button>Create account</button>
      </form>
    </>
  );
}
