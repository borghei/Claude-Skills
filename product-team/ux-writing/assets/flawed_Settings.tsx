import { useState } from "react";

export function Settings() {
  const [error, setError] = useState("");
  const save = () => setError("Invalid input");
  return (
    <main>
      <h1>Workspace Settings</h1>
      <input placeholder="Workspace name" />
      <input id="prefix" placeholder="Invoice prefix" />
      <button onClick={save}>Submit</button>
      <p>Are you sure you want to delete your workspace permanently?</p>
      <button className="btn-danger" onClick={remove}>Yes</button>
      <div className="empty">
        <p>No clients yet.</p>
      </div>
      <Link to="/billing/history">Click here</Link>
    </main>
  );
}
