import { useState, type FormEvent } from "react";
import { api } from "./api";
import type { DatasetItem, DatasetManifest } from "./types";

interface Props {
  datasets: DatasetItem[];
  onRefresh: () => Promise<void>;
}

export function DatasetsTab({ datasets, onRefresh }: Props) {
  const [name, setName] = useState("");
  const [version, setVersion] = useState("1.0.0");
  const [licenseName, setLicenseName] = useState("custom");
  const [relPath, setRelPath] = useState("");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [success, setSuccess] = useState<string | null>(null);
  const [manifest, setManifest] = useState<DatasetManifest | null>(null);
  const [manifestLoading, setManifestLoading] = useState(false);

  const handleRegister = async (e: FormEvent) => {
    e.preventDefault();
    if (!name.trim() || !relPath.trim()) {
      setError("Enter dataset name and relative folder path inside data/datasets/.");
      return;
    }
    setError(null);
    setSuccess(null);
    setLoading(true);
    try {
      const created = await api.registerDataset({
        name: name.trim(),
        version: version.trim() || "1.0.0",
        license_name: licenseName.trim() || "custom",
        rel_path: relPath.trim(),
      });
      setSuccess(
        `Dataset "${created.name}" registered (${created.total_items} items, ${created.duplicate_count} duplicates, ${created.leakage_hash_count} leakage hashes).`
      );
      setName("");
      setRelPath("");
      await onRefresh();
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setLoading(false);
    }
  };

  const handleViewManifest = async (id: string) => {
    setManifestLoading(true);
    setError(null);
    try {
      const m = await api.getDatasetManifest(id);
      setManifest(m);
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setManifestLoading(false);
    }
  };

  const handleDelete = async (id: string) => {
    setError(null);
    try {
      await api.deleteDataset(id);
      if (manifest) setManifest(null);
      await onRefresh();
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    }
  };

  return (
    <div className="grid-2">
      <section className="card">
        <h2 className="card-title">Register Local Dataset</h2>
        {error && <div className="banner banner-err">{error}</div>}
        {success && <div className="banner banner-ok">{success}</div>}
        <form onSubmit={handleRegister}>
          <div className="field">
            <label htmlFor="ds-name">Dataset Name</label>
            <input
              id="ds-name"
              className="input"
              value={name}
              onChange={(e) => setName(e.target.value)}
              placeholder="e.g. metal_surface_v1"
            />
          </div>
          <div className="grid-2" style={{ gridTemplateColumns: "1fr 1fr", gap: 10 }}>
            <div className="field">
              <label htmlFor="ds-version">Version</label>
              <input
                id="ds-version"
                className="input"
                value={version}
                onChange={(e) => setVersion(e.target.value)}
              />
            </div>
            <div className="field">
              <label htmlFor="ds-license">License</label>
              <input
                id="ds-license"
                className="input"
                value={licenseName}
                onChange={(e) => setLicenseName(e.target.value)}
                placeholder="CC BY 4.0 / synthetic"
              />
            </div>
          </div>
          <div className="field">
            <label htmlFor="ds-path">Folder inside data/datasets/</label>
            <input
              id="ds-path"
              className="input"
              value={relPath}
              onChange={(e) => setRelPath(e.target.value)}
              placeholder="e.g. metal_surface_v1"
            />
          </div>
          <button className="btn btn-primary" type="submit" disabled={loading}>
            {loading ? "Scanning & Hashing..." : "Register & Validate Dataset"}
          </button>
        </form>
        <div className="disclaimer">
          Expected layout: <code>data/datasets/&lt;folder&gt;/&lt;train|val|test&gt;/&lt;normal|anomaly&gt;/*.png</code>.
          Traversal outside <code>data/datasets/</code> is strictly blocked.
        </div>
      </section>

      <section className="stack">
        <div className="card">
          <h2 className="card-title">Registered Datasets ({datasets.length})</h2>
          {datasets.length === 0 ? (
            <div className="empty-state">
              No datasets registered yet. Place a permitted local dataset inside{" "}
              <code>data/datasets/</code> and register it to verify SHA-256 integrity, duplicates,
              and cross-split leakage.
            </div>
          ) : (
            <div className="table-wrap">
              <table>
                <thead>
                  <tr>
                    <th>Name</th>
                    <th>License</th>
                    <th>Items</th>
                    <th>Duplicates</th>
                    <th>Leakage</th>
                    <th>Actions</th>
                  </tr>
                </thead>
                <tbody>
                  {datasets.map((d) => (
                    <tr key={d.id}>
                      <td>
                        <strong>{d.name}</strong>
                        <div style={{ fontSize: 11, color: "var(--muted)" }}>
                          v{d.version} · {d.root_rel_path}
                        </div>
                      </td>
                      <td className="mono">{d.license_name}</td>
                      <td className="mono">{d.total_items}</td>
                      <td>
                        <span
                          className={`badge ${d.duplicate_count > 0 ? "badge-warn" : "badge-normal"}`}
                        >
                          {d.duplicate_count}
                        </span>
                      </td>
                      <td>
                        <span
                          className={`badge ${
                            d.leakage_hash_count > 0 ? "badge-anomaly" : "badge-normal"
                          }`}
                        >
                          {d.leakage_hash_count > 0 ? `${d.leakage_hash_count} LEAKED` : "CLEAN"}
                        </span>
                      </td>
                      <td>
                        <div className="row-actions">
                          <button
                            className="btn btn-sm"
                            onClick={() => void handleViewManifest(d.id)}
                          >
                            Manifest
                          </button>
                          <button
                            className="btn btn-sm btn-danger"
                            onClick={() => void handleDelete(d.id)}
                          >
                            Delete
                          </button>
                        </div>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>

        {manifestLoading && <div className="card">Loading manifest...</div>}
        {manifest && !manifestLoading && (
          <div className="card">
            <div className="row-between" style={{ marginBottom: 10 }}>
              <h3 className="card-title" style={{ margin: 0 }}>
                Manifest — {manifest.name} (v{manifest.version})
              </h3>
              <button className="btn btn-sm" onClick={() => setManifest(null)}>
                Close
              </button>
            </div>
            {manifest.leakage_hash_count > 0 && (
              <div className="banner banner-err">
                Cross-split leakage detected ({manifest.leakage_hash_count} shared SHA-256 hash(es)
                across train/val/test). Do not trust benchmark metrics until splits are separated.
              </div>
            )}
            {manifest.duplicate_count > 0 && (
              <div className="banner banner-warn">
                {manifest.duplicate_count} duplicate file pair(s) found.
              </div>
            )}
            <pre className="pre-box">{JSON.stringify(manifest, null, 2)}</pre>
          </div>
        )}
      </section>
    </div>
  );
}
