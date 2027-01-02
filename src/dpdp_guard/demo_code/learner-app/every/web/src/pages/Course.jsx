import { useEffect, useState } from "react";
import { useNavigate, useParams } from "react-router-dom";

import { fee, weeks } from "../format.js";
import { asJson, read } from "../server.js";

export default function Course() {
  const { slug } = useParams();
  const go = useNavigate();
  const [course, setCourse] = useState(null);

  useEffect(() => {
    fetch(`/app/courses/${slug}`).then(read).then(setCourse);
  }, [slug]);

  async function enrol() {
    const enrolment = await read(await fetch("/app/enrolments", asJson("POST", { course: slug })));
    if (enrolment?.pay_at) window.location.assign(enrolment.pay_at);
    else if (enrolment) go("/my-courses");
  }

  if (!course) return <p>Loading the course</p>;
  return (
    <>
      <h1>{course.title}</h1>
      <p>{course.summary}</p>
      <p>
        {weeks(course.weeks)} · {fee(course.fee_paise)}
      </p>
      <button onClick={enrol}>Enrol</button>
    </>
  );
}
