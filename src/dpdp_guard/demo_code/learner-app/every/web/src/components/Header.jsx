import { useEffect, useState } from "react";
import { NavLink } from "react-router-dom";

export default function Header() {
  const [name, setName] = useState("");

  useEffect(() => {
    fetch("/api/learners/me").then((answer) => (answer.ok ? answer.json().then((me) => setName(me.full_name)) : null));
  }, []);

  return (
    <header>
      <NavLink to="/">Vidya Online Academy</NavLink>
      <nav>
        <NavLink to="/">Courses</NavLink>
        <NavLink to="/my-courses">My courses</NavLink>
        <NavLink to="/my-data">My data</NavLink>
        {name ? <span>{name}</span> : <NavLink to="/sign-in">Sign in</NavLink>}
      </nav>
    </header>
  );
}
