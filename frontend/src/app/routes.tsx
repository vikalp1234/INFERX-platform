import { Suspense, lazy } from "react";
import { Route, Routes } from "react-router-dom";
import { NotFoundPage } from "../presentation/pages/NotFoundPage";
import { RegistryPage } from "../presentation/pages/RegistryPage";

const OverviewPage = lazy(() => import("../presentation/pages/OverviewPage").then((m) => ({ default: m.OverviewPage })));
const PlaygroundPage = lazy(() => import("../presentation/pages/PlaygroundPage").then((m) => ({ default: m.PlaygroundPage })));
const VisualizerPage = lazy(() => import("../presentation/pages/VisualizerPage").then((m) => ({ default: m.VisualizerPage })));
const ExperimentsPage = lazy(() => import("../presentation/pages/ExperimentsPage").then((m) => ({ default: m.ExperimentsPage })));
const EvaluationPage = lazy(() => import("../presentation/pages/EvaluationPage").then((m) => ({ default: m.EvaluationPage })));
const ObservabilityPage = lazy(() => import("../presentation/pages/ObservabilityPage").then((m) => ({ default: m.ObservabilityPage })));
const BenchmarkPage = lazy(() => import("../presentation/pages/BenchmarkPage").then((m) => ({ default: m.BenchmarkPage })));

function Loading() {
  return (
    <div aria-busy="true" role="status">
      Loading page…
    </div>
  );
}

export function AppRoutes() {
  return (
    <Suspense fallback={<Loading />}>
      <Routes>
        <Route path="/" element={<OverviewPage />} />
        <Route path="/playground" element={<PlaygroundPage />} />
        <Route path="/visualizer" element={<VisualizerPage />} />
        <Route path="/benchmarks" element={<BenchmarkPage />} />
        <Route path="/evaluation" element={<EvaluationPage />} />
        <Route path="/observability" element={<ObservabilityPage />} />
        <Route path="/experiments" element={<ExperimentsPage />} />
        <Route path="/registry" element={<RegistryPage />} />
        <Route path="*" element={<NotFoundPage />} />
      </Routes>
    </Suspense>
  );
}
