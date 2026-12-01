import { Route, Routes } from "react-router-dom";
import { BenchmarkPage } from "../presentation/pages/BenchmarkPage";
import { NotFoundPage } from "../presentation/pages/NotFoundPage";
import { OverviewPage } from "../presentation/pages/OverviewPage";
import { PlaygroundPage } from "../presentation/pages/PlaygroundPage";
import { VisualizerPage } from "../presentation/pages/VisualizerPage";
import { RegistryPage } from "../presentation/pages/RegistryPage";

export function AppRoutes() {
  return (
    <Routes>
      <Route path="/" element={<OverviewPage />} />
      <Route path="/playground" element={<PlaygroundPage />} />
      <Route path="/visualizer" element={<VisualizerPage />} />
      <Route path="/benchmarks" element={<BenchmarkPage />} />
      <Route path="/registry" element={<RegistryPage />} />
      <Route path="*" element={<NotFoundPage />} />
    </Routes>
  );
}
