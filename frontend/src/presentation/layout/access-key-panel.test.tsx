import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { HttpResponse, http } from "msw";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it } from "vitest";
import { axe } from "vitest-axe";
import { DemoInferxApi } from "../../adapters/demo/demo-inferx-api";
import { HttpInferxApi } from "../../adapters/http/http-inferx-api";
import { App } from "../../app/App";
import { createAccessKeyStore } from "../../application/access-key";
import { BASE, modelBody } from "../../test/msw-handlers";
import { renderApp, testQueryClient } from "../../test/render-app";
import { server } from "../../test/server";

const good = `ifx_${crypto.randomUUID()}`;
const sent: (string | null)[] = [];

beforeEach(() => {
  sent.length = 0;
  server.use(
    http.all(`${BASE}/*`, ({ request }) => {
      const header = request.headers.get("authorization");
      sent.push(header);
      if (header !== `Bearer ${good}`) {
        return HttpResponse.json({ error: { code: "unauthorized", message: "no", request_id: "r" } }, { status: 401 });
      }
      if (new URL(request.url).pathname === "/v1/model") return HttpResponse.json(modelBody);
      return HttpResponse.json({ items: [], total: 0, limit: 20, offset: 0 });
    }),
  );
});

function renderLive() {
  const accessKey = createAccessKeyStore();
  return render(
    <MemoryRouter>
      <App api={new HttpInferxApi(BASE, undefined, accessKey)} accessKey={accessKey} queryClient={testQueryClient()} />
    </MemoryRouter>,
  );
}

const field = () => screen.findByLabelText("Access key");
const nothingStored = () => {
  expect(localStorage.length).toBe(0);
  expect(sessionStorage.length).toBe(0);
  expect(document.cookie).toBe("");
};

async function submit(text: string) {
  const user = userEvent.setup();
  await user.clear(await field());
  if (text) await user.type(await field(), text);
  await user.click(screen.getByRole("button", { name: "Use key" }));
}

describe("access key panel", () => {
  it("asks for a key, then loads the page with it, storing nothing", async () => {
    renderLive();
    expect((await field()).getAttribute("type")).toBe("password");
    await submit(`  ${good}  `);
    await waitFor(() => expect(screen.queryByLabelText("Access key")).not.toBeInTheDocument());
    await waitFor(() => expect(sent).toContain(`Bearer ${good}`));
    nothingStored();
  });

  it("says when a key was not accepted", async () => {
    renderLive();
    await submit("wrong-key");
    expect(await screen.findByText("That key was not accepted.")).toBeInTheDocument();
    nothingStored();
  });

  it.each(["clé", "two words"])("does not send %s", async (text) => {
    renderLive();
    await submit(text);
    expect(screen.getByText("A key has only letters, digits, - and _.")).toBeInTheDocument();
    expect(sent.filter((h) => h !== null)).toEqual([]);
  });

  it("ignores a blank key", async () => {
    renderLive();
    await submit("");
    expect(sent.filter((h) => h !== null)).toEqual([]);
    expect(screen.getByLabelText("Access key")).toBeInTheDocument();
  });

  it("does not call a server that refused the key unreachable", async () => {
    renderLive();
    await submit("wrong-key");
    await screen.findByText("That key was not accepted.");
    await screen.findByText("Model status is unavailable.");
    expect(screen.queryByText(/Backend unreachable/)).not.toBeInTheDocument();
  });

  it("has no axe violations", async () => {
    const { container } = renderLive();
    await field();
    expect(await axe(container)).toHaveNoViolations();
  });

  it("does not appear in demo mode", async () => {
    renderApp(new DemoInferxApi());
    await screen.findByRole("heading", { level: 1 });
    expect(screen.queryByLabelText("Access key")).not.toBeInTheDocument();
  });
});
