// The frame of every screen: the menu, the name field, and which screen each address shows (U-1, UT-2).
import { NavLink, Route, Routes } from "react-router-dom";
import { useName } from "./name";
import ArticlePage from "./pages/ArticlePage";
import AskPage from "./pages/AskPage";
import ChangePage from "./pages/ChangePage";
import EditorPage from "./pages/EditorPage";
import GapsPage from "./pages/GapsPage";
import HistoryPage from "./pages/HistoryPage";
import LessonsPage from "./pages/LessonsPage";
import LibraryPage from "./pages/LibraryPage";
import NewChangePage from "./pages/NewChangePage";
import QueuePage from "./pages/QueuePage";
import VersionPage from "./pages/VersionPage";

export default function App() {
  const { name, setName } = useName();
  return (
    <>
      <header className="top">
        <strong>Knowledge Brain</strong>
        <nav>
          <NavLink to="/" end>Review queue</NavLink>
          <NavLink to="/history">History</NavLink>
          <NavLink to="/lessons">Lessons</NavLink>
          <NavLink to="/library">Library</NavLink>
          <NavLink to="/new-change">New change</NavLink>
          <NavLink to="/gaps">Gaps</NavLink>
          <NavLink to="/ask">Ask</NavLink>
        </nav>
        <label className="name">
          Your name{" "}
          <input value={name} maxLength={80} placeholder="e.g. Dana" onChange={(e) => setName(e.target.value)} />
        </label>
      </header>
      <main>
        <Routes>
          <Route path="/" element={<QueuePage />} />
          <Route path="/changes/:id" element={<ChangePage />} />
          <Route path="/history" element={<HistoryPage />} />
          <Route path="/lessons" element={<LessonsPage />} />
          <Route path="/library" element={<LibraryPage />} />
          <Route path="/articles/:id" element={<ArticlePage />} />
          <Route path="/articles/:id/edit" element={<EditorPage />} />
          <Route path="/articles/:id/versions/:n" element={<VersionPage />} />
          <Route path="/new-change" element={<NewChangePage />} />
          <Route path="/gaps" element={<GapsPage />} />
          <Route path="/ask" element={<AskPage />} />
          <Route path="*" element={<p>Not found.</p>} />
        </Routes>
      </main>
    </>
  );
}
