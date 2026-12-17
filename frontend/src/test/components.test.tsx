import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { BrandLogo, ParticleLogo } from "../components/Logo";
import { ForgeAssistant } from "../components/ForgeAssistant";
import { ClassificationBadge, FallbackBanner, OutcomeBadge, StatusBadge, SyntheticBadge } from "../components/ui";

describe("status and honesty badges", () => {
  it("renders classification, status and outcome labels", () => {
    render(
      <div>
        <ClassificationBadge value="HOT" />
        <ClassificationBadge value={null} />
        <StatusBadge value="HANDED_OVER" />
        <OutcomeBadge outcome="duplicate_linked" />
        <SyntheticBadge show />
      </div>,
    );
    expect(screen.getByText("HOT")).toBeInTheDocument();
    expect(screen.getByText("Unscored")).toBeInTheDocument();
    expect(screen.getByText("HANDED OVER")).toBeInTheDocument();
    expect(screen.getByText("Duplicate linked")).toBeInTheDocument();
    expect(screen.getByText("Synthetic demo")).toBeInTheDocument();
  });

  it("labels deterministic fallback explicitly", () => {
    render(<FallbackBanner mode="deterministic_fallback" label="Rule-based extractor active." />);
    expect(screen.getByText("Deterministic fallback mode is active.")).toBeInTheDocument();
    expect(screen.getByText(/must not be read as live model performance/i)).toBeInTheDocument();
  });

  it("labels live mode when live provider is active", () => {
    render(<FallbackBanner mode="live" />);
    expect(screen.getByText("Live LLM mode is active.")).toBeInTheDocument();
  });
});

describe("particle logo", () => {
  beforeEach(() => {
    const ctx = {
      setTransform: vi.fn(),
      clearRect: vi.fn(),
      createRadialGradient: vi.fn(() => ({ addColorStop: vi.fn() })),
      createLinearGradient: vi.fn(() => ({ addColorStop: vi.fn() })),
      fillRect: vi.fn(),
      beginPath: vi.fn(),
      moveTo: vi.fn(),
      lineTo: vi.fn(),
      stroke: vi.fn(),
      arc: vi.fn(),
      fill: vi.fn(),
    };
    vi.spyOn(HTMLCanvasElement.prototype, "getContext").mockReturnValue(ctx as unknown as CanvasRenderingContext2D);
    vi.stubGlobal(
      "matchMedia",
      vi.fn((query: string) => ({
        matches: query.includes("prefers-reduced-motion"),
        media: query,
        addEventListener: vi.fn(),
        removeEventListener: vi.fn(),
      })),
    );
  });

  afterEach(() => {
    vi.restoreAllMocks();
    vi.unstubAllGlobals();
  });

  it("renders an accessible brand mark and draws a static canvas under reduced motion", () => {
    const raf = vi.spyOn(window, "requestAnimationFrame");
    render(<BrandLogo />);
    expect(screen.getByTestId("particle-logo")).toHaveAttribute("role", "img");
    expect(screen.getByLabelText("LEADFORGE AI geometric particle logo")).toBeInTheDocument();
    expect(screen.getByText("LEAD").parentElement).toHaveTextContent("LEADFORGE");
    expect(raf).not.toHaveBeenCalled();

    fireEvent.pointerEnter(screen.getByTestId("particle-logo"));
    expect(raf).not.toHaveBeenCalled();
  });

  it("does not start an animation loop when compact or reduced motion is active", () => {
    const raf = vi.spyOn(window, "requestAnimationFrame");
    render(<ParticleLogo size={36} />);
    fireEvent.pointerEnter(screen.getByTestId("particle-logo"));
    fireEvent.pointerLeave(screen.getByTestId("particle-logo"));
    expect(raf).not.toHaveBeenCalled();
  });
});

describe("Forge Assistant", () => {
  beforeEach(() => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async () => ({
        ok: true,
        status: 200,
        statusText: "OK",
        text: async () =>
          JSON.stringify({
            answer: "The confusion matrix compares actual and predicted HOT, WARM and COLD classes from the stored evaluation run.",
            mode: "local_help",
            notice: "Deterministic local help mode. No LLM API key is configured.",
            sources: ["evaluation.run:1"],
          }),
      })),
    );
  });

  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it("shows page context, sends page_context with the question and labels local help mode", async () => {
    render(
      <MemoryRouter initialEntries={["/evaluation"]}>
        <ForgeAssistant />
      </MemoryRouter>,
    );

    fireEvent.click(screen.getByRole("button", { name: "Open Forge Assistant" }));
    expect(screen.getByRole("dialog", { name: "Forge Assistant contextual help" })).toBeInTheDocument();
    expect(screen.getByText("Evaluation Lab")).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "Explain this confusion matrix." }));

    expect(await screen.findByText(/compares actual and predicted/i)).toBeInTheDocument();
    expect(screen.getByText("Local help mode")).toBeInTheDocument();
    expect(screen.getByText(/No LLM API key is configured/i)).toBeInTheDocument();
    expect(screen.getByText(/Sources: evaluation.run:1/)).toBeInTheDocument();

    await waitFor(() => expect(vi.mocked(fetch)).toHaveBeenCalledTimes(1));
    const [url, init] = vi.mocked(fetch).mock.calls[0];
    expect(url).toBe("/api/v1/assistant/chat");
    expect(init?.method).toBe("POST");
    expect(JSON.parse(String(init?.body))).toEqual({
      message: "Explain this confusion matrix.",
      page_context: "evaluation",
      lead_id: null,
    });
  });

  it("shows a readable error bubble when the assistant endpoint fails", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async () => ({
        ok: false,
        status: 500,
        statusText: "Internal Server Error",
        text: async () => JSON.stringify({ detail: "Assistant unavailable" }),
      })),
    );
    render(
      <MemoryRouter initialEntries={["/leads/abc12345"]}>
        <ForgeAssistant />
      </MemoryRouter>,
    );
    fireEvent.click(screen.getByRole("button", { name: "Open Forge Assistant" }));
    fireEvent.click(screen.getByRole("button", { name: "Why was this lead classified this way?" }));
    expect(await screen.findByText(/I could not get an answer: Assistant unavailable/i)).toBeInTheDocument();
    expect(screen.getByText("Error")).toBeInTheDocument();
  });
});
