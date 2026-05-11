const statusNode = document.getElementById("status");
const peersNode = document.getElementById("peers");

async function api(path, options = {}) {
  const response = await fetch(path, {
    credentials: "include",
    headers: {
      "Content-Type": "application/json",
      ...(options.headers || {})
    },
    ...options
  });
  const text = await response.text();
  const data = text ? JSON.parse(text) : {};
  if (!response.ok) {
    throw new Error(data.error || `HTTP ${response.status}`);
  }
  return data;
}

function renderPeers(peers) {
  peersNode.innerHTML = "";
  for (const peer of peers) {
    const row = document.createElement("tr");
    const lastSeen = peer.last_seen ? new Date(peer.last_seen * 1000).toLocaleTimeString() : "";
    const lastChecked = peer.last_checked ? new Date(peer.last_checked * 1000).toLocaleTimeString() : "";
    const status = peer.online ? "online" : "offline";
    const address = peer.base_url || `${peer.host}:${peer.port}`;
    row.innerHTML = `
      <td>${peer.peer_id}</td>
      <td>${address}</td>
      <td><span class="badge ${status}">${status}</span></td>
      <td>${lastSeen}</td>
      <td>${lastChecked}</td>
    `;
    peersNode.appendChild(row);
  }
}

async function loadPeers() {
  try {
    const data = await api("/get-list/");
    renderPeers(data.peers || []);
    statusNode.textContent = "Tracker online";
  } catch (error) {
    statusNode.textContent = error.message;
  }
}

document.getElementById("login-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  const username = document.getElementById("username").value;
  const password = document.getElementById("password").value;
  try {
    const data = await api("/login/", {
      method: "POST",
      body: JSON.stringify({ username, password })
    });
    statusNode.textContent = `Signed in as ${data.username}`;
    await loadPeers();
  } catch (error) {
    statusNode.textContent = error.message;
  }
});

document.getElementById("logout").addEventListener("click", async () => {
  try {
    await api("/logout/", { method: "POST", body: "{}" });
    statusNode.textContent = "Signed out";
    renderPeers([]);
  } catch (error) {
    statusNode.textContent = error.message;
  }
});
loadPeers();
setInterval(loadPeers, 3000);
