const $ = (id) => document.getElementById(id);
let token = "";
let role = "";
let generation = 0;

function element(tag, text, className) {
  const node = document.createElement(tag);
  node.textContent = text;
  if (className) node.className = className;
  return node;
}

async function api(path, body) {
  const response = await fetch("/api/" + path, {
    method: body === undefined ? "GET" : "POST",
    headers: { Authorization: "Bearer " + token, "Content-Type": "application/json" },
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  const payload = await response.json();
  if (!response.ok) {
    throw new Error(typeof payload.detail === "string" ? payload.detail : "Check the request details and try again.");
  }
  return payload;
}

async function run(buttons, message, action) {
  buttons.forEach((button) => { button.disabled = true; });
  const current = generation;
  $("status").textContent = message;
  try {
    await action(current);
  } catch (error) {
    if (current === generation) $("status").textContent = error.message;
  } finally {
    buttons.forEach((button) => { button.disabled = false; });
  }
}

function button(label, listener, secondary = false) {
  const node = element("button", label, secondary ? "secondary" : "");
  node.type = "button";
  node.addEventListener("click", listener);
  return node;
}

function requestCard(ticket) {
  const card = element("article", "");
  const heading = element("h3", "Request " + ticket.id);
  const state = element("span", ticket.state, "chip");
  heading.append(" ", state);
  card.append(heading, element("p", ticket.text),
    element("p", "Suggested queue · " + ticket.suggested_queue + " · " +
      Math.round(ticket.confidence * 100) + "% model confidence", "muted"));
  if (ticket.queue) card.append(element("p", "Assigned queue · " + ticket.queue));
  if (ticket.draft) {
    card.append(element("h4", "Response draft"), element("p", ticket.draft.text));
    if (ticket.draft.action) {
      const action = ticket.draft.action === "search_runbooks" ? "Runbook search" : "Manual review";
      card.append(element("p", "Assistant action · " + action, "muted"));
    }
    if (ticket.draft.citations.length) {
      const sources = element("ul", "", "records");
      for (const source of ticket.draft.citations) {
        sources.append(element("li", source.title + " · " + source.source + " v" + source.version));
      }
      card.append(sources);
    }
  }
  const action = (suffix, body, controls, message) => run(controls, message, async (current) => {
    await api("tickets/" + ticket.id + "/" + suffix, body);
    if (current === generation) await refresh("Request updated.", current);
  });
  if (ticket.state === "open") {
    const draft = button("Draft response", () => action("draft", {}, [draft], "Finding runbook evidence…"));
    card.append(draft);
  }
  if (ticket.state === "review" && role === "reviewer") {
    const select = element("select", "");
    for (const queue of ["access", "device", "software", "network"]) {
      select.append(element("option", queue));
    }
    select.value = ticket.suggested_queue === "manual" ? "" : ticket.suggested_queue;
    const label = element("label", "Assign queue");
    label.append(select);
    const approve = button("Approve", () => {
      if (!select.value) {
        $("status").textContent = "Choose an assignment queue first.";
        select.focus();
        return;
      }
      action("decision", { decision: "approved", queue: select.value }, [approve, reject], "Approving…");
    });
    const reject = button("Reject", () => action("decision", { decision: "rejected" }, [approve, reject], "Rejecting…"), true);
    const actions = element("div", "", "actions");
    actions.append(label, approve, reject);
    card.append(actions);
  }
  return card;
}

async function refresh(message, current) {
  const [tickets, summary] = await Promise.all([api("tickets"), api("summary")]);
  if (current !== generation) return;
  $("tickets").replaceChildren(...(tickets.length ? tickets.map(requestCard) : [element("p", "No requests yet.", "muted")]));
  $("summary").replaceChildren(...(summary.length ? summary.map((row) =>
    element("li", row.queue + " · " + row.state + " · " + row.tickets)) : [element("li", "No queue activity yet.")]));
  $("status").textContent = message;
}

$("login").addEventListener("submit", (event) => {
  event.preventDefault();
  const form = event.currentTarget;
  run([form.querySelector("button")], "Connecting…", async (current) => {
    token = $("token").value;
    role = (await api("session")).role;
    await refresh("Connected as " + role + ".", current);
    $("token").value = "";
    $("role").textContent = role;
    form.hidden = true;
    $("session").hidden = false;
    $("desk").hidden = false;
    $("description").focus();
  });
});

$("disconnect").addEventListener("click", () => {
  generation += 1;
  token = "";
  role = "";
  $("status").textContent = "Disconnected.";
  $("desk").hidden = true;
  $("session").hidden = true;
  $("login").hidden = false;
  for (const id of ["tickets", "summary"]) $(id).replaceChildren();
  $("intake").reset();
  $("token").focus();
});

$("intake").addEventListener("submit", (event) => {
  event.preventDefault();
  const form = event.currentTarget;
  run([form.querySelector("button")], "Saving request…", async (current) => {
    await api("tickets", Object.fromEntries(new FormData(form)));
    if (current === generation) {
      form.reset();
      await refresh("Request saved.", current);
    }
  });
});
