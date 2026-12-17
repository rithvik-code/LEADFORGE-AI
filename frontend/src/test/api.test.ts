import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { ApiError, api, getAdminKey, setAdminKey } from "../services/api";

function fakeResponse(status: number, body: unknown, statusText = "Error") {
  const text = typeof body === "string" ? body : JSON.stringify(body);
  return {
    ok: status >= 200 && status < 300,
    status,
    statusText,
    text: async () => text,
  } as unknown as Response;
}

describe("API client", () => {
  const fetchMock = vi.fn();

  beforeEach(() => {
    fetchMock.mockReset();
    vi.stubGlobal("fetch", fetchMock);
    sessionStorage.clear();
  });

  afterEach(() => {
    vi.unstubAllGlobals();
    sessionStorage.clear();
  });

  it("sends admin key from sessionStorage only as the X-Admin-Key header", async () => {
    setAdminKey("  demo-secret  ");
    expect(getAdminKey()).toBe("demo-secret");
    fetchMock.mockResolvedValueOnce(fakeResponse(200, { status: "healthy" }));

    await api.health();

    expect(fetchMock).toHaveBeenCalledTimes(1);
    const [url, init] = fetchMock.mock.calls[0];
    expect(url).toBe("/api/v1/system/health");
    expect(init.method).toBe("GET");
    expect(init.headers["X-Admin-Key"]).toBe("demo-secret");
    expect(JSON.stringify(init)).not.toContain("adminKey");
  });

  it("does not send the admin header after the key is cleared", async () => {
    setAdminKey("secret");
    setAdminKey("");
    expect(getAdminKey()).toBe("");
    fetchMock.mockResolvedValueOnce(fakeResponse(200, { items: [], total: 0 }));

    await api.evaluationRuns();

    const [, init] = fetchMock.mock.calls[0];
    expect(init.headers["X-Admin-Key"]).toBeUndefined();
  });

  it("builds query strings with filters and omits empty values", async () => {
    fetchMock.mockResolvedValueOnce(fakeResponse(200, { items: [], total: 0, page: 1, pages: 1, page_size: 10 }));
    await api.leads({ search: "chatbot", classification: "HOT", status: "", page: 2, sort_by: "created_at" });
    const [url] = fetchMock.mock.calls[0];
    expect(url).toBe("/api/v1/leads?search=chatbot&classification=HOT&page=2&sort_by=created_at");
  });

  it("converts validation failures into ApiError with joined messages", async () => {
    fetchMock.mockResolvedValueOnce(
      fakeResponse(422, { detail: [{ msg: "name is required" }, { msg: "email is invalid" }] }, "Unprocessable Entity"),
    );
    const error = await api.websiteWebhook({}).catch((caught: unknown) => caught) as ApiError;
    expect(error).toBeInstanceOf(ApiError);
    expect(error.status).toBe(422);
    expect(error.message).toBe("name is required; email is invalid");
    expect(error.errors).toBeUndefined();
  });

  it("keeps HTTP status and detail for admin failures", async () => {
    fetchMock.mockResolvedValueOnce(fakeResponse(401, { detail: "Admin key required" }, "Unauthorized"));
    await expect(api.reviews()).rejects.toMatchObject({ status: 401, message: "Admin key required" });
  });

  it("reports a clear connection error when the backend is unreachable", async () => {
    fetchMock.mockRejectedValueOnce(new TypeError("Failed to fetch"));
    await expect(api.health()).rejects.toMatchObject({ status: 0 });
    fetchMock.mockRejectedValueOnce(new TypeError("Failed to fetch"));
    const error = await api.health().catch((caught: unknown) => caught) as ApiError;
    expect(error.message).toContain("127.0.0.1:8000");
  });

  it("posts evaluation triggers with the requested prompt and dataset versions", async () => {
    fetchMock.mockResolvedValueOnce(fakeResponse(200, { runs: [], report_paths: {}, message: "ok" }));
    await api.runEvaluation("both", "v1");
    const [url, init] = fetchMock.mock.calls[0];
    expect(url).toBe("/api/v1/evaluation/run");
    expect(init.method).toBe("POST");
    expect(JSON.parse(init.body)).toEqual({ prompt_version: "both", dataset_version: "v1" });
  });
});
