/** Approved model metadata. docs/models.md is the source of truth; keep this in sync with it. */
export const APPROVED_MODEL = {
  id: "HuggingFaceTB/SmolLM2-360M-Instruct",
  revision: "a10cc1512eabd3dde888204e902eca88bddb4951",
  license: "Apache-2.0 (model card metadata)",
  sourceUrl: "https://huggingface.co/HuggingFaceTB/SmolLM2-360M-Instruct",
  metadataChecked: "2026-11-26",
  licenseNote: "Model code and weights carry separate licenses; read the full model card before redistributing or hosting.",
  notes: [
    "Raw prompts: no chat template is applied.",
    "Greedy decoding is the default (temperature 0).",
    "One model at a time; hardware fit is unmeasured.",
  ],
} as const;
