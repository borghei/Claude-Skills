import { useState } from "react";

export function Settings() {
  const [error, setError] = useState("");
  return (
    <main>
      <h1>Workspace settings</h1>
      <label htmlFor="name">Workspace name</label>
      <input id="name" placeholder="Acme Studio" />
      <label>
        Invoice prefix
        <input placeholder="INV-" />
      </label>
      <button onClick={() => setError("We couldn't save your changes. Check your connection and try again.")}>
        Save changes
      </button>
      <div className="empty">
        <p>No clients yet.</p>
        <Button href="/clients/new">Add client</Button>
      </div>
      <Link to="/billing/history">View billing history</Link>
    </main>
  );
}
