const peerTitle = document.getElementById("peer-title");
const peerMeta = document.getElementById("peer-meta");
const authStatus = document.getElementById("auth-status");
const activePeersNode = document.getElementById("active-peers");
const messagesNode = document.getElementById("messages");
const messageInput = document.getElementById("message");
const usernameInput = document.getElementById("username");
const passwordInput = document.getElementById("password");

const GLOBAL_CHANNEL = "general";
let loggedIn = false;

async function api(path, options = {}) {
  const response = await fetch(path, {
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

function renderActivePeers(peers) {
  activePeersNode.innerHTML = "";
  if (!loggedIn) {
    activePeersNode.innerHTML = "<p class=\"muted\">Login to join the pool</p>";
    return;
  }
  if (!peers.length) {
    activePeersNode.innerHTML = "<p class=\"muted\">No active peers</p>";
    return;
  }

  for (const peer of peers) {
    const item = document.createElement("div");
    item.className = "list-item";
    const you = peer.is_self ? "<strong class=\"self-label\">You</strong>" : "";
    const address = peer.base_url || `${peer.host}:${peer.port}`;
    item.innerHTML = `
      <span>
        ${peer.peer_id} ${you}
        <small>${address}</small>
      </span>
      <span class="badge online">online</span>
    `;
    activePeersNode.appendChild(item);
  }
}

async function loadMe() {
  const data = await api("/me/");
  peerTitle.textContent = data.peer_id;
  peerMeta.textContent = `${data.base_url || `${data.host}:${data.port}`} | tracker ${data.tracker_url}`;
  loggedIn = Boolean(data.logged_in);
  authStatus.textContent = loggedIn ? `Logged in as ${data.username}` : "Not logged in";
  usernameInput.value = data.username || data.peer_id;
  if (!loggedIn) {
    renderActivePeers([]);
  }
}

async function loadActivePeers() {
  if (!loggedIn) {
    renderActivePeers([]);
    return;
  }
  try {
    const data = await api("/active-peers/");
    renderActivePeers(data.peers || []);
  } catch (error) {
    activePeersNode.innerHTML = `<p class="muted">${error.message}</p>`;
  }
}

function renderMessages(messages) {
  messagesNode.innerHTML = "";
  for (const message of messages) {
    const item = document.createElement("div");
    item.className = `message ${message.direction === "out" ? "out" : "in"}`;
    item.innerHTML = `
      <strong>${message.from}</strong>
      <span>${message.text}</span>
      <small>${message.timestamp}</small>
    `;
    messagesNode.appendChild(item);
  }
  messagesNode.scrollTop = messagesNode.scrollHeight;
}

async function loadMessages() {
  const channel = encodeURIComponent(GLOBAL_CHANNEL);
  const data = await api(`/messages/?channel=${channel}`);
  renderMessages(data.messages || []);
}

document.getElementById("logout").addEventListener("click", async () => {
  await api("/logout/", { method: "POST", body: "{}" });
  await loadMe();
  renderActivePeers([]);
});

document.getElementById("login-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  try {
    await api("/login/", {
      method: "POST",
      body: JSON.stringify({
        username: usernameInput.value,
        password: passwordInput.value
      })
    });
    await loadMe();
    await loadActivePeers();
  } catch (error) {
    authStatus.textContent = error.message;
  }
});

document.getElementById("send-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  if (!loggedIn) {
    authStatus.textContent = "Login first";
    return;
  }
  const text = messageInput.value;
  if (!text.trim()) {
    return;
  }
  await api("/broadcast-peer/", {
    method: "POST",
    body: JSON.stringify({ channel: GLOBAL_CHANNEL, text })
  });
  messageInput.value = "";
  await loadMessages();
  await loadActivePeers();
});

async function boot() {
  await loadMe();
  await loadMessages();
  await loadActivePeers();
}

boot();
setInterval(loadMessages, 1500);
setInterval(loadActivePeers, 3000);
