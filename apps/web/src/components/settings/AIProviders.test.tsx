import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { useAuthStore } from "../../stores/authStore";
import type { AIProvidersView, Me } from "../../types/api";
import { AIProvidersCard } from "./AIProviders";

const manager: Me = {
  id: "u1", username: "admin", email: "admin@example.com", full_name: "Admin", is_active: true, roles: ["manager"],
  permissions: ["settings:read", "settings:manage"], last_login_at: null, created_at: "2026-12-05T00:00:00Z", session_id: "s1",
};
const operator: Me = { ...manager, id: "u2", roles: ["operator"], permissions: ["settings:read"] };
const KEY = "AIza-typed-in-browser-1234wxyz";

const empty: AIProvidersView = {
  gemini: { models: [], tested_at: null, has_key: false, key_source: null, key_hint: null, prices: {}, prices_from_settings: [] },
  anthropic: { models: [], tested_at: null, has_key: false, key_source: null, key_hint: null },
  ollama: { models: [], tested_at: null, base_url: "http://127.0.0.1:11434", base_url_source: "env" },
};
const saved: AIProvidersView = {
  ...empty,
  gemini: { ...empty.gemini, has_key: true, key_source: "settings", key_hint: "…wxyz" },
};

const json = (status: number, body: unknown) =>
  new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });

function mockBackend(handlers: Record<string, (init?: RequestInit) => Response>) {
  const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const url = String(input);
    const method = init?.method ?? "GET";
    for (const [route, handler] of Object.entries(handlers)) {
      const [m, path] = route.split(" ");
      if (m === method && url.endsWith(path)) return handler(init);
    }
    return json(404, { detail: `tidak dimock: ${method} ${url}` });
  });
  vi.stubGlobal("fetch", fetchMock);
  return fetchMock;
}

describe("AIProvidersCard", () => {
  beforeEach(() => useAuthStore.setState({ accessToken: "tok-1", user: manager, status: "authenticated" }));
  afterEach(() => vi.unstubAllGlobals());

  it("tests a typed key, shows detected models, then saves the key without ever displaying it", async () => {
    let view = empty;
    const fetchMock = mockBackend({
      "GET /api/v1/settings/ai-providers": () => json(200, view),
      "POST /api/v1/settings/ai-providers/gemini/test": () =>
        json(200, {
          ok: true,
          message: "Terhubung. 2 model terdeteksi.",
          models: [
            { id: "gem-a", label: "Gem A", priced: true },
            { id: "gem-b", label: "Gem B", priced: false },
          ],
        }),
      "PUT /api/v1/settings/ai-providers/gemini": () => {
        view = saved;
        return json(200, saved);
      },
    });
    const user = userEvent.setup();
    render(<AIProvidersCard />);
    const panel = await screen.findByTestId("ai-provider-gemini");
    expect(within(panel).getByTestId("key-status-gemini")).toHaveTextContent("Belum ada API key");

    const input = within(panel).getByLabelText("API key Gemini (Google)");
    expect(input).toHaveAttribute("type", "password");
    await user.type(input, KEY);
    await user.click(within(panel).getByTestId("test-gemini"));
    expect(await within(panel).findByTestId("test-result-gemini")).toHaveTextContent("2 model terdeteksi");
    const list = within(panel).getByTestId("detected-models");
    expect(list).toHaveTextContent("gem-a");
    expect(within(list).getByRole("button", { name: "isi harga" })).toBeInTheDocument();
    const testCall = fetchMock.mock.calls.find(([u]) => String(u).endsWith("/gemini/test"));
    expect(JSON.parse(String(testCall?.[1]?.body))).toEqual({ api_key: KEY });

    await user.click(within(panel).getByRole("button", { name: "Simpan key" }));
    await waitFor(() => expect(within(panel).getByTestId("key-status-gemini")).toHaveTextContent("Key tersimpan …wxyz"));
    expect(input).toHaveValue(""); // dikosongkan setelah disimpan
    expect(document.body.textContent).not.toContain(KEY);
  });

  it("shows the error message when the key is rejected", async () => {
    mockBackend({
      "GET /api/v1/settings/ai-providers": () => json(200, empty),
      "POST /api/v1/settings/ai-providers/gemini/test": () =>
        json(200, { ok: false, message: "API key Gemini ditolak Google (400).", models: [] }),
    });
    const user = userEvent.setup();
    render(<AIProvidersCard />);
    const panel = await screen.findByTestId("ai-provider-gemini");
    await user.type(within(panel).getByLabelText("API key Gemini (Google)"), KEY);
    await user.click(within(panel).getByTestId("test-gemini"));
    expect(await within(panel).findByRole("alert")).toHaveTextContent("ditolak Google");
  });

  it("is read-only for non-managers", async () => {
    useAuthStore.setState({ user: operator });
    mockBackend({ "GET /api/v1/settings/ai-providers": () => json(200, saved) });
    render(<AIProvidersCard />);
    const panel = await screen.findByTestId("ai-provider-gemini");
    expect(within(panel).getByTestId("key-status-gemini")).toHaveTextContent("…wxyz");
    expect(within(panel).queryByLabelText("API key Gemini (Google)")).not.toBeInTheDocument();
    expect(within(panel).queryByTestId("test-gemini")).not.toBeInTheDocument();
  });
});
