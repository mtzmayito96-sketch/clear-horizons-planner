(function () {
  var clock = document.getElementById("timer-clock");
  var label = document.getElementById("timer-label");
  var toggle = document.getElementById("timer-toggle");
  var reset = document.getElementById("timer-reset");
  var custom = document.getElementById("timer-custom");
  var done = document.getElementById("timer-done");
  var baseTitle = document.title;

  var totalSec = 25 * 60;
  var remaining = totalSec;
  var endAt = null;
  var tick = null;

  function fmt(s) {
    var m = Math.floor(s / 60), r = s % 60;
    return (m < 10 ? "0" : "") + m + ":" + (r < 10 ? "0" : "") + r;
  }

  function render() {
    clock.textContent = fmt(remaining);
    document.title = tick ? fmt(remaining) + " · " + baseTitle : baseTitle;
  }

  function beep() {
    try {
      var Ctx = window.AudioContext || window.webkitAudioContext;
      var ctx = new Ctx();
      [0, 0.35, 0.7].forEach(function (t) {
        var o = ctx.createOscillator(), g = ctx.createGain();
        o.frequency.value = 880;
        o.connect(g); g.connect(ctx.destination);
        g.gain.setValueAtTime(0.2, ctx.currentTime + t);
        g.gain.exponentialRampToValueAtTime(0.001, ctx.currentTime + t + 0.3);
        o.start(ctx.currentTime + t); o.stop(ctx.currentTime + t + 0.3);
      });
    } catch (e) { /* sound is optional */ }
  }

  function stop() {
    if (tick) { clearInterval(tick); tick = null; }
    toggle.textContent = remaining > 0 && remaining < totalSec ? "Resume" : "Start";
    render();
  }

  function start() {
    if (remaining <= 0) remaining = totalSec;
    done.hidden = true;
    endAt = Date.now() + remaining * 1000;
    toggle.textContent = "Pause";
    tick = setInterval(function () {
      remaining = Math.max(0, Math.round((endAt - Date.now()) / 1000));
      if (remaining <= 0) {
        clearInterval(tick); tick = null;
        toggle.textContent = "Start";
        done.hidden = false;
        beep();
        render();
        return;
      }
      render();
    }, 250);
    render();
  }

  function setMinutes(min, text) {
    if (tick) { clearInterval(tick); tick = null; }
    totalSec = Math.max(1, Math.min(240, Math.round(min))) * 60;
    remaining = totalSec;
    label.textContent = text || "Focus timer";
    toggle.textContent = "Start";
    done.hidden = true;
    render();
  }

  toggle.addEventListener("click", function () { tick ? stop() : start(); });
  reset.addEventListener("click", function () { setMinutes(totalSec / 60, label.textContent); });

  document.querySelectorAll(".chip-btn").forEach(function (b) {
    b.addEventListener("click", function () { setMinutes(+b.dataset.min); });
  });
  custom.addEventListener("change", function () {
    var v = parseInt(custom.value, 10);
    if (v > 0) setMinutes(v);
  });

  document.querySelectorAll(".focus").forEach(function (b) {
    b.addEventListener("click", function () {
      setMinutes(+b.dataset.minutes, "Focus: " + b.dataset.label);
      window.scrollTo({ top: 0, behavior: "smooth" });
      start();
    });
  });

  document.querySelectorAll(".prefill").forEach(function (b) {
    b.addEventListener("click", function () {
      document.getElementById("block-label").value = b.dataset.label;
      document.getElementById("block-class").value = b.dataset.class;
      document.getElementById("block-label").focus();
    });
  });

  render();
})();
