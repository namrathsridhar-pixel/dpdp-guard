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
      employee_code: form.get("employee_code"),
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
        We use your name, employee code, official email address and mobile number to create your learner account, enrol you
        in courses and send course updates. See our <a href="https://academy.example/privacy.html">privacy notice</a>.
      </p>
      {wrong && <p role="alert">{wrong}</p>}
      <form onSubmit={send}>
        <label>
          Full name
          <input name="full_name" autoComplete="name" required />
        </label>
        <label>
          Employee code
          <input name="employee_code" required />
        </label>
        <label>
          Official email
          <input name="email" type="email" autoComplete="email" required />
        </label>
        <label>
          Mobile number
          <input name="mobile" type="tel" autoComplete="tel" required />
        </label>
        <label>
          <input name="recommendations" type="checkbox" /> Send me optional course recommendations by email
        </label>
        <button>Register</button>
      </form>
    </>
  );
}
