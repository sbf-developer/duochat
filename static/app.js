const startBtn = document.getElementById("startBtn");
const stopBtn = document.getElementById("stopBtn");
const settingsBtn = document.getElementById("settingsBtn");
const chatFeed = document.getElementById("chatFeed");
const statusText = document.getElementById("statusText");
const settingsPanel = document.getElementById("settingsPanel");
const seedInput = document.getElementById("seedInput");
const botAName = document.getElementById("botAName");
const botBName = document.getElementById("botBName");
const botAModel = document.getElementById("botAModel");
const botBModel = document.getElementById("botBModel");
const delayInput = document.getElementById("delayInput");
const messageTemplate = document.getElementById("messageTemplate");
const typingTemplate = document.getElementById("typingTemplate");

let socket = null;
let running = false;
let botAActualName = "Alice";
let botBActualName = "Bob";

function setStatus(text, state = "idle") {
  statusText.textContent = text;
  statusText.className = "status";
  if (state === "live") statusText.classList.add("is-live");
  if (state === "error") statusText.classList.add("is-error");
}

function setRunning(isRunning) {
  running = isRunning;
  startBtn.hidden = isRunning;
  stopBtn.hidden = !isRunning;
  settingsPanel.style.opacity = isRunning ? "0.5" : "1";
  settingsPanel.style.pointerEvents = isRunning ? "none" : "auto";
  settingsBtn.disabled = isRunning;
}

function toggleSettings() {
  const open = settingsPanel.hidden;
  settingsPanel.hidden = !open;
  settingsBtn.setAttribute("aria-expanded", String(open));
}


function connectSocket() {
  const protocol = window.location.protocol === "https:" ? "wss" : "ws";
  socket = new WebSocket(`${protocol}://${window.location.host}/ws`);

  socket.addEventListener("open", () => {
    setStatus("Ready");
  });

  socket.addEventListener("close", () => {
    setRunning(false);
    removeTyping();
    setStatus("Disconnected", "error");
  });

  socket.addEventListener("message", (event) => {
    handleMessage(JSON.parse(event.data));
  });

  socket.addEventListener("error", () => {
    setStatus("Connection error", "error");
  });
}

function handleMessage(data) {
  switch (data.type) {
    case "started":
      botAActualName = data.bot_a.name;
      botBActualName = data.bot_b.name;
      setStatus(`${data.bot_a.name} and ${data.bot_b.name}`, "live");
      break;
    case "turn":
      removeTyping();
      appendTurn(data);
      break;
    case "typing":
      showTyping(data.speaker);
      setStatus(`${data.speaker} is thinking`, "live");
      break;
    case "stopped":
      removeTyping();
      setRunning(false);
      setStatus("Stopped");
      break;
    case "error":
      removeTyping();
      setRunning(false);
      setStatus(data.message, "error");
      break;
    default:
      break;
  }
}

function appendTurn(data) {
  const empty = document.getElementById("emptyState");
  if (empty) empty.remove();

  const node = messageTemplate.content.cloneNode(true);
  const article = node.querySelector(".msg");
  article.classList.add(data.speaker === botAActualName ? "alice" : "bob");

  node.querySelector(".msg-name").textContent = data.speaker;
  node.querySelector(".msg-model").textContent = data.model;
  node.querySelector(".msg-body").textContent = data.content;

  chatFeed.appendChild(node);
  chatFeed.scrollTop = chatFeed.scrollHeight;
}

function showTyping(speaker) {
  removeTyping();
  const node = typingTemplate.content.cloneNode(true);
  const indicator = node.querySelector(".typing");
  indicator.id = "liveTyping";
  node.querySelector(".typing-text").textContent = `${speaker} is typing`;
  chatFeed.appendChild(node);
  chatFeed.scrollTop = chatFeed.scrollHeight;
}

function removeTyping() {
  document.getElementById("liveTyping")?.remove();
}

function startChat() {
  if (!socket || socket.readyState !== WebSocket.OPEN) {
    setStatus("Not connected", "error");
    return;
  }

  chatFeed.innerHTML = "";
  setRunning(true);
  setStatus("Starting", "live");

  socket.send(
    JSON.stringify({
      type: "start",
      seed: seedInput.value.trim(),
      bot_a_name: botAName.value.trim() || "Alice",
      bot_b_name: botBName.value.trim() || "Bob",
      bot_a_model: botAModel.value,
      bot_b_model: botBModel.value,
      delay: Number(delayInput.value) || 0,
    })
  );
}

function stopChat() {
  if (socket?.readyState === WebSocket.OPEN) {
    socket.send(JSON.stringify({ type: "stop" }));
  }
  setRunning(false);
  removeTyping();
  setStatus("Stopping");
}

async function loadModels() {
  try {
    const response = await fetch("/api/models");
    const data = await response.json();
    const allModels = data.models?.length ? data.models : ["qwen2.5:3b"];
    const qwenModels = allModels.filter((model) =>
      model.toLowerCase().includes("qwen")
    );
    const models = qwenModels.length ? qwenModels : allModels;

    for (const select of [botAModel, botBModel]) {
      select.innerHTML = "";
      for (const model of models) {
        const option = document.createElement("option");
        option.value = model;
        option.textContent = model;
        select.appendChild(option);
      }
    }

    botAModel.value = models.includes("qwen2.5:3b") ? "qwen2.5:3b" : models[0];
    botBModel.value = models.includes("qwen2.5:1.5b")
      ? "qwen2.5:1.5b"
      : models.includes("qwen2.5:3b")
        ? "qwen2.5:3b"
        : models[Math.min(1, models.length - 1)];

    if (data.error) {
      setStatus("Ollama offline", "error");
    }
  } catch {
    setStatus("Could not load models", "error");
  }
}

startBtn.addEventListener("click", startChat);
stopBtn.addEventListener("click", stopChat);
settingsBtn.addEventListener("click", toggleSettings);

loadModels();
connectSocket();
