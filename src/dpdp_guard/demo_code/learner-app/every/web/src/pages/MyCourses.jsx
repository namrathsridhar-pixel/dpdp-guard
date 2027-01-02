import { useEffect, useState } from "react";

import { read } from "../server.js";

export default function MyCourses() {
  const [mine, setMine] = useState([]);

  useEffect(() => {
    fetch("/app/enrolments").then(read).then((rows) => setMine(rows || []));
  }, []);

  return (
    <>
      <h1>My courses</h1>
      {mine.length === 0 && <p>You are not in a course yet.</p>}
      <ul>
        {mine.map((row) => (
          <li key={row.id}>
            {row.course} · {row.state}
            {row.certificate && <a href={`/app/certificates/${row.certificate}`}>Certificate</a>}
          </li>
        ))}
      </ul>
    </>
  );
}
