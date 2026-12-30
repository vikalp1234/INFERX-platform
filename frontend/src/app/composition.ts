import { DemoInferxApi } from "../adapters/demo/demo-inferx-api";
import { HttpInferxApi } from "../adapters/http/http-inferx-api";
import type { AccessKeyStore } from "../application/access-key";
import type { InferxApi } from "../application/ports/inferx-api";
import type { AppConfig } from "../infrastructure/config";

/** The only place adapters are chosen. Demo iff config.demo; never a fallback. */
export function composeApi(config: AppConfig, accessKey?: AccessKeyStore): InferxApi {
  return config.demo ? new DemoInferxApi() : new HttpInferxApi(config.apiBaseUrl, undefined, accessKey);
}
