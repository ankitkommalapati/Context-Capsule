const API_BASE = "http://127.0.0.1:8000";

const els = {
  backendStatus: document.getElementById("backendStatus"),
  refreshCapsules: document.getElementById("refreshCapsules"),
  capsuleSelect: document.getElementById("capsuleSelect"),
  loadCapsule: document.getElementById("loadCapsule"),
  newCapsuleName: document.getElementById("newCapsuleName"),
  newCapsuleGoal: document.getElementById("newCapsuleGoal"),
  createCapsule: document.getElementById("createCapsule"),
  manualContext: document.getElementById("manualContext"),
  saveManual: document.getElementById("saveManual"),
  saveSelection: document.getElementById("saveSelection"),
  extractChat: document.getElementById("extractChat"),
  fileInput: document.getElementById("fileInput"),
  uploadFiles: document.getElementById("uploadFiles"),
  importClaude: document.getElementById("importClaude"),
  userGoal: document.getElementById("userGoal"),
  currentState: document.getElementById("currentState"),
  importantDecisions: document.getElementById("importantDecisions"),
  openTasks: document.getElementById("openTasks"),
  knownProblems: document.getElementById("knownProblems"),
  stylePreferences: document.getElementById("stylePreferences"),
  saveState: document.getElementById("saveState"),
  summarize: document.getElementById("summarize"),
  generateHandoff: document.getElementById("generateHandoff"),
  copyHandoff: document.getElementById("copyHandoff"),
  handoffOutput: document.getElementById("handoffOutput"),
  markdownExport: document.getElementById("markdownExport"),
  jsonExport: document.getElementById("jsonExport"),
  zipExport: document.getElementById("zipExport"),
  versionList: document.getElementById("versionList"),
  message: document.getElementById("message"),
};

let activeCapsule = null;

function setMessage(text, isError = false) {
  els.message.textContent = text;
  els.message.classList.toggle("error", isError);
}

async function api(path, options = {}) {
  const response = await fetch(`${API_BASE}${path}`, {
    headers: options.body instanceof FormData ? undefined : { "Content-Type": "application/json" },
    ...options,
  });
  if (!response.ok) {
    let detail = response.statusText;
    try {
      const body = await response.json();
      detail = body.detail || detail;
    } catch {
      detail = await response.text();
    }
    throw new Error(detail);
  }
  return response.json();
}

function linesFromTextarea(element) {
  return element.value
    .split("\n")
    .map((line) => line.trim())
    .filter(Boolean);
}

function fillCapsule(capsule) {
  activeCapsule = capsule;
  chrome.storage.local.set({ activeCapsuleId: capsule.id });
  els.userGoal.value = capsule.user_goal || "";
  els.currentState.value = capsule.current_state || "";
  els.importantDecisions.value = (capsule.important_decisions || []).join("\n");
  els.openTasks.value = (capsule.open_tasks || []).join("\n");
  els.knownProblems.value = (capsule.known_problems || []).join("\n");
  els.stylePreferences.value = (capsule.style_preferences || []).join("\n");
  updateExportLinks(capsule.id);
  loadVersions();
}

function updateExportLinks(capsuleId) {
  els.markdownExport.href = `${API_BASE}/capsules/${capsuleId}/export.md`;
  els.jsonExport.href = `${API_BASE}/capsules/${capsuleId}/export.json`;
  els.zipExport.href = `${API_BASE}/capsules/${capsuleId}/export.zip`;
}

function selectedCapsuleId() {
  return activeCapsule?.id || els.capsuleSelect.value;
}

function requireCapsule() {
  const capsuleId = selectedCapsuleId();
  if (!capsuleId) {
    throw new Error("Create or select a capsule first.");
  }
  return capsuleId;
}

async function refreshCapsules() {
  const capsules = await api("/capsules");
  els.capsuleSelect.innerHTML = "";
  for (const capsule of capsules) {
    const option = document.createElement("option");
    option.value = capsule.id;
    option.textContent = capsule.name;
    els.capsuleSelect.appendChild(option);
  }
  const { activeCapsuleId } = await chrome.storage.local.get("activeCapsuleId");
  if (activeCapsuleId && capsules.some((capsule) => capsule.id === activeCapsuleId)) {
    els.capsuleSelect.value = activeCapsuleId;
    await loadCapsule(activeCapsuleId);
  } else if (capsules.length > 0) {
    els.capsuleSelect.value = capsules[0].id;
    await loadCapsule(capsules[0].id);
  }
}

async function checkBackend() {
  try {
    await api("/");
    els.backendStatus.textContent = "Backend connected";
    await refreshCapsules();
  } catch (error) {
    els.backendStatus.textContent = "Backend unavailable";
    setMessage("Start FastAPI at http://127.0.0.1:8000 before using the extension.", true);
  }
}

async function loadCapsule(capsuleId = els.capsuleSelect.value) {
  if (!capsuleId) return;
  const capsule = await api(`/capsules/${capsuleId}`);
  fillCapsule(capsule);
}

async function captureContext(source, content, title = null, url = null) {
  const capsuleId = requireCapsule();
  if (!content.trim()) {
    throw new Error("There is no context to save.");
  }
  const capsule = await api("/context", {
    method: "POST",
    body: JSON.stringify({ capsule_id: capsuleId, source, content, title, url }),
  });
  fillCapsule(capsule);
  setMessage("Context saved.");
}

async function getActiveTab() {
  const [tab] = await chrome.tabs.query({ active: true, currentWindow: true });
  if (!tab?.id) {
    throw new Error("No active tab found.");
  }
  return tab;
}

async function runInActiveTab(func) {
  const tab = await getActiveTab();
  const [result] = await chrome.scripting.executeScript({ target: { tabId: tab.id }, func });
  return { tab, value: result.result };
}

function extractSelectionFromPage() {
  return window.getSelection()?.toString() || "";
}

function extractConversationFromPage() {
  function visibleText(node) {
    return node?.innerText?.replace(/\n{3,}/g, "\n\n").trim() || "";
  }

  function roleFromClaudeNode(node) {
    const label = node.getAttribute("aria-label") || node.getAttribute("data-testid") || "";
    const text = label.toLowerCase();
    if (text.includes("human") || text.includes("user")) return "user";
    if (text.includes("assistant") || text.includes("claude")) return "assistant";
    const nearby = node.closest("[data-testid], [aria-label], article, [role='article']");
    const nearbyLabel = nearby?.getAttribute("aria-label") || nearby?.getAttribute("data-testid") || "";
    const nearbyText = nearbyLabel.toLowerCase();
    if (nearbyText.includes("human") || nearbyText.includes("user")) return "user";
    if (nearbyText.includes("assistant") || nearbyText.includes("claude")) return "assistant";
    return "message";
  }

  function extractClaudeConversation() {
    const claudeSelectors = [
      "[data-testid='user-message']",
      "[data-testid='assistant-message']",
      "[data-testid*='message']",
      "[data-testid*='conversation']",
      ".font-claude-message",
      "[class*='font-claude-message']",
      "[class*='whitespace-pre-wrap']",
      "article",
      "[role='article']"
    ];
    const nodes = [];
    const seenNodes = new Set();
    for (const selector of claudeSelectors) {
      for (const node of document.querySelectorAll(selector)) {
        if (seenNodes.has(node)) continue;
        const text = visibleText(node);
        if (text.length < 8) continue;
        seenNodes.add(node);
        nodes.push({ node, text, role: roleFromClaudeNode(node) });
      }
    }

    const filtered = [];
    for (const candidate of nodes) {
      const isParentDuplicate = nodes.some(
        (other) =>
          other !== candidate &&
          other.node.contains(candidate.node) &&
          other.text.includes(candidate.text) &&
          other.text.length < candidate.text.length * 2.5
      );
      if (!isParentDuplicate) filtered.push(candidate);
    }

    const chunks = [];
    const seenText = new Set();
    for (const item of filtered) {
      const normalized = item.text.replace(/\s+/g, " ").slice(0, 1000);
      if (seenText.has(normalized)) continue;
      seenText.add(normalized);
      chunks.push(`[claude:${item.role}]\n${item.text}`);
    }

    const projectBits = [];
    for (const selector of ["[data-testid*='project']", "[href*='/project/']", "[aria-label*='Project']"]) {
      for (const node of document.querySelectorAll(selector)) {
        const text = visibleText(node);
        if (text && text.length > 4 && text.length < 2000) projectBits.push(text);
      }
    }

    return {
      chunks,
      projectContext: [...new Set(projectBits)].slice(0, 12),
    };
  }

  const isClaude = location.hostname.includes("claude.ai");
  if (isClaude) {
    const claude = extractClaudeConversation();
    if (claude.chunks.length) {
      const projectContext = claude.projectContext.length
        ? `# Claude Project / Page Context\n${claude.projectContext.join("\n\n")}\n\n`
        : "";
      return {
        title: document.title,
        url: location.href,
        content: `${projectContext}# Loaded Claude Conversation\n${claude.chunks.join("\n\n---\n\n")}`.slice(0, 250000),
      };
    }
  }

  const selectors = [
    "[data-message-author-role]",
    "[data-testid^='conversation-turn']",
    "[data-testid='user-message']",
    ".font-claude-message",
    "article",
    "[role='article']",
    "[data-message-id]",
    ".message"
  ];

  const chunks = [];
  const seen = new Set();
  for (const selector of selectors) {
    for (const node of document.querySelectorAll(selector)) {
      const text = node.innerText?.trim();
      if (!text || text.length < 12 || seen.has(text)) continue;
      seen.add(text);
      const role = node.getAttribute("data-message-author-role") || node.getAttribute("data-testid") || selector;
      chunks.push(`[${role}]\n${text}`);
    }
    if (chunks.length >= 2) break;
  }

  const content = chunks.length ? chunks.join("\n\n---\n\n") : document.body.innerText?.trim() || "";
  return {
    title: document.title,
    url: location.href,
    content: content.slice(0, 250000),
  };
}

async function loadVersions() {
  const capsuleId = selectedCapsuleId();
  if (!capsuleId) return;
  const versions = await api(`/capsules/${capsuleId}/versions`);
  els.versionList.innerHTML = "";
  for (const version of versions.slice(-8).reverse()) {
    const li = document.createElement("li");
    li.textContent = `v${version.version}`;
    els.versionList.appendChild(li);
  }
}

els.refreshCapsules.addEventListener("click", async () => {
  try {
    await refreshCapsules();
    setMessage("Capsules refreshed.");
  } catch (error) {
    setMessage(error.message, true);
  }
});

els.loadCapsule.addEventListener("click", async () => {
  try {
    await loadCapsule();
    setMessage("Capsule loaded.");
  } catch (error) {
    setMessage(error.message, true);
  }
});

els.createCapsule.addEventListener("click", async () => {
  try {
    const name = els.newCapsuleName.value.trim();
    if (!name) throw new Error("Enter a capsule name.");
    const capsule = await api("/capsules", {
      method: "POST",
      body: JSON.stringify({ name, user_goal: els.newCapsuleGoal.value.trim() }),
    });
    els.newCapsuleName.value = "";
    els.newCapsuleGoal.value = "";
    await refreshCapsules();
    els.capsuleSelect.value = capsule.id;
    fillCapsule(capsule);
    setMessage("Capsule created.");
  } catch (error) {
    setMessage(error.message, true);
  }
});

els.saveManual.addEventListener("click", async () => {
  try {
    await captureContext("manual-paste", els.manualContext.value);
    els.manualContext.value = "";
  } catch (error) {
    setMessage(error.message, true);
  }
});

els.saveSelection.addEventListener("click", async () => {
  try {
    const { tab, value } = await runInActiveTab(extractSelectionFromPage);
    await captureContext("selected-text", value, tab.title, tab.url);
  } catch (error) {
    setMessage(error.message, true);
  }
});

els.extractChat.addEventListener("click", async () => {
  try {
    const { value } = await runInActiveTab(extractConversationFromPage);
    await captureContext("page-extraction", value.content, value.title, value.url);
  } catch (error) {
    setMessage(error.message, true);
  }
});

els.uploadFiles.addEventListener("click", async () => {
  try {
    const capsuleId = requireCapsule();
    if (!els.fileInput.files.length) throw new Error("Choose at least one file.");
    for (const file of els.fileInput.files) {
      const form = new FormData();
      form.append("file", file);
      const response = await fetch(`${API_BASE}/capsules/${capsuleId}/files`, { method: "POST", body: form });
      if (!response.ok) throw new Error(await response.text());
      fillCapsule(await response.json());
    }
    els.fileInput.value = "";
    setMessage("Files uploaded.");
  } catch (error) {
    setMessage(error.message, true);
  }
});

els.importClaude.addEventListener("click", async () => {
  try {
    const capsuleId = requireCapsule();
    if (!els.fileInput.files.length) throw new Error("Choose a Claude export file or ZIP first.");
    if (els.fileInput.files.length > 1) throw new Error("Import one Claude export at a time.");
    const form = new FormData();
    form.append("file", els.fileInput.files[0]);
    setMessage("Importing Claude export and summarizing with Groq...");
    const response = await fetch(`${API_BASE}/capsules/${capsuleId}/imports/claude`, { method: "POST", body: form });
    if (!response.ok) throw new Error(await response.text());
    const result = await response.json();
    fillCapsule(result.capsule);
    els.fileInput.value = "";
    setMessage(
      `Claude import summarized: ${result.import.conversations_count} conversations, ${result.import.projects_count} projects.`
    );
  } catch (error) {
    setMessage(error.message, true);
  }
});

els.saveState.addEventListener("click", async () => {
  try {
    const capsuleId = requireCapsule();
    const capsule = await api(`/capsules/${capsuleId}`, {
      method: "PATCH",
      body: JSON.stringify({
        user_goal: els.userGoal.value,
        current_state: els.currentState.value,
        important_decisions: linesFromTextarea(els.importantDecisions),
        open_tasks: linesFromTextarea(els.openTasks),
        known_problems: linesFromTextarea(els.knownProblems),
        style_preferences: linesFromTextarea(els.stylePreferences),
      }),
    });
    fillCapsule(capsule);
    setMessage("State saved.");
  } catch (error) {
    setMessage(error.message, true);
  }
});

els.summarize.addEventListener("click", async () => {
  try {
    const capsuleId = requireCapsule();
    setMessage("Summarizing with Groq...");
    const capsule = await api(`/capsules/${capsuleId}/summarize`, {
      method: "POST",
      body: JSON.stringify({ include_raw_context: true }),
    });
    fillCapsule(capsule);
    setMessage("Capsule summarized.");
  } catch (error) {
    setMessage(error.message, true);
  }
});

els.generateHandoff.addEventListener("click", async () => {
  try {
    const capsuleId = requireCapsule();
    const handoff = await api(`/capsules/${capsuleId}/handoff`);
    els.handoffOutput.value = handoff.markdown;
    setMessage("Handoff generated.");
  } catch (error) {
    setMessage(error.message, true);
  }
});

els.copyHandoff.addEventListener("click", async () => {
  try {
    await navigator.clipboard.writeText(els.handoffOutput.value);
    setMessage("Handoff copied.");
  } catch (error) {
    setMessage(error.message, true);
  }
});

checkBackend();
