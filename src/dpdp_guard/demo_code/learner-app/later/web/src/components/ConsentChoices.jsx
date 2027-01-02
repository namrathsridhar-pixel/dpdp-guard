import { useEffect, useState } from "react";

import { asJson, read } from "../server.js";

const WORDS = {
  course_updates: "Tell me about changes in my courses",
  recommendations: "Optional course recommendations by email",
};

// What the learner agreed to. The Learner API keeps the record.
export default function ConsentChoices() {
  const [given, setGiven] = useState([]);

  const load = () => fetch("/api/consents").then(read).then((rows) => setGiven((rows || []).map((row) => row.purpose)));
  useEffect(() => {
    load();
  }, []);

  async function change(purpose, yes) {
    if (yes) await read(await fetch("/api/consents", asJson("POST", { purpose })));
    else await read(await fetch("/api/consents/withdraw", asJson("POST", { purpose })));
    await load();
  }

  return (
    <fieldset>
      <legend>What we may send you</legend>
      {Object.entries(WORDS).map(([purpose, words]) => (
        <label key={purpose}>
          <input
            type="checkbox"
            checked={given.includes(purpose)}
            onChange={(event) => change(purpose, event.target.checked)}
          />
          {words}
        </label>
      ))}
    </fieldset>
  );
}
