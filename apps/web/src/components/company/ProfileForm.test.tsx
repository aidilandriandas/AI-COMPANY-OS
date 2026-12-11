import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import { useAuthStore } from "../../stores/authStore";
import type { AIProvidersView } from "../../types/api";
import { ProfileForm, type ProfileValues } from "./ProfileForm";

const providers: AIProvidersView = {
  gemini: {
    models: [
      { id: "gem-a", label: "Gem A", priced: false },
      { id: "gem-b", label: "Gem B", priced: false },
    ],
    tested_at: "2026-12-11T00:00:00Z", has_key: true, key_source: "settings", key_hint: "…wxyz",
    prices: { "gem-a": [0.5, 2] }, prices_from_settings: ["gem-a"],
  },
  anthropic: { models: [], tested_at: null, has_key: false, key_source: null, key_hint: null },
  ollama: { models: [], tested_at: null, base_url: "http://127.0.0.1:11434", base_url_source: "env" },
};

const initial: ProfileValues = {
  name: "Arsa", title: "AI CEO", department: "Executive", description: "", system_prompt: "x",
  skills: [], tools: [], max_risk_level: "R2", provider: "mock", model: "mock-default",
};

function mockFetch() {
  vi.stubGlobal(
    "fetch",
    vi.fn(async (input: RequestInfo | URL) => {
      const url = String(input);
      const body = url.endsWith("/settings/ai-providers") ? providers : [];
      return new Response(JSON.stringify(body), { status: 200, headers: { "Content-Type": "application/json" } });
    }),
  );
}

describe("ProfileForm model picker", () => {
  afterEach(() => vi.unstubAllGlobals());

  it("switching to gemini clears mock-default and offers detected models in a clickable dropdown", async () => {
    useAuthStore.setState({ accessToken: "tok", status: "authenticated" });
    mockFetch();
    const onSubmit = vi.fn(async (_values: ProfileValues) => {});
    const user = userEvent.setup();
    render(<ProfileForm initial={initial} mode="employee" submitLabel="Simpan profil" onSubmit={onSubmit} onCancel={() => {}} />);

    await user.selectOptions(screen.getByDisplayValue("mock (MOCK — tanpa biaya)"), "gemini");
    const model = await screen.findByRole("combobox", { name: "Model" });
    expect(model).toHaveValue(""); // mock-default dibuang
    expect(screen.getByRole("option", { name: "gem-a" })).toBeInTheDocument(); // harga ada (dari Settings)
    expect(screen.getByRole("option", { name: "gem-b (belum ada harga)" })).toBeInTheDocument();

    await user.selectOptions(model, "gem-b");
    expect(screen.getByText(/belum punya harga/)).toBeInTheDocument();
    await user.selectOptions(model, "gem-a");
    expect(screen.queryByText(/belum punya harga/)).not.toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: "Simpan profil" }));
    await waitFor(() => expect(onSubmit).toHaveBeenCalled());
    expect(onSubmit.mock.calls[0][0]).toMatchObject({ provider: "gemini", model: "gem-a" });
  });

  it("allows typing a model manually", async () => {
    useAuthStore.setState({ accessToken: "tok", status: "authenticated" });
    mockFetch();
    const user = userEvent.setup();
    render(<ProfileForm initial={{ ...initial, provider: "gemini", model: "" }} mode="employee" submitLabel="Simpan" onSubmit={vi.fn()} onCancel={() => {}} />);
    await user.selectOptions(await screen.findByRole("combobox", { name: "Model" }), "__custom__");
    await user.type(screen.getByRole("textbox", { name: "Model" }), "gem-new");
    expect(screen.getByRole("textbox", { name: "Model" })).toHaveValue("gem-new");
  });
});
