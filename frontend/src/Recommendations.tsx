import { useState } from "react";
import { Link } from "react-router-dom";
import { name, openBeds, short, type City } from "./data";
import { CityMap } from "./Map";
import { Badge, Empty, Stats } from "./ui";

export default function Recommendations({ city }: { city: City }) {
  const [selected, select] = useState("");
  const matches = city.allocations.filter((a) => a.status === "RECOMMENDED");
  const visible = matches.filter((a) => !selected || a.id === selected);
  return (
    <div className="stack">
      <div className="heading">
        <div>
          <h1>Allocation Engine</h1>
          <p>
            Review synthetic recommendations. Planning and human approval are
            available locally.
          </p>
        </div>
        <Link to="/analytics">Compare strategies →</Link>
      </div>
      {matches.length ? (
        <>
          <Stats
            items={{
              Recommendations: matches.length,
              "Proposed shelters": new Set(matches.map((a) => a.shelter_id))
                .size,
              "Beds reserved": city.summary.reserved_capacity,
              "Beds available": city.summary.available_capacity,
            }}
          />
          <section className="panel">
            <div className="bar">
              <h2>Proposed placements</h2>
              <button disabled={!selected} onClick={() => select("")}>
                Show all on map
              </button>
            </div>
            <CityMap
              small
              city={city}
              pairs={visible.length ? visible : matches}
            />
            <div className="scroll">
              <table>
                <thead>
                  <tr>
                    <th>Request</th>
                    <th>Priority</th>
                    <th>People</th>
                    <th>Proposed shelter</th>
                    <th>Open beds</th>
                    <th>Distance</th>
                    <th>Map</th>
                  </tr>
                </thead>
                <tbody>
                  {matches.map((a) => {
                    const request = city.requests.find(
                      (r) => r.id === a.request_id,
                    );
                    const site = city.shelters.find(
                      (s) => s.id === a.shelter_id,
                    );
                    return (
                      <tr key={a.id}>
                        <td>
                          <Link to={"/requests?id=" + a.request_id}>
                            #{short(a.request_id)}
                          </Link>
                        </td>
                        <td>
                          {request ? <Badge value={request.priority} /> : "—"}
                        </td>
                        <td>{request?.people_count ?? "—"}</td>
                        <td>
                          {site ? (
                            <Link to={"/shelters?id=" + site.id}>
                              {name(site)}
                            </Link>
                          ) : (
                            "—"
                          )}
                        </td>
                        <td>{site ? openBeds(site) : "—"}</td>
                        <td>{a.distance_km.toFixed(1)} km</td>
                        <td>
                          <button
                            disabled={!request || !site}
                            aria-label={"Map request " + short(a.request_id)}
                            aria-pressed={selected === a.id}
                            onClick={() =>
                              select(selected === a.id ? "" : a.id)
                            }
                          >
                            {selected === a.id ? "Showing" : "Focus"}
                          </button>
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          </section>
        </>
      ) : (
        <Empty>No recommendations to review.</Empty>
      )}
    </div>
  );
}
