import { useEffect, useState } from "react";
import { Link } from "react-router-dom";

import { fee, weeks } from "../format.js";
import { read } from "../server.js";

export default function Courses() {
  const [courses, setCourses] = useState([]);

  useEffect(() => {
    fetch("/app/courses").then(read).then(setCourses);
  }, []);

  return (
    <>
      <h1>Courses</h1>
      <div className="cards">
        {courses.map((course) => (
          <article className="card" key={course.slug}>
            <h2>
              <Link to={`/courses/${course.slug}`}>{course.title}</Link>
            </h2>
            <p>{course.summary}</p>
            <p>
              {weeks(course.weeks)} · {fee(course.fee_paise)}
            </p>
          </article>
        ))}
      </div>
    </>
  );
}
