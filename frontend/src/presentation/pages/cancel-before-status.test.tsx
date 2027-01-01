import { screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { HttpResponse, delay, http } from "msw";
import { describe, expect, it } from "vitest";
import { HttpInferxApi } from "../../adapters/http/http-inferx-api";
import { BASE, evaluationJobBody, experimentRunBody, jobBody } from "../../test/msw-handlers";
import { renderApp } from "../../test/render-app";
import { server } from "../../test/server";

describe("Cancel clicked before the running job's status has loaded", () => {
  it.each([
    ["/benchmarks", "/v1/benchmarks/jobs", jobBody, jobBody.job_id, "Cancel benchmark"],
    ["/evaluation", "/v1/evaluations/jobs", evaluationJobBody, evaluationJobBody.job_id, "Cancel evaluation"],
    ["/experiments", "/v1/experiment-runs", experimentRunBody, experimentRunBody.run_id, "Cancel run"],
  ])("%s still sends the cancel", async (route, listPath, job, id, button) => {
    let cancels = 0;
    server.use(
      http.get(`${BASE}${listPath}`, () => HttpResponse.json({ items: [job] })),
      http.get(`${BASE}${listPath}/${id}`, async () => {
        await delay("infinite");
        return HttpResponse.json(job);
      }),
      http.post(`${BASE}${listPath}/${id}/cancel`, () => {
        cancels += 1;
        return HttpResponse.json({ ...job, status: "cancelled" });
      }),
    );
    renderApp(new HttpInferxApi(BASE), route);
    await userEvent.setup().click(await screen.findByRole("button", { name: button }));
    await waitFor(() => expect(cancels).toBe(1));
  });
});
