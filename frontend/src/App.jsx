import { BrowserRouter, Route, Routes } from "react-router-dom";
import DashboardLayout from "./layouts/DashboardLayout";
import AccessPoints from "./pages/AccessPoints";
import Configuration from "./pages/Configuration";
import Dashboard from "./pages/Dashboard";
import EventLogs from "./pages/EventLogs";
import NotFound from "./pages/NotFound";

export default function App() {
  return (
    <BrowserRouter>
      <Routes>
        <Route path="/" element={<DashboardLayout />}>
          <Route index element={<Dashboard />} />
          <Route path="access-points" element={<AccessPoints />} />
          <Route path="configuration" element={<Configuration />} />
          <Route path="events" element={<EventLogs />} />
          <Route path="*" element={<NotFound />} />
        </Route>
      </Routes>
    </BrowserRouter>
  );
}
