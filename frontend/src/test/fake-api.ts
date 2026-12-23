import { vi } from "vitest";
import type { InferxApi } from "../application/ports/inferx-api";
import type { EngineInfo } from "../domain/engine";
import type { ModelStatus } from "../domain/model";

export const READY: ModelStatus = {
  loaded: true,
  state: "ready",
  modelId: "test/model",
  revision: "rev-1",
  controlEnabled: true,
  engine: null,
};

/** An engine that declares fewer capabilities (a test fixture, not a real engine). */
export const REDUCED_ENGINE: EngineInfo = {
  name: "reduced",
  version: "0",
  precisions: [],
  capabilities: { streaming: true, cancellation: false, seed: false, top_k: false, top_p: true, repetition_penalty: false, token_timings: true, kv_cache_estimate: true, batching: false, quantization: false },
};
export const engineWith = (flags: Partial<EngineInfo["capabilities"]>, name = "reduced"): EngineInfo => ({ ...REDUCED_ENGINE, name, capabilities: { ...REDUCED_ENGINE.capabilities, ...flags } });
export const statusWith = (engine: EngineInfo | null): ModelStatus => ({ ...READY, engine });

export function makeApi(overrides: Partial<InferxApi> = {}): InferxApi {
  return {
    mode: "live",
    getModelStatus: vi.fn(() => Promise.resolve(READY)),
    loadModel: vi.fn(() => Promise.resolve(READY)),
    unloadModel: vi.fn(() => Promise.resolve({ ...READY, loaded: false, state: "unloaded" as const })),
    listRuns: vi.fn(() => Promise.resolve({ items: [], total: 0 })),
    getRun: vi.fn(() => Promise.reject(new Error("getRun not stubbed"))),
    tokenize: vi.fn(() => Promise.resolve({ tokenCount: 0, tokens: [] })),
    // eslint-disable-next-line require-yield
    streamGenerate: vi.fn(async function* () {
      return;
    }),
    runBenchmark: vi.fn(() => Promise.reject(new Error("runBenchmark not stubbed"))),
    startBenchmarkJob: vi.fn(() => Promise.reject(new Error("startBenchmarkJob not stubbed"))),
    getBenchmarkJob: vi.fn(() => Promise.reject(new Error("getBenchmarkJob not stubbed"))),
    listBenchmarkJobs: vi.fn(() => Promise.resolve([])),
    cancelBenchmarkJob: vi.fn(() => Promise.reject(new Error("cancelBenchmarkJob not stubbed"))),
    listBenchmarks: vi.fn(() => Promise.resolve({ items: [], total: 0 })),
    getBenchmark: vi.fn(() => Promise.reject(new Error("getBenchmark not stubbed"))),
    compareBenchmarks: vi.fn(() => Promise.reject(new Error("compareBenchmarks not stubbed"))),
    putBaseline: vi.fn(() => Promise.reject(new Error("putBaseline not stubbed"))),
    listBaselines: vi.fn(() => Promise.resolve([])),
    deleteBaseline: vi.fn(() => Promise.resolve()),
    checkRegression: vi.fn(() => Promise.reject(new Error("checkRegression not stubbed"))),
    estimateCost: vi.fn(() => Promise.reject(new Error("estimateCost not stubbed"))),
    startMatrix: vi.fn(() => Promise.reject(new Error("startMatrix not stubbed"))),
    getMatrix: vi.fn(() => Promise.reject(new Error("getMatrix not stubbed"))),
    cancelMatrix: vi.fn(() => Promise.reject(new Error("cancelMatrix not stubbed"))),
    listMatrices: vi.fn(() => Promise.resolve([])),
    deleteMatrix: vi.fn(() => Promise.resolve()),
    deleteBenchmark: vi.fn(() => Promise.resolve()),
    exportBenchmark: vi.fn(() => Promise.resolve({ filename: "benchmark-x.json", mime: "application/json", content: "{}" })),
    listEvaluators: vi.fn(() => Promise.resolve([{ name: "contains", version: "1", limitations: "Lexical only." }])),
    listSampleDatasets: vi.fn(() => Promise.resolve([])),
    startEvaluationJob: vi.fn(() => Promise.reject(new Error("startEvaluationJob not stubbed"))),
    getEvaluationJob: vi.fn(() => Promise.reject(new Error("getEvaluationJob not stubbed"))),
    listEvaluationJobs: vi.fn(() => Promise.resolve([])),
    cancelEvaluationJob: vi.fn(() => Promise.reject(new Error("cancelEvaluationJob not stubbed"))),
    listEvaluations: vi.fn(() => Promise.resolve({ items: [], total: 0 })),
    getEvaluation: vi.fn(() => Promise.reject(new Error("getEvaluation not stubbed"))),
    compareEvaluations: vi.fn(() => Promise.reject(new Error("compareEvaluations not stubbed"))),
    exportEvaluation: vi.fn(() => Promise.resolve({ filename: "evaluation-x.json", mime: "application/json", content: "{}" })),
    createExperiment: vi.fn(() => Promise.reject(new Error("createExperiment not stubbed"))),
    listExperiments: vi.fn(() => Promise.resolve({ items: [], total: 0 })),
    deleteExperiment: vi.fn(() => Promise.resolve()),
    startExperimentRun: vi.fn(() => Promise.reject(new Error("startExperimentRun not stubbed"))),
    listExperimentRuns: vi.fn(() => Promise.resolve([])),
    listActiveExperimentRuns: vi.fn(() => Promise.resolve([])),
    getExperimentRun: vi.fn(() => Promise.reject(new Error("getExperimentRun not stubbed"))),
    cancelExperimentRun: vi.fn(() => Promise.reject(new Error("cancelExperimentRun not stubbed"))),
    getExperimentResults: vi.fn(() => Promise.reject(new Error("getExperimentResults not stubbed"))),
    exportExperimentReport: vi.fn(() => Promise.resolve({ filename: "experiment-x.md", mime: "text/markdown", content: "# r" })),
    getSystemResources: vi.fn(() =>
      Promise.resolve({
        takenAt: new Date("2026-12-14T09:30:00Z"),
        processCpuPercent: 12.3,
        processRssMb: 300,
        processThreads: 4,
        cpuCount: 8,
        systemCpuPercent: 5,
        ramTotalMb: 16000,
        ramAvailableMb: 800,
        gpu: "not captured" as const,
        note: "Point-in-time snapshot; CPU percentages are averaged over a short 0.1 s window.",
        source: "live" as const,
      }),
    ),
    getObservabilitySummary: vi.fn(() =>
      Promise.resolve({ startedAt: new Date("2026-12-16T08:00:00Z"), uptimeS: 60, counters: [], gauges: [], histograms: [], internalErrors: 0, source: "live" as const }),
    ),
    listFailureEvents: vi.fn(() => Promise.resolve({ items: [], dropped: 0, capacity: 200, source: "live" as const })),
    ...overrides,
  };
}
