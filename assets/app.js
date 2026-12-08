(function(){
  "use strict";
  var store = {
    get: function(k, d){ try { var v = localStorage.getItem(k); return v === null ? d : JSON.parse(v); } catch(e){ return d; } },
    set: function(k, v){ try { localStorage.setItem(k, JSON.stringify(v)); } catch(e){} }
  };

  /* ---------- 재생 ---------- */
  var audio = new Audio();
  audio.preload = "none";
  var rate = store.get("jp-rate", 1);
  var voice = store.get("jp-voice", "f");
  function setVoice(v){
    voice = v; store.set("jp-voice", v);
    document.querySelectorAll(".voice button").forEach(function(b){
      var on = b.dataset.voice === v;
      b.classList.toggle("on", on);
      b.setAttribute("aria-pressed", on ? "true" : "false");
    });
  }
  var current = null, queue = [], queueBtn = null;

  function setRate(r){
    rate = r; store.set("jp-rate", r);
    document.querySelectorAll(".speed button").forEach(function(b){
      b.classList.toggle("on", parseFloat(b.dataset.rate) === r);
      b.setAttribute("aria-pressed", parseFloat(b.dataset.rate) === r ? "true" : "false");
    });
  }
  function clearPlaying(){
    if (current){ current.classList.remove("playing"); if (current.parentNode) current.parentNode.classList.remove("speaking"); }
    current = null;
  }
  function play(btn, onEnd){
    clearPlaying();
    current = btn;
    btn.classList.add("playing");
    btn.parentNode.classList.add("speaking");
    audio.src = "audio/" + voice + "/" + btn.dataset.a + ".mp3";
    audio.playbackRate = rate;
    if ("preservesPitch" in audio) audio.preservesPitch = true;
    audio.onended = function(){ clearPlaying(); if (onEnd) setTimeout(onEnd, 450); };
    audio.onerror = function(){ btn.classList.add("err"); clearPlaying(); if (onEnd) onEnd(); };
    var p = audio.play();
    if (p && p.catch) p.catch(function(){});
  }
  function stopQueue(){
    queue = [];
    if (queueBtn){ queueBtn.classList.remove("on"); queueBtn.textContent = "▶ 표 전체 연속 듣기"; queueBtn = null; }
  }
  function next(){
    if (!queue.length){ stopQueue(); return; }
    var b = queue.shift();
    b.scrollIntoView({block:"nearest", behavior:"smooth"});
    play(b, next);
  }

  document.addEventListener("click", function(e){
    var b = e.target.closest(".play");
    if (b){
      e.preventDefault();
      if (current === b && !audio.paused){ audio.pause(); clearPlaying(); stopQueue(); return; }
      stopQueue(); play(b); return;
    }
    var all = e.target.closest(".play-all");
    if (all){
      if (queueBtn === all){ audio.pause(); clearPlaying(); stopQueue(); return; }
      stopQueue();
      var wrap = all.nextElementSibling;
      // 각 행의 첫 번째 일본어(대개 '일본어' 열)만 차례로 재생
      var rows = wrap.querySelectorAll("tbody tr");
      rows.forEach(function(tr){
        var first = tr.querySelector(".play");
        if (first) queue.push(first);
      });
      queueBtn = all; all.classList.add("on"); all.textContent = "■ 연속 듣기 멈추기";
      next(); return;
    }
    var vb = e.target.closest(".voice button");
    if (vb){ setVoice(vb.dataset.voice); return; }
    var sp = e.target.closest(".speed button");
    if (sp){ setRate(parseFloat(sp.dataset.rate)); audio.playbackRate = rate; return; }
    var ans = e.target.closest(".answer");
    if (ans && !ans.classList.contains("shown")){ ans.classList.add("shown"); return; }
  });
  document.addEventListener("keydown", function(e){
    var ans = e.target.closest && e.target.closest(".answer");
    if (ans && (e.key === "Enter" || e.key === " ")){ e.preventDefault(); ans.classList.add("shown"); }
  });
  setRate(rate);
  setVoice(voice);

  /* ---------- 모바일 목차 ---------- */
  var menuBtn = document.getElementById("menuBtn");
  if (menuBtn) menuBtn.addEventListener("click", function(){
    var open = document.body.classList.toggle("nav-open");
    menuBtn.setAttribute("aria-expanded", open ? "true" : "false");
  });
  document.getElementById("main").addEventListener("click", function(){ document.body.classList.remove("nav-open"); });
  var on = document.querySelector(".side-link.on");
  if (on && on.scrollIntoView) on.scrollIntoView({block:"center"});

  /* ---------- 진도 ---------- */
  var done = store.get("jp-done", {});
  function paintDone(){
    document.querySelectorAll("[data-s]").forEach(function(a){ a.classList.toggle("done", !!done[a.dataset.s]); });
    document.querySelectorAll(".done-btn").forEach(function(b){
      var d = !!done[b.dataset.done];
      b.classList.toggle("on", d);
      b.textContent = d ? "✓ 완료한 회차 (다시 누르면 취소)" : "이 회차 완료로 표시";
    });
    document.querySelectorAll(".pc-bar").forEach(function(bar){
      var f = +bar.dataset.from, t = +bar.dataset.to, n = 0;
      for (var i = f; i <= t; i++) if (done[i]) n++;
      bar.firstElementChild.style.width = (n / (t - f + 1) * 100) + "%";
    });
    var cnt = Object.keys(done).filter(function(k){ return done[k]; }).length;
    var line = document.getElementById("progressLine");
    if (line) line.textContent = cnt ? ("완료한 회차: 78회 중 " + cnt + "회") : "";
    var resume = document.getElementById("resumeBtn");
    if (resume){
      var last = store.get("jp-last", 0);
      if (last){ resume.href = "s" + String(last).padStart(2, "0") + ".html"; resume.textContent = "제" + last + "회 이어서 공부하기"; }
    }
  }
  document.addEventListener("click", function(e){
    var b = e.target.closest(".done-btn");
    if (!b) return;
    var k = b.dataset.done;
    if (done[k]) delete done[k]; else done[k] = true;
    store.set("jp-done", done); paintDone();
  });
  var sess = document.querySelector("[data-session]");
  if (sess) store.set("jp-last", +sess.dataset.session);
  paintDone();
})();
