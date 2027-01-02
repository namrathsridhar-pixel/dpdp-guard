import { useEffect, useState } from "react";

import ConsentChoices from "../components/ConsentChoices.jsx";
import { asJson, read } from "../server.js";

export default function MyData() {
  const [mine, setMine] = useState(null);
  const [said, setSaid] = useState("");

  useEffect(() => {
    fetch("/app/me/data").then(read).then(setMine);
  }, []);

  async function save(event) {
    event.preventDefault();
    await read(await fetch("/app/me", asJson("PATCH", Object.fromEntries(new FormData(event.target)))));
    setSaid("Saved.");
  }

  async function erase() {
    if (!window.confirm("Delete your account and your data? This cannot be undone.")) return;
    await read(await fetch("/app/me", { method: "DELETE", credentials: "same-origin" }));
    window.location.assign("/");
  }

  async function complain(event) {
    event.preventDefault();
    const answer = await read(await fetch("/app/grievances", asJson("POST", Object.fromEntries(new FormData(event.target)))));
    if (answer) setSaid(`We answer by ${answer.answer_by}.`);
  }

  if (!mine) return <p>Loading your data</p>;
  return (
    <>
      <h1>My data</h1>
      {said && <p role="status">{said}</p>}
      <form onSubmit={save}>
        <label>
          Full name
          <input name="full_name" defaultValue={mine.full_name} required />
        </label>
        <button>Save</button>
      </form>
      <ConsentChoices />
      <h2>Complain</h2>
      <form onSubmit={complain}>
        <label>
          What went wrong?
          <textarea name="text" required />
        </label>
        <button>Send</button>
      </form>
      <h2>Delete my account</h2>
      <button onClick={erase}>Delete my account and my data</button>
    </>
  );
}
