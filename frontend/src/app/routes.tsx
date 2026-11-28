import { Route, Routes } from "react-router-dom";
import { NotFoundPage } from "../presentation/pages/NotFoundPage";
import { OverviewPage } from "../presentation/pages/OverviewPage";
import { RegistryPage } from "../presentation/pages/RegistryPage";

export function AppRoutes() {
  return (
    <Routes>
      <Route path="/" element={<OverviewPage />} />
      <Route path="/registry" element={<RegistryPage />} />
      <Route path="*" element={<NotFoundPage />} />
    </Routes>
  );
}
