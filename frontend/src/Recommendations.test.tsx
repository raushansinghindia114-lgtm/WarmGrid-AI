import { render, screen, fireEvent } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { it, expect, vi } from "vitest";
import Recommendations from "./Recommendations";
import type { City } from "./data";

vi.mock("./Map", () => ({
  CityMap: ({ pairs }: { pairs: { request_id: string }[] }) => (
    <output>{pairs.map((p) => p.request_id).join(",")}</output>
  ),
}));

it("focuses only recommended placements without exposing benchmark or approval controls", () => {
  const city = {
    requests: [{ id: "abc", priority: "HIGH", people_count: 3 }],
    shelters: [{ id: "site", name: "Simulated North", status: "CLOSED", available_capacity: 7 }],
    summary: { reserved_capacity: 0, available_capacity: 7 },
    allocations: ["abc", "def", "ghi"].map((id) => ({
      id,
      request_id: id,
      shelter_id: "site",
      distance_km: 2,
      status: id === "ghi" ? "CANCELLED" : "RECOMMENDED",
    })),
  } as City;
  render(
    <MemoryRouter>
      <Recommendations city={city} />
    </MemoryRouter>,
  );
  expect(screen.getByText("abc,def")).toBeVisible();
  expect(screen.getAllByRole("cell", { name: "0" })).toHaveLength(2);
  fireEvent.click(screen.getByLabelText("Map request ABC"));
  expect(screen.getByText("abc")).toBeVisible();
  fireEvent.click(screen.getByText("Show all on map"));
  expect(screen.getByText("abc,def")).toBeVisible();
  expect(screen.queryByText(/Measured comparison|Approve|Confirm/i)).toBeNull();
});
