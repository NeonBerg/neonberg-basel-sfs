import { createLiveClient } from "./live";
import type { ApiClient } from "./types";

/**
 * True only when the bundle was built with VITE_MOCK=1 (`npm run dev:mock`). Vite inlines the value at build
 * time, so a production build without the flag drops the mock module and its fixtures from the bundle.
 */
export const IS_MOCK = import.meta.env.VITE_MOCK === "1";

export async function createApiClient(): Promise<ApiClient> {
  if (IS_MOCK) {
    const { createMockClient } = await import("@mock/mockClient");
    return createMockClient();
  }
  return createLiveClient();
}

export * from "./types";
