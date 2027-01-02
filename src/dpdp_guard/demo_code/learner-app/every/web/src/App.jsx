import { Route, Routes } from "react-router-dom";

import Header from "./components/Header.jsx";
import Course from "./pages/Course.jsx";
import Courses from "./pages/Courses.jsx";
import MyCourses from "./pages/MyCourses.jsx";
import MyData from "./pages/MyData.jsx";
import Register from "./pages/Register.jsx";
import SignIn from "./pages/SignIn.jsx";

export default function App() {
  return (
    <>
      <Header />
      <main>
        <Routes>
          <Route path="/" element={<Courses />} />
          <Route path="/courses/:slug" element={<Course />} />
          <Route path="/register" element={<Register />} />
          <Route path="/sign-in" element={<SignIn />} />
          <Route path="/my-courses" element={<MyCourses />} />
          <Route path="/my-data" element={<MyData />} />
        </Routes>
      </main>
    </>
  );
}
