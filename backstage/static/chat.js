"use strict";

const form = document.querySelector("#chat-form");
const conversation = document.querySelector("#conversation");
const message = document.querySelector("#message");
const send = document.querySelector("#send");
const status = document.querySelector("#status");
const suggestions = document.querySelector("#suggestions");
const followUp = document.querySelector("#follow-up");
const transfer = suggestions.querySelector("button[data-prompt]").dataset.prompt;
const liveDemo = document.documentElement.dataset.demo === "live";
if (liveDemo) {
  message.readOnly = true;
  message.placeholder = "Choose a preset question above";
  document.querySelector('label[for="message"]').textContent = "Live demo · preset questions only";
}
let revision = 0;
let conversationId = null;
let stale = false;
let busy = false;
const acceptHint = document.querySelector("#accept-suggestion");
const defaultPlaceholder = message.placeholder;
const asked = [];
let suggestion = null;
// Replies to any request older than this are ignored.
let suggestionRequest = 0;

function showSuggestion() {
  if (liveDemo) return;
  message.placeholder = suggestion || defaultPlaceholder;
  acceptHint.hidden = !suggestion || message.value !== "";
  if (acceptHint.hidden) message.removeAttribute("aria-describedby");
  else message.setAttribute("aria-describedby", acceptHint.id);
}

function dropSuggestion() {
  suggestionRequest += 1;
  suggestion = null;
  showSuggestion();
}

function acceptSuggestion() {
  message.value = suggestion;
  message.focus();
  message.setSelectionRange(message.value.length, message.value.length);
  showSuggestion();
}

async function requestSuggestion() {
  if (liveDemo || stale) return;
  const request = ++suggestionRequest;
  try {
    const response = await fetch("/api/suggestion", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ asked, revision, conversation: conversationId }),
      signal: AbortSignal.timeout(6000),
    });
    const result = await response.json();
    if (request !== suggestionRequest || !response.ok || typeof result.suggestion !== "string") return;
    suggestion = result.suggestion;
    showSuggestion();
  } catch {
    // The chat works without a suggestion.
  }
}

function element(tag, text, className) {
  const item = document.createElement(tag);
  if (text !== undefined) item.textContent = text;
  if (className) item.className = className;
  return item;
}

function evidence(title, sources) {
  const details = element("details");
  details.append(element("summary", title));
  const list = element("ul");
  for (const source of sources) {
    const entry = element("li");
    entry.append(element("strong", source.id), document.createTextNode(" · " + source.extract));
    list.append(entry);
  }
  details.append(list);
  return details;
}

function addTurn(speaker, value, result) {
  const turn = element("article", undefined, result ? "turn assistant" : "turn visitor");
  turn.append(element("strong", speaker, "speaker"), element("p", value));
  if (result?.timeline?.length) {
    const timeline = element("ol", undefined, "timeline");
    timeline.setAttribute("aria-label", "Transfer timeline");
    for (const event of result.timeline) {
      const item = element("li");
      item.append(element("strong", event.time), element("span", event.label));
      timeline.append(item);
    }
    turn.append(timeline);
  }
  if (result?.sources?.length) turn.append(evidence("Sources", result.sources));
  if (result?.history?.length) turn.append(evidence("Schedule history · superseded", result.history));
  conversation.append(turn);
  conversation.scrollTop = conversation.scrollHeight;
}

form.addEventListener("submit", async (event) => {
  event.preventDefault();
  const question = message.value.trim();
  if (busy || stale || !question) return;
  busy = true;
  send.disabled = true;
  suggestions.hidden = true;
  const retryFollowUp = !followUp.hidden;
  followUp.hidden = true;
  message.value = "";
  // Cut by code point, which is how the server counts characters.
  asked.push(Array.from(question).slice(0, 200).join(""));
  if (asked.length > 10) asked.shift();
  dropSuggestion();
  status.textContent = "Checking the current records…";
  addTurn("You", question);
  try {
    const response = await fetch("/api/chat", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ message: question, revision, conversation: conversationId, turn_id: crypto.randomUUID() }),
      signal: AbortSignal.timeout(9000),
    });
    const result = await response.json();
    if (response.ok) {
      revision = result.revision;
      conversationId = result.conversation;
      followUp.hidden = !(question === transfer && result.sources?.some(source => source.id === "U03"));
    } else if (response.status === 409) {
      stale = true;
    }
    addTurn("Backstage", stale ? "This transcript is stale. Reload to start a new conversation." : result.message, result);
    if (!response.ok) message.value = question;
  } catch {
    addTurn("Backstage", "The chat is temporarily unavailable. Please try again.", {});
    message.value = question;
  } finally {
    busy = false;
    send.disabled = stale;
    if (liveDemo && !stale) suggestions.hidden = false;
    if (!stale && message.value === question && retryFollowUp) followUp.hidden = false;
    status.textContent = "";
    message.focus();
    showSuggestion();
    requestSuggestion();
  }
});

message.addEventListener("input", showSuggestion);
message.addEventListener("keydown", (event) => {
  if (event.key === "Enter" && !event.shiftKey && !event.isComposing && !liveDemo) {
    event.preventDefault();
    form.requestSubmit();
    return;
  }
  if (message.value !== "" || event.isComposing) return;
  if (event.key === "Escape") {
    dropSuggestion();
  } else if (event.key === "Tab" && suggestion
      && !event.shiftKey && !event.ctrlKey && !event.altKey && !event.metaKey) {
    event.preventDefault();
    acceptSuggestion();
  }
});
acceptHint.addEventListener("click", acceptSuggestion);

function submitPreset(event) {
  const button = event.target.closest("button[data-prompt]");
  if (!button || busy || stale) return;
  message.value = button.dataset.prompt;
  form.requestSubmit();
}

suggestions.addEventListener("click", submitPreset);
followUp.addEventListener("click", submitPreset);
requestSuggestion();
