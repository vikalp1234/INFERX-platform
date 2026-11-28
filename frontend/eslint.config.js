import js from "@eslint/js";
import reactHooks from "eslint-plugin-react-hooks";
import globals from "globals";
import tseslint from "typescript-eslint";

// Layer rules (CLAUDE.md section 10.4): dependencies point inward.
//   domain <- application <- adapters | presentation; wiring only in app/ and main.tsx.
const layer = (files, groups, message) => ({
  files,
  rules: {
    "no-restricted-imports": ["error", { patterns: groups.map((group) => ({ group: [group], message })) }],
  },
});

export default tseslint.config(
  { ignores: ["dist", "coverage"] },
  js.configs.recommended,
  ...tseslint.configs.recommended,
  {
    files: ["**/*.{ts,tsx}"],
    languageOptions: { globals: { ...globals.browser } },
    plugins: { "react-hooks": reactHooks },
    rules: {
      ...reactHooks.configs.recommended.rules,
      "no-restricted-syntax": [
        "error",
        {
          selector: "JSXAttribute[name.name='dangerouslySetInnerHTML']",
          message: "dangerouslySetInnerHTML is banned: API strings are rendered as text only.",
        },
      ],
    },
  },
  layer(
    ["src/domain/**"],
    ["react", "react-*", "@tanstack/*", "recharts", "**/application/**", "**/adapters/**", "**/presentation/**", "**/infrastructure/**", "**/app/**"],
    "domain imports nothing outside domain",
  ),
  layer(
    ["src/application/**"],
    ["**/adapters/**", "**/presentation/**", "**/infrastructure/**", "**/app/**", "recharts", "react-router*"],
    "application may import only domain and @tanstack/react-query",
  ),
  layer(
    ["src/adapters/**"],
    ["react", "react-*", "@tanstack/*", "recharts", "**/presentation/**", "**/app/**"],
    "adapters import domain and application ports only",
  ),
  layer(
    ["src/presentation/**"],
    ["**/adapters/**", "**/app/**"],
    "presentation must not import adapters; they are wired in src/app/composition.ts",
  ),
  {
    files: ["**/*.test.{ts,tsx}", "src/test/**"],
    rules: { "no-restricted-imports": "off" },
  },
);
