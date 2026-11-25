const { JSDOM } = require("jsdom");
const fs = require("fs");
const dom = new JSDOM(`<!doctype html><body></body>`, { runScripts: "outside-only" });
const w = dom.window;
w.eval(fs.readFileSync(process.argv[2], "utf8"));
const models = [
  { id: "jour", name: "Journée", abbr: "J", color: "#1e88e5", label: "Journée (J) 08:00-17:00", worked_minutes: 450 },
  { id: "rtt", name: "RTT", abbr: "R", color: "#43a047", label: "RTT (R)", worked_minutes: 0 },
];
const calls = [];
const days = { "2026-12-03": "jour" };
let fetched = null;
w.URL.createObjectURL = () => "blob:x";
w.URL.revokeObjectURL = () => {};
const hass = {
  fetchWithAuth: async (url) => {
    fetched = url;
    return { ok: true, blob: async () => new w.Blob(["%PDF"]) };
  },
  locale: { language: "fr" },
  callWS: async (msg) => {
    calls.push(msg);
    if (msg.type === "shift_planner/list") return [{ entry_id: "e1", title: "Alex", models }];
    if (msg.type === "shift_planner/month") return { days: { ...days }, holidays: { "2026-12-25": "Noël" }, models };
    if (msg.type === "shift_planner/set_days") return null;
    if (msg.type === "shift_planner/apply_cycle") return { days: 31 };
  },
};
(async () => {
  const card = w.document.createElement("shift-planner-card");
  w.document.body.appendChild(card);
  card.setConfig({});
  card._year = 2026; card._month = 12;
  card.hass = hass;
  await new Promise((r) => setTimeout(r, 50));
  const root = card.shadowRoot;
  const q = (s) => root.querySelector(s);
  console.log("title:", q(".title").textContent, "| month:", q(".month").textContent);
  console.log("cells:", root.querySelectorAll(".cell[data-date]").length);
  console.log("3 dec badge:", q('[data-date="2026-12-03"] .badge').textContent);
  console.log("25 dec holiday:", q('[data-date="2026-12-25"] .badge').className, q('[data-date="2026-12-25"]').title);
  // tap 4 dec with selected 'jour'
  q('[data-date="2026-12-04"]').click();
  await new Promise((r) => setTimeout(r, 20));
  console.log("set_days:", JSON.stringify(calls.find((c) => c.type === "shift_planner/set_days")));
  console.log("4 dec badge:", q('[data-date="2026-12-04"] .badge').textContent, "| worked:", q(".foot b").textContent);
  // tap again clears
  q('[data-date="2026-12-04"]').click();
  await new Promise((r) => setTimeout(r, 20));
  console.log("clear:", JSON.stringify(calls.filter((c) => c.type === "shift_planner/set_days")[1].model_id));
  // cycle mode
  q('[data-mode="cycle"]').click();
  q('[data-tool="jour"]').click(); q('[data-tool="jour"]').click(); q('[data-tool="__empty__"]').click(); q('[data-tool="rtt"]').click();
  console.log("seq:", [...root.querySelectorAll(".step")].map((e) => e.textContent).join(","));
  const s = q('input[data-field="start"]'); s.value = "2026-12-01"; s.dispatchEvent(new w.Event("change"));
  const e = q('input[data-field="end"]'); e.value = "2026-12-31"; e.dispatchEvent(new w.Event("change"));
  q('[data-act="apply"]').click();
  console.log("confirm btn:", q('[data-act="apply"]').textContent);
  q('[data-act="apply"]').click();
  await new Promise((r) => setTimeout(r, 30));
  console.log("anchor (1/12 = mardi → lundi 30/11):", calls.find((c) => c.type === "shift_planner/apply_cycle").anchor);
  console.log("cycle call:", JSON.stringify(calls.find((c) => c.type === "shift_planner/apply_cycle")));
  console.log("msg:", q(".ok")?.textContent);
  console.log("tap in cycle mode ignored:", (q('[data-date="2026-12-10"]').click(), calls.filter((c) => c.type === "shift_planner/set_days").length === 2));
  q('[data-act="pdf"]').click();
  await new Promise((r) => setTimeout(r, 20));
  console.log("pdf fetch:", fetched);
  process.exit(0);
})();
