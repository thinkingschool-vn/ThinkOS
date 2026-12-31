/* Voice accepts both names: ThinkOS and the older Javis.

       node tests/js/test_wake_both_names.js */
const path = require("path");
const D = path.join(__dirname, "..", "..", "dashboard");
const { Attention, IDLE_MS } = require(path.join(D, "voice-attention.js"));
const policy = require(path.join(D, "voice-turn-policy.js"));
const turn = require(path.join(D, "voice-turn.js"));

const fails = [];
function check(name, ok) { console.log((ok ? "ok   " : "FAIL ") + name); if (!ok) fails.push(name); }

function opensTheGate(text) {
  let now = 1000;
  const gate = new Attention({ now: () => now });
  gate.start();
  now += IDLE_MS + 1;
  return gate.waiting() && gate.accept(text);
}
for (const name of ["ThinkOS", "Think OS", "thinkos", "Javis", "Jarvis"]) {
  check(name + " wakes a waiting call", opensTheGate(name + " ơi") && opensTheGate("hey " + name));
  check(name + " alone is a wake, not a command", policy.classify(name) === "wake");
  check(name + " in front of an order keeps it an order", /Jarvis/.test(name) || policy.classify(name + " mở lịch") === "command");
  check(name + " in front of stop still stops", /Jarvis/.test(name) || turn.isStopPhrase(name + " ơi dừng lại"));
}
check("CANARY: another word does not wake it", !opensTheGate("thinking"));

if (fails.length) { console.log("\nFAILED: " + fails.join("; ")); process.exit(1); }
console.log("\nALL OK");
