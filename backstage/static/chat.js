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
  }
});

function submitPreset(event) {
  const button = event.target.closest("button[data-prompt]");
  if (!button || busy || stale) return;
  message.value = button.dataset.prompt;
  form.requestSubmit();
}

suggestions.addEventListener("click", submitPreset);
followUp.addEventListener("click", submitPreset);
