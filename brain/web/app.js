/* WeChat Bot web app: the phone app for iPhone (and any browser), on top of the same JSON API.
 * Everything from WeChat (names, messages) is untrusted: it only ever goes into text nodes (el()),
 * never into innerHTML. The access code stays in this browser's localStorage. */
"use strict";
(() => {
  const TOKEN_KEY = "wechatbot.token";
  const WEEK = "一二三四五六日";
  const RELATIONS = ["我", "爸爸", "妈妈", "爷爷", "奶奶", "外公", "外婆", "老公", "老婆", "儿子", "女儿",
    "哥哥", "姐姐", "弟弟", "妹妹", "朋友", "同事", "同学"];
  const TABS = [
    ["reminders", "提醒", "🔔"], ["memos", "备忘", "📝"], ["chats", "对话", "💬"],
    ["people", "联系人", "👤"], ["settings", "设置", "⚙️"],
  ];
  const S = { token: localStorage.getItem(TOKEN_KEY) || "", tab: "reminders", bot: "机器人", appName: "WeChat Bot", pages: [] };

  // A link like https://host/#token=XYZ logs in directly (the fragment never reaches the server).
  const m = location.hash.match(/token=([^&]+)/);
  if (m) {
    S.token = decodeURIComponent(m[1]);
    localStorage.setItem(TOKEN_KEY, S.token);
    history.replaceState(null, "", location.pathname);
  }

  // ------------------------------------------------------------------ DOM helpers
  function el(tag, attrs, ...kids) {
    const n = document.createElement(tag);
    for (const [k, v] of Object.entries(attrs || {})) {
      if (v == null || v === false) continue;
      if (k.startsWith("on")) n.addEventListener(k.slice(2), v);
      else if (k === "class") n.className = v;
      else if (k === "style") Object.assign(n.style, v);
      else if (k === "value") n.value = v;
      else if (k === "checked") n.checked = !!v;
      else n.setAttribute(k, v === true ? "" : v);
    }
    for (const c of kids.flat(Infinity)) {
      if (c == null || c === false) continue;
      n.append(c instanceof Node ? c : document.createTextNode(String(c)));
    }
    return n;
  }
  const clear = (n) => { while (n.firstChild) n.removeChild(n.firstChild); return n; };

  let toastTimer;
  function toast(msg) {
    const t = document.getElementById("toast");
    t.textContent = msg;
    t.classList.add("show");
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => t.classList.remove("show"), 2600);
  }

  const PALETTE = [["#FBE3E8", "#B0435F"], ["#FFEBDD", "#B2592A"], ["#DDF2EE", "#237A6B"],
    ["#E5E9FB", "#4A57A8"], ["#F3E6FA", "#8146A3"], ["#FFF4CC", "#8A6D00"]];
  function hash(s) { let h = 0; for (const ch of s) h = (h * 31 + ch.codePointAt(0)) | 0; return Math.abs(h); }
  function avatar(name, size = 42, group = false, highlight = false) {
    const [bg, fg] = highlight ? ["#D45D79", "#fff"] : PALETTE[hash(name || "?") % PALETTE.length];
    return el("div", { class: "avatar" + (group ? " group" : ""),
      style: { width: size + "px", height: size + "px", background: bg, color: fg, fontSize: Math.round(size * 0.42) + "px" } },
      [...(name || "?").trim()][0] || "?");
  }
  const tag = (text, cls = "") => el("span", { class: "tag " + cls }, text);

  // ------------------------------------------------------------------ API
  class Unauthorized extends Error {}
  async function api(method, path, body) {
    let r;
    try {
      r = await fetch("api/" + path, {
        method, cache: "no-store",
        headers: { Authorization: "Bearer " + S.token, ...(body ? { "Content-Type": "application/json" } : {}) },
        body: body ? JSON.stringify(body) : undefined,
      });
    } catch (e) {
      throw new Error("连不上服务器（Tailscale 开着吗？）");
    }
    const data = await r.json().catch(() => ({}));
    if (r.status === 401) throw new Unauthorized(data.error || "口令不对");
    if (!r.ok) throw new Error(data.error || "HTTP " + r.status);
    return data;
  }
  async function run(fn) {
    try { return await fn(); } catch (e) {
      if (e instanceof Unauthorized) { logout(e.message); return; }
      toast(e.message || "出错了");
    }
  }

  // ------------------------------------------------------------------ dates
  const pad = (n) => String(n).padStart(2, "0");
  function parseTime(s) {
    const m = /^(\d{4})-(\d{2})-(\d{2}) (\d{2}):(\d{2})/.exec(s || "");
    return m ? new Date(+m[1], m[2] - 1, +m[3], +m[4], +m[5]) : null;
  }
  const fmtApi = (d) => `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())} ${pad(d.getHours())}:${pad(d.getMinutes())}`;
  const dateStr = (d) => `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;
  const hhmm = (d) => `${pad(d.getHours())}:${pad(d.getMinutes())}`;
  const isoDay = (d) => ((d.getDay() + 6) % 7) + 1;           // Monday = 1 ... Sunday = 7
  const weekday = (n) => "周" + WEEK[n - 1];
  function sameDay(a, b) { return a.toDateString() === b.toDateString(); }
  function dayLabel(d, withWeek = true) {
    const t = new Date(), add = (n) => new Date(t.getFullYear(), t.getMonth(), t.getDate() + n);
    let base;
    if (sameDay(d, t)) base = "今天";
    else if (sameDay(d, add(1))) base = "明天";
    else if (sameDay(d, add(2))) base = "后天";
    else if (sameDay(d, add(-1))) base = "昨天";
    else base = (d.getFullYear() === t.getFullYear() ? "" : d.getFullYear() + "年") + `${d.getMonth() + 1}月${d.getDate()}日`;
    return withWeek ? `${base} ${weekday(isoDay(d))}` : base;
  }
  function shortStamp(s) {
    const d = parseTime(s);
    if (!d) return s || "";
    if (sameDay(d, new Date())) return hhmm(d);
    const y = new Date(); y.setDate(y.getDate() - 1);
    return sameDay(d, y) ? "昨天 " + hhmm(d) : dayLabel(d, false);
  }

  // ------------------------------------------------------------------ dialogs
  function dialog(build) {
    return new Promise((resolve) => {
      const close = (v) => { scrim.remove(); resolve(v); };
      const box = el("div", { class: "dialog", onclick: (e) => e.stopPropagation() });
      const scrim = el("div", { class: "scrim", onclick: () => close(null) }, box);
      build(box, close);
      document.body.append(scrim);
    });
  }
  function confirmBox(title, text, ok = "确定", danger = true) {
    return dialog((box, close) => box.append(
      el("h2", {}, title), el("div", { class: "muted" }, text),
      el("div", { class: "actions" },
        el("button", { class: "btn text", onclick: () => close(false) }, "取消"),
        el("button", { class: "btn text" + (danger ? " danger" : ""), onclick: () => close(true) }, ok))));
  }
  function promptBox(title, label, value = "", multiline = false) {
    return dialog((box, close) => {
      const input = multiline ? el("textarea", { value }) : el("input", { value });
      box.append(el("h2", {}, title), el("label", { class: "field" }, el("span", { class: "lab" }, label), input),
        el("div", { class: "actions" },
          el("button", { class: "btn text", onclick: () => close(null) }, "取消"),
          el("button", { class: "btn text", onclick: () => close(input.value.trim() || null) }, "确定")));
      setTimeout(() => input.focus(), 50);
    });
  }

  // ------------------------------------------------------------------ pages
  function topbar(title, sub, actions = [], back = false) {
    return el("div", { class: "topbar" + (back ? " back" : "") },
      back ? el("button", { class: "iconbtn", "aria-label": "返回", onclick: () => history.back() }, "‹") : null,
      el("div", { class: "titles" }, el("h1", {}, title), sub ? el("div", { class: "sub" }, sub) : null),
      actions);
  }
  // A page on top of the tabs; the browser's back (and iOS swipe back) closes it.
  function openPage(build) {
    const page = el("div", { class: "page overlay" });
    S.pages.push(page);
    document.getElementById("app").append(page);
    history.pushState({ page: S.pages.length }, "");
    build(page);
    return page;
  }
  function closeTopPage() { const p = S.pages.pop(); if (p) p.remove(); }
  window.addEventListener("popstate", () => {
    if (S.pages.length) closeTopPage();
    if (!S.pages.length && S.dirty) { S.dirty = false; renderShell(); }   // data changed in a page: reload the tab
  });
  const back = () => history.back();

  // ------------------------------------------------------------------ login / shell
  function logout(msg) {
    S.token = "";
    localStorage.removeItem(TOKEN_KEY);
    S.pages = [];
    loginScreen(msg);
  }
  function loginScreen(error) {
    const input = el("input", { type: "password", autocomplete: "current-password", placeholder: "口令或登录链接" });
    const err = el("div", { class: "err" }, error || "");
    const go = async () => {
      const v = input.value.trim(), link = v.match(/[#&?]token=([^&\s]+)/);   // a pasted login link works too
      S.token = link ? decodeURIComponent(link[1]) : v;
      if (!S.token) return;
      try {
        await api("GET", "status");
        localStorage.setItem(TOKEN_KEY, S.token);
        start();
      } catch (e) {
        err.textContent = e.message;
      }
    };
    clear(document.getElementById("app")).append(el("div", { class: "login" },
      el("img", { src: "apple-touch-icon.png", alt: "" }),
      el("h1", {}, S.appName),
      el("div", { class: "muted" }, "输入访问口令（.env 里的 APP_TOKEN），或粘贴整条登录链接。登录后在 Safari 的分享菜单里「添加到主屏幕」。"),
      el("label", { class: "field", style: { marginTop: "22px" } }, el("span", { class: "lab" }, "访问口令"), input),
      err, el("button", { class: "btn block", style: { marginTop: "16px" }, onclick: go }, "连接")));
    input.addEventListener("keydown", (e) => { if (e.key === "Enter") go(); });
  }

  async function start() {
    try {
      const st = await api("GET", "status");
      S.bot = st.botName || "机器人";
    } catch (e) {
      if (e instanceof Unauthorized || !S.token) return loginScreen(S.token ? e.message : "");
    }
    renderShell();
  }

  function renderShell() {
    const root = clear(document.getElementById("app"));
    const view = el("div", { class: "page" });
    const nav = el("div", { class: "nav" }, TABS.map(([id, label, icon]) =>
      el("button", { class: S.tab === id ? "on" : "", onclick: () => { S.tab = id; renderShell(); } },
        el("span", { class: "ic" }, icon), label)));
    root.append(view, nav);
    ({ reminders: remindersTab, memos: memosTab, chats: chatsTab, people: peopleTab, settings: settingsTab })[S.tab](view);
  }
  // Reload the current tab now, or once the open page closes (history.back() is asynchronous).
  const refreshTab = () => { if (S.pages.length) S.dirty = true; else renderShell(); };
  const loading = () => el("div", { class: "spinner" });
  const empty = (icon, title, hint) => el("div", { class: "empty" }, el("div", { class: "big" }, icon),
    el("div", { class: "t" }, title), hint ? el("div", {}, hint) : null);
  const searchBox = (placeholder, onInput) => el("div", { class: "search" }, "🔍",
    el("input", { placeholder, type: "search", oninput: (e) => onInput(e.target.value.trim().toLowerCase()) }));

  // ------------------------------------------------------------------ reminders
  async function remindersTab(view) {
    const body = el("div", { class: "body with-nav" }, loading());
    const sub = el("div", { class: "sub" });
    view.append(el("div", { class: "topbar" }, el("div", { class: "titles" }, el("h1", {}, S.appName), sub),
      el("button", { class: "iconbtn", "aria-label": "刷新", onclick: refreshTab }, "↻")), body,
      el("button", { class: "fab", onclick: () => reminderEditor(null) }, "＋ 新建"));
    const data = await run(() => api("GET", "reminders"));
    if (!data) return clear(body).append(empty("⚠️", "连不上", "下拉不了的话点右上角刷新"));
    sub.textContent = `${data.pending.length} 个待发送`;
    let filter = "all", showRecent = false;
    const draw = () => {
      clear(body);
      const all = data.pending;
      body.append(el("div", { class: "chips", style: { padding: "4px 16px" } },
        [["all", "全部", all.length], ["remind", "提醒", all.filter((r) => r.kind !== "task").length],
          ["task", "定时任务", all.filter((r) => r.kind === "task").length]].map(([k, l, n]) =>
          el("button", { class: "chip" + (filter === k ? " on" : ""), onclick: () => { filter = k; draw(); } }, `${l} ${n}`))));
      const shown = all.filter((r) => filter === "all" || (filter === "task") === (r.kind === "task"));
      if (!shown.length) body.append(empty("🔔", "还没有" + (filter === "task" ? "定时任务" : "提醒"),
        "点右下角「新建」。可以发给任何好友或群，也可以每周几各发不同的内容。"));
      let lastDay = "";
      for (const r of shown) {
        const d = parseTime(r.time), key = d ? dateStr(d) : "";
        if (key !== lastDay) { body.append(el("div", { class: "section" }, d ? dayLabel(d) : "其他")); lastDay = key; }
        body.append(reminderCard(r, false));
      }
      if (data.recent.length) {
        body.append(el("button", { class: "btn text", style: { margin: "8px" }, onclick: () => { showRecent = !showRecent; draw(); } },
          showRecent ? "收起最近发过的 ▴" : `最近发过的（${data.recent.length}）▾`));
        if (showRecent) data.recent.forEach((r) => body.append(reminderCard(r, true)));
      }
    };
    draw();
  }
  function reminderCard(r, finished) {
    const d = parseTime(r.time);
    const status = { done: ["已发送", "mint"], cancelled: ["已取消", "mint"], failed: ["发送失败", "red"] }[r.status];
    return el("div", { class: "card" + (finished ? " done" : ""), onclick: finished ? null : () => reminderEditor(r) },
      el("div", { class: "when" }, el("b", {}, finished && r.sent ? r.sent.slice(-5) : d ? hhmm(d) : r.display),
        !finished && r.repeat !== "none" ? el("div", { class: "small", style: { color: "#B0435F" } }, r.repeatText) : null),
      el("div", { class: "main", style: { flex: 1, minWidth: 0 } },
        el("div", { class: "clip2" }, r.content),
        el("div", { class: "chips", style: { marginTop: "6px", alignItems: "center" } },
          avatar(r.chat, 18, r.isGroup), el("span", { class: "muted small" }, r.isGroup ? `${r.chat} · @${r.mention}` : r.chat),
          r.kind === "task" ? tag("定时任务", "peach") : null, finished && status ? tag(status[0], status[1]) : null)));
  }

  const MODES = [["none", "不重复"], ["daily", "每天"], ["weekdays", "工作日"], ["weekly", "每周"], ["monthly", "每月"], ["yearly", "每年"], ["custom", "按星期"]];
  function modeOf(repeat) {
    if (repeat === "daily") return ["daily", [1, 2, 3, 4, 5, 6, 7]];
    if (repeat === "weekdays") return ["weekdays", [1, 2, 3, 4, 5]];
    if (repeat === "weekly" || repeat === "monthly" || repeat === "yearly") return [repeat, []];
    if ((repeat || "").startsWith("days:")) return ["custom", repeat.slice(5).split(",").map(Number)];
    if (!repeat || repeat === "none") return ["none", []];
    return ["keep", []];   // a rule this editor can't show (e.g. a lunar date): left as it is
  }
  // First time it fires, as the server computes it.
  function firstFire(date, time, mode, days) {
    let t = parseTime(`${date} ${time}`);
    if (!t) return null;
    const now = new Date();
    const set = mode === "weekdays" ? [1, 2, 3, 4, 5] : mode === "custom" ? days : null;
    if (set && !set.length) return null;
    for (let i = 0; i < 800; i++) {
      if ((!set || set.includes(isoDay(t))) && (mode === "none" || t >= now)) return t;
      if (mode === "none" || mode === "keep") return t;
      t = new Date(t);
      if (mode === "weekly") t.setDate(t.getDate() + 7);
      else if (mode === "monthly") t.setMonth(t.getMonth() + 1);
      else if (mode === "yearly") t.setFullYear(t.getFullYear() + 1);
      else t.setDate(t.getDate() + 1);
    }
    return null;
  }

  // preset (optional, new reminders only): {content, chat, isGroup, mention}, e.g. from a memo.
  function reminderEditor(editing, preset) {
    const start = editing ? parseTime(editing.time) : (() => { const d = new Date(Date.now() + 3600e3); d.setMinutes(0); return d; })();
    const [mode0, days0] = modeOf(editing ? editing.repeat : "none");
    const f = {
      kind: editing ? editing.kind : "remind",
      target: editing ? { name: editing.chat, isGroup: editing.isGroup }
        : preset && preset.chat ? { name: preset.chat, isGroup: !!preset.isGroup } : null,
      mention: editing && editing.isGroup ? editing.mention : preset && preset.isGroup ? preset.mention || "" : "",
      date: dateStr(start), time: hhmm(start), mode: mode0, days: new Set(days0),
      perDay: false, perDayText: {}, content: editing ? editing.content : preset ? preset.content || "" : "",
    };
    openPage((page) => {
      const body = el("div", { class: "body with-save" });
      const saveBtn = el("button", { class: "btn block" });
      page.append(topbar(editing ? "编辑" : preset ? "备忘设成提醒" : "新建", null, editing ? [el("button", {
        class: "iconbtn danger", "aria-label": "删除", onclick: async () => {
          if (!(await confirmBox(`删除这个${editing.kind === "task" ? "定时任务" : "提醒"}？`, editing.content, "删除"))) return;
          await run(async () => { await api("DELETE", "reminders/" + editing.id); toast("已删除"); back(); refreshTab(); });
        } }, "🗑")] : [], true), body, el("div", { class: "savebar" }, saveBtn));

      const chosenDays = () => f.mode === "daily" ? [1, 2, 3, 4, 5, 6, 7] : f.mode === "weekdays" ? [1, 2, 3, 4, 5]
        : f.mode === "custom" ? [...f.days].sort() : [];
      const canPerDay = () => !editing && ["daily", "weekdays", "custom"].includes(f.mode);
      const usePerDay = () => canPerDay() && f.perDay;
      const preview = el("div", { class: "muted", style: { marginTop: "8px" } });
      const updatePreview = () => {
        const t = firstFire(f.date, f.time, f.mode, chosenDays());
        preview.textContent = !t ? "选一下星期几" : t < new Date() ? "这个时间已经过去了"
          : (f.mode === "none" ? "将在 " : "第一次：") + `${dayLabel(t)} ${hhmm(t)}` + (f.mode === "none" ? (f.kind === "task" ? " 执行" : " 发送") : "");
      };
      const draw = () => {
        const isTask = f.kind === "task";
        clear(body).append(
          el("div", { class: "seg" }, [["remind", "提醒"], ["task", "定时任务"]].map(([k, l]) =>
            el("button", { class: f.kind === k ? "on" : "", onclick: () => { f.kind = k; draw(); } }, l))),
          el("div", { class: "muted", style: { padding: "0 20px" } }, isTask
            ? `到时间${S.bot}先去做这件事（比如联网查资料），再把结果发出去。` : `到时间${S.bot}把内容原样发出去。`),
          el("div", { class: "section" }, "发给谁"),
          el("div", { class: "panel pad" },
            el("button", { class: "field", onclick: () => contactPicker("发给谁", "any", (c) => {
              if (!f.target || c.name !== f.target.name || c.isGroup !== f.target.isGroup) f.mention = "";
              f.target = c; draw();
            }) }, el("span", { class: "lab" }, f.target && f.target.isGroup ? "群聊" : "好友或群"),
              f.target ? f.target.name + (f.target.self ? "（自己）" : "") : el("span", { class: "muted" }, "点这里选择")),
            f.target && f.target.isGroup ? el("button", { class: "field", onclick: () => memberPicker(f.target.name, (n) => { f.mention = n; draw(); }) },
              el("span", { class: "lab" }, "在群里 @ 谁"), f.mention || el("span", { class: "muted" }, "选择群成员")) : null),
          el("div", { class: "section" }, isTask ? "什么时候做" : "什么时候发"),
          el("div", { class: "panel pad" },
            el("div", { class: "muted small" }, "重复"),
            el("div", { class: "chips", style: { marginTop: "4px" } },
              (mode0 === "keep" ? [...MODES, ["keep", editing.repeatText || "保持不变"]] : MODES).map(([k, l]) =>
              el("button", { class: "chip" + (f.mode === k ? " on" : ""), onclick: () => { f.mode = k; draw(); } }, l))),
            f.mode === "custom" ? el("div", { class: "days" }, [1, 2, 3, 4, 5, 6, 7].map((d) =>
              el("button", { class: f.days.has(d) ? "on" : "", onclick: () => { f.days.has(d) ? f.days.delete(d) : f.days.add(d); draw(); } },
                WEEK[d - 1]))) : null,
            el("div", { class: "two" },
              el("label", { class: "field" }, el("span", { class: "lab" }, f.mode === "none" ? "日期" : "从哪天开始"),
                el("input", { type: "date", value: f.date, onchange: (e) => { f.date = e.target.value; updatePreview(); } })),
              el("label", { class: "field" }, el("span", { class: "lab" }, "时间"),
                el("input", { type: "time", value: f.time, onchange: (e) => { f.time = e.target.value; updatePreview(); } }))),
            preview),
          el("div", { class: "section" }, isTask ? "到时候要做什么" : "提醒内容",
            canPerDay() ? el("label", { style: { display: "flex", alignItems: "center", gap: "6px", fontWeight: 400 } }, "每天内容不同",
              el("span", { class: "switch" }, el("input", { type: "checkbox", checked: f.perDay, onchange: (e) => { f.perDay = e.target.checked; draw(); } }), el("span"))) : null),
          el("div", { class: "panel pad" }, usePerDay()
            ? [el("div", { class: "muted" }, "每一天单独成为一个每周提醒；空着的那天不发。"),
              chosenDays().map((d) => el("label", { class: "field" }, el("span", { class: "lab" }, weekday(d)),
                el("input", { value: f.perDayText[d] || "", placeholder: `这一天要${isTask ? "做" : "说"}什么`,
                  oninput: (e) => { f.perDayText[d] = e.target.value; saveBtn.textContent = saveLabel(); } })))]
            : el("label", { class: "field" }, el("textarea", { value: f.content,
              placeholder: isTask ? "例如：整理今天的重要新闻，挑 5 条，每条一句话" : `到时间${S.bot}会发出的话`,
              oninput: (e) => { f.content = e.target.value; } }))));
        updatePreview();
        saveBtn.textContent = saveLabel();
      };
      const saveLabel = () => editing ? "保存修改" : usePerDay()
        ? `添加 ${chosenDays().filter((d) => (f.perDayText[d] || "").trim()).length} 个提醒` : "添加";
      saveBtn.onclick = async () => {
        const t = f.target;
        if (!t) return toast("先选发给谁");
        if (t.isGroup && !f.mention.trim()) return toast("群里要选一个 @ 的人");
        if (f.mode === "custom" && !f.days.size) return toast("至少选一天");
        if (usePerDay() && !chosenDays().some((d) => (f.perDayText[d] || "").trim())) return toast("至少给一天填上内容");
        if (!usePerDay() && !f.content.trim()) return toast("内容不能空");
        const repeat = f.mode === "custom" ? "days:" + chosenDays().join(",") : f.mode === "keep" ? editing.repeat : f.mode;
        const body = { chat: t.name, isGroup: t.isGroup, mention: f.mention.trim(), time: `${f.date} ${f.time}`, kind: f.kind };
        if (usePerDay()) {
          body.perDay = {}; body.content = "";
          chosenDays().forEach((d) => { const v = (f.perDayText[d] || "").trim(); if (v) body.perDay[d] = v; });
        } else { body.content = f.content.trim(); body.repeat = repeat; }
        saveBtn.disabled = true;
        await run(async () => {
          const same = editing && editing.chat === t.name && editing.isGroup === t.isGroup &&
            (!t.isGroup || editing.mention === body.mention) && editing.kind === f.kind;
          if (same) await api("PUT", "reminders/" + editing.id, body);
          else {
            if (editing) await api("DELETE", "reminders/" + editing.id);
            const res = await api("POST", "reminders", body);
            if (res.reminders && res.reminders.length > 1) toast(`已添加 ${res.reminders.length} 个每周提醒`);
          }
          if (!usePerDay()) toast(editing ? "已保存" : "已添加");
          back(); refreshTab();
        });
        saveBtn.disabled = false;
      };
      draw();
    });
  }

  // ------------------------------------------------------------------ contact / member pickers
  function contactPicker(title, kind, onPick) {
    openPage(async (page) => {
      let all = null, syncedAt = "", q = "", filter = kind;
      const list = el("div", { class: "body" }, loading());
      const sub = el("div", { class: "sub" });
      const syncBtn = el("button", { class: "iconbtn", "aria-label": "同步通讯录", onclick: async () => {
        syncBtn.disabled = true; syncBtn.textContent = "…";
        await run(async () => { apply(await api("POST", "contacts/sync")); toast(`通讯录已更新，共 ${all.length} 个`); });
        syncBtn.disabled = false; syncBtn.textContent = "↻";
      } }, "↻");
      page.append(el("div", { class: "topbar back" },
        el("button", { class: "iconbtn", "aria-label": "关闭", onclick: back }, "✕"),
        el("div", { class: "titles" }, el("h1", {}, title), sub), syncBtn), list);
      const apply = (d) => { all = d.contacts; syncedAt = d.syncedAt; draw(); };
      const pick = (c) => { back(); onPick(c); };
      const draw = () => {
        sub.textContent = syncedAt ? "通讯录同步于 " + shortStamp(syncedAt) : "通讯录还没同步过";
        clear(list).append(searchBox("搜索名字或身份", (v) => { q = v; drawRows(); }));
        if (kind === "any") list.append(el("div", { class: "chips", style: { padding: "4px 16px" } },
          [["any", "全部"], ["friends", "好友"], ["groups", "群聊"]].map(([k, l]) =>
            el("button", { class: "chip" + (filter === k ? " on" : ""), onclick: () => { filter = k; draw(); } }, l))));
        const rows = el("div");
        list.append(rows, el("button", { class: "btn text", style: { margin: "12px" }, onclick: async () => {
          const name = await promptBox("手动输入", "和微信里显示的一样（备注名或群名）", q);
          if (!name) return;
          const group = kind === "groups" || (kind === "any" && await confirmBox("这是一个群吗？", name, "是群", false));
          pick({ name, isGroup: !!group });
        } }, "✎ 找不到？手动输入名字"),
        el("div", { class: "muted small", style: { padding: "0 24px" } }, "没保存到通讯录的群不会出现在通讯录里；群里有人发过消息之后就会出现在这里。"));
        const drawRows = () => {
          const shown = all.filter((c) => (filter === "any" || (filter === "groups") === c.isGroup) &&
            (!q || c.name.toLowerCase().includes(q) || (c.relation || "").toLowerCase().includes(q)));
          const recent = shown.filter((c) => c.recent || c.self);
          const others = shown.filter((c) => !c.recent && !c.self).sort((a, b) => a.name.localeCompare(b.name, "zh-CN"));
          const block = (titleText, arr) => arr.length ? [el("div", { class: "section" }, titleText), el("div", { class: "panel" }, arr.map((c) =>
            el("div", { class: "row tap", onclick: () => pick(c) }, avatar(c.name, 40, c.isGroup, c.isOwner),
              el("div", { class: "main" }, el("div", { class: "title" }, el("span", {}, c.self ? `${c.name}（自己的备忘）` : c.name),
                c.isOwner ? tag("主人") : null, c.relation ? tag(c.relation, "peach") : null),
                el("div", { class: "muted small" }, c.isGroup ? "群聊" + (c.recent ? " · " + shortStamp(c.recent) : "") : c.recent ? "最近 " + shortStamp(c.recent) : "")))))] : [];
          clear(rows).append(...(shown.length ? [] : [empty("👤", "没找到", syncedAt ? "换个关键词，或者手动输入" : "点右上角同步一下微信通讯录")]),
            ...block("最近聊过", recent), ...block(filter === "groups" ? "群聊" : "通讯录", others));
        };
        drawRows();
      };
      const d = await run(() => api("GET", "contacts"));
      if (d) apply(d); else clear(list).append(empty("⚠️", "连不上"));
    });
  }
  function memberPicker(group, onPick) {
    dialog(async (box, close) => {
      const input = el("input", { placeholder: "或者输入群里显示的名字" });
      const list = el("div", {}, loading());
      box.append(el("h2", {}, "@ 群里的谁"), list, el("label", { class: "field" }, input),
        el("div", { class: "actions" }, el("button", { class: "btn text", onclick: () => close() }, "取消"),
          el("button", { class: "btn text", onclick: () => { if (input.value.trim()) { close(); onPick(input.value.trim()); } } }, "确定")));
      const d = await run(() => api("GET", "people"));
      const members = (d ? d.people : []).filter((p) => p.chats.some((c) => c.toLowerCase() === group.toLowerCase()));
      clear(list).append(members.length ? members.map((p) => el("div", { class: "row tap", onclick: () => { close(); onPick(p.name); } },
        avatar(p.name, 34, false, p.isOwner), el("div", { class: "main" }, p.name, p.relation ? el("div", { class: "muted small" }, p.relation) : null)))
        : el("div", { class: "muted" }, "还没见过这个群里的人发言，直接输入名字吧。"));
    });
  }

  // ------------------------------------------------------------------ memos
  async function memosTab(view) {
    const body = el("div", { class: "body with-nav" }, loading());
    view.append(topbar("备忘", `大家让${S.bot}记下的事`, [el("button", { class: "iconbtn", onclick: refreshTab }, "↻")]), body,
      el("button", { class: "fab", onclick: async () => {
        const text = await promptBox("记一条备忘", "比如：车停在 B2 层 37 号", "", true);
        if (text) await run(async () => { await api("POST", "memos", { content: text }); toast("已记下"); refreshTab(); });
      } }, "＋ 记一条"));
    const d = await run(() => api("GET", "memos"));
    if (!d) return clear(body).append(empty("⚠️", "连不上"));
    let q = "";
    const rows = el("div");
    const draw = () => {
      const shown = d.memos.filter((m) => !q || m.content.toLowerCase().includes(q) || m.person.toLowerCase().includes(q));
      clear(rows);
      if (!shown.length) return rows.append(empty("📝", q ? "没找到" : "还没有备忘", `在微信里跟${S.bot}说「帮我记一下……」，或者点右下角自己记。`));
      const groups = {};
      shown.forEach((m) => (groups[m.person || "未知"] = groups[m.person || "未知"] || []).push(m));
      for (const [person, list] of Object.entries(groups)) {
        rows.append(el("div", { class: "section" }, person), el("div", { class: "panel" }, list.map((m) =>
          el("div", { class: "row" }, el("div", { class: "main" }, el("div", {}, m.content), el("div", { class: "muted small" }, m.saved)),
            el("button", { class: "iconbtn", "aria-label": "设成提醒", title: "设成提醒", onclick: () => reminderEditor(null,
              { content: m.content, chat: m.chat, isGroup: m.isGroup, mention: m.person }) }, "⏰"),
            el("button", { class: "iconbtn", "aria-label": "删除", onclick: async () => {
              if (await confirmBox("删除这条备忘？", m.content, "删除"))
                await run(async () => { await api("DELETE", "memos/" + m.id); toast("已删除"); refreshTab(); });
            } }, "🗑")))));
      }
    };
    clear(body).append(searchBox("搜索备忘", (v) => { q = v; draw(); }), rows);
    draw();
  }

  // ------------------------------------------------------------------ chats
  async function chatsTab(view) {
    const body = el("div", { class: "body with-nav" }, loading());
    view.append(topbar("对话", `${S.bot}在微信里的聊天记录`, [el("button", { class: "iconbtn", onclick: refreshTab }, "↻")]), body);
    const d = await run(() => api("GET", "chats"));
    if (!d) return clear(body).append(empty("⚠️", "连不上"));
    let q = "";
    const panel = el("div");
    const draw = () => {
      const shown = d.chats.filter((c) => !q || c.title.toLowerCase().includes(q));
      clear(panel).append(shown.length ? el("div", { class: "panel" }, shown.map((c) => {
        const who = c.last.role === "assistant" ? S.bot + "：" : c.isGroup && c.last.sender ? c.last.sender + "：" : "";
        return el("div", { class: "row tap", onclick: () => chatLog(c) }, avatar(c.title, 44, c.isGroup),
          el("div", { class: "main" }, el("div", { class: "title" }, el("span", {}, c.title)),
            el("div", { class: "muted clip2" }, who + (c.last.text || "").replace(/\n/g, " "))),
          el("div", { class: "muted small" }, shortStamp(c.last.time)));
      })) : empty("💬", "还没有聊天记录"));
    };
    clear(body).append(searchBox("搜索会话", (v) => { q = v; draw(); }), panel);
    draw();
  }
  function chatLog(c) {
    openPage(async (page) => {
      const body = el("div", { class: "body log" }, loading());
      const sub = el("div", { class: "sub" });
      page.append(el("div", { class: "topbar back log" }, el("button", { class: "iconbtn", onclick: back }, "‹"),
        el("div", { class: "titles" }, el("h1", {}, c.title), sub)), body);
      let messages = [], startIdx = 0;
      const load = async (before) => {
        const r = await run(() => api("GET", `chats/${encodeURIComponent(c.key)}/messages?limit=60` + (before != null ? `&before=${before}` : "")));
        if (!r) return false;
        messages = r.messages.concat(messages);
        startIdx = r.start;
        sub.textContent = `${c.isGroup ? "群聊" : "私聊"} · ${r.total} 条`;
        return true;
      };
      const draw = (scrollToEnd) => {
        clear(body);
        if (startIdx > 0) body.append(el("div", { style: { textAlign: "center" } }, el("button", { class: "btn text", onclick: async () => {
          const h = body.scrollHeight;
          if (await load(startIdx)) { draw(false); body.scrollTop = body.scrollHeight - h; }
        } }, "查看更早的消息")));
        let prev = null;
        for (const m of messages) {
          const t = parseTime(m.time), p = prev && parseTime(prev.time);
          if (!p || !t || t - p >= 10 * 60e3) body.append(el("div", { class: "stamp" }, t ? `${dayLabel(t, false)} ${hhmm(t)}` : m.time));
          const mine = m.role === "assistant";
          body.append(el("div", { class: "msg" + (mine ? " mine" : "") },
            mine ? el("img", { src: "icon-192.png", alt: S.bot, style: { width: "36px", height: "36px", borderRadius: "50%" } }) : avatar(m.sender || "?", 36, false, m.owner),
            el("div", { class: "col" },
              !mine && c.isGroup ? el("div", { class: "who" }, m.sender + (m.relation ? `（${m.relation}）` : m.owner ? "（主人）" : "")) : null,
              el("div", { class: "bubble" }, m.text || `[${m.type}]`),
              (m.actions || []).map((a) => el("div", { class: "act" }, "🔧 " + a)))));
          prev = m;
        }
        if (scrollToEnd) body.scrollTop = body.scrollHeight;
      };
      if (await load()) draw(true); else clear(body).append(empty("⚠️", "连不上"));
    });
  }

  // ------------------------------------------------------------------ people
  async function peopleTab(view) {
    const body = el("div", { class: "body with-nav" }, loading());
    const sync = el("button", { class: "iconbtn", "aria-label": "同步微信通讯录", onclick: async () => {
      sync.textContent = "…";
      await run(async () => { await api("POST", "contacts/sync"); toast("已从微信通讯录同步"); refreshTab(); });
      sync.textContent = "↻";
    } }, "↻");
    view.append(topbar("联系人", `给每个人标上身份，${S.bot}记得更准`, [sync]), body);
    const d = await run(() => api("GET", "people"));
    if (!d) return clear(body).append(empty("⚠️", "连不上"));
    let q = "";
    const rows = el("div");
    const draw = () => {
      const shown = d.people.filter((p) => !q || [p.name, p.relation, p.notes, p.wxid].some((x) => (x || "").toLowerCase().includes(q)));
      const groups = [["主人", shown.filter((p) => p.isOwner)], ["聊过天的", shown.filter((p) => !p.isOwner && p.lastSeen)],
        ["通讯录里的好友", shown.filter((p) => !p.isOwner && !p.lastSeen).sort((a, b) => a.name.localeCompare(b.name, "zh-CN"))]];
      clear(rows);
      if (!shown.length) rows.append(empty("👤", "没有人", "点右上角从微信通讯录同步"));
      for (const [title, list] of groups) {
        if (!list.length) continue;
        rows.append(el("div", { class: "section" }, `${title}（${list.length}）`), el("div", { class: "panel" }, list.map((p) => {
          const info = [p.wxid ? "微信号 " + p.wxid : "", p.notes || (p.facts.length ? `记得 ${p.facts.length} 件事` : ""),
            p.lastSeen ? "" : `还没和${S.bot}聊过`].filter(Boolean).join(" · ");
          return el("div", { class: "row tap", onclick: () => personEditor(p) }, avatar(p.name, 42, false, p.isOwner),
            el("div", { class: "main" }, el("div", { class: "title" }, el("span", {}, p.name), p.isOwner ? tag("主人") : null,
              p.relation ? tag(p.relation, "peach") : null), el("div", { class: "muted small clip2" }, info)), "›");
        })));
      }
    };
    clear(body).append(searchBox("搜索名字、身份或备注", (v) => { q = v; draw(); }), rows);
    draw();
  }
  function personEditor(p) {
    openPage((page) => {
      let relation = p.relation;
      const relInput = el("input", { value: relation, maxlength: "30", oninput: (e) => { relation = e.target.value; drawChips(); } });
      const notes = el("textarea", { value: p.notes, maxlength: "500", placeholder: "比如：对花生过敏；喜欢别人叫她小名" });
      const chips = el("div", { class: "chips" });
      const drawChips = () => clear(chips).append(RELATIONS.map((r) => el("button", { class: "chip" + (relation === r ? " on" : ""),
        onclick: () => { relation = relation === r ? "" : r; relInput.value = relation; drawChips(); } }, r)));
      drawChips();
      const save = el("button", { class: "btn block", onclick: async () => {
        save.disabled = true;
        await run(async () => {
          await api("PUT", "people/" + encodeURIComponent(p.key), { relation: relation.trim(), notes: notes.value.trim() });
          toast(`已保存，${S.bot}以后会按这个身份称呼和记忆`); back(); refreshTab();
        });
        save.disabled = false;
      } }, "保存");
      page.append(topbar(p.name, null, [], true), el("div", { class: "body with-save" },
        el("div", { style: { textAlign: "center", padding: "12px" } },
          el("div", { style: { display: "flex", justifyContent: "center" } }, avatar(p.name, 72, false, p.isOwner)),
          el("h2", { style: { margin: "8px 0 2px" } }, p.name),
          el("div", { class: "muted" }, [p.wxid ? "微信号 " + p.wxid : "", p.isOwner ? "主人" : "", p.lastSeen ? "最近 " + shortStamp(p.lastSeen) : "还没聊过"].filter(Boolean).join(" · ")),
          p.chats.length ? el("div", { class: "muted small" }, "出现在：" + p.chats.join("、")) : null),
        el("div", { class: "section" }, "TA 是谁"), el("div", { class: "panel pad" }, chips,
          el("label", { class: "field" }, el("span", { class: "lab" }, "或者自己写，比如：大姨、王老师"), relInput)),
        el("div", { class: "section" }, `备注（${S.bot}会记住）`), el("div", { class: "panel pad" }, el("label", { class: "field" }, notes)),
        p.facts.length ? [el("div", { class: "section" }, `${S.bot}从聊天里记得的事`),
          el("div", { class: "panel pad" }, p.facts.map((f) => el("div", { style: { padding: "3px 0" } }, "• " + f)))] : null),
        el("div", { class: "savebar" }, save));
    });
  }

  // ------------------------------------------------------------------ settings
  async function settingsTab(view) {
    const body = el("div", { class: "body with-nav" }, loading());
    view.append(topbar("设置", null, [el("button", { class: "iconbtn", onclick: refreshTab }, "↻")]), body);
    let s = null, st = null, error = "";
    try { [s, st] = await Promise.all([api("GET", "settings"), api("GET", "status")]); }
    catch (e) { if (e instanceof Unauthorized) return logout(e.message); error = e.message; }
    const put = (b, msg = "已保存") => run(async () => { s = await api("PUT", "settings", b); toast(msg); draw(); });
    const putReply = (priv, groups) => put({ replyTo: { private: priv, groups } });
    const putLimit = (k, v) => put({ limits: { [k]: v } });
    const draw = () => {
      clear(body).append(
        el("div", { class: "section" }, "连接"),
        el("div", { class: "panel" }, el("div", { class: "row" },
          el("div", { style: { width: "12px", height: "12px", borderRadius: "50%", background: error ? "#C62828" : "#3FA796" } }),
          el("div", { class: "main" }, el("div", { class: "title" }, error ? "连不上" : "已连接"),
            el("div", { class: "muted small" }, error || location.host)),
          el("button", { class: "btn text", onclick: () => logout("") }, "退出"))));
      if (!s) return;
      body.append(
        el("div", { class: "section" }, `主人（${s.owners.length}）`),
        el("div", { class: "panel" },
          s.owners.length ? null : el("div", { class: "muted", style: { padding: "16px" } }, `还没有主人。点下面的按钮，用你的微信给${S.bot}发验证码就行。`),
          s.owners.map((o) => el("div", { class: "row" }, avatar(o.name || o.wxid, 42, false, true),
            el("div", { class: "main" }, el("div", { class: "title" }, o.name || o.wxid, o.admin && s.owners.length > 1 ? el("span", { class: "tag mint", style: { marginLeft: "6px" } }, "管理员") : null),
              el("div", { class: "muted small" }, "微信号 " + o.wxid + (o.admin && !o.chat ? `（还没私聊过${S.bot}，通知先发到「${s.ownerChat}」）` : ""))),
            o.admin || s.owners.length < 2 ? null : el("button", { class: "btn text", onclick: () =>
              run(async () => { await api("POST", "owners/admin", { wxid: o.wxid }); toast("以后系统通知发给" + (o.name || o.wxid)); refreshTab(); }) }, "设为管理员"),
            el("button", { class: "iconbtn", "aria-label": "移除", onclick: async () => {
              if (await confirmBox("移除这个主人？", `${o.name}（微信号 ${o.wxid}）以后就和其他人一样，受限制。`, "移除"))
                await run(async () => { await api("DELETE", "owners/" + encodeURIComponent(o.wxid)); toast("已移除"); refreshTab(); });
            } }, "🗑"))),
          el("div", { style: { padding: "12px", display: "flex", gap: "8px", alignItems: "center" } },
            el("button", { class: "btn tonal", onclick: bindDialog }, "＋ 添加主人"),
            el("button", { class: "btn text", onclick: async () => {
              const wxid = await promptBox("手动添加主人", "微信号（建议用「添加主人」发验证码，不会填错）");
              if (!wxid) return;
              const name = await promptBox("名字", "可不填") || "";
              await run(async () => { await api("POST", "owners", { wxid, name }); toast("已添加"); refreshTab(); });
            } }, "手动填微信号"))),
        el("div", { class: "muted small", style: { padding: "4px 22px" } }, "主人按微信号认，别人改昵称、备注都冒充不了。主人什么都能用，不受下面的限制。"
          + (s.owners.length > 1 ? "系统通知（比如提醒没发出去）只发给管理员。" : "")),
        el("div", { class: "section" }, `${S.bot}回复谁`),
        el("div", { class: "panel" },
          replyScope("好友私聊", "所有好友都回复", s.replyTo.private, (all) => putReply(all ? ["*"] : [], s.replyTo.groups),
            (n) => putReply(s.replyTo.private.filter((x) => x !== n), s.replyTo.groups),
            () => contactPicker("添加要回复的好友", "friends", (c) => putReply([...new Set(s.replyTo.private.filter((x) => x !== "*").concat(c.name))], s.replyTo.groups))),
          replyScope("群聊（被 @ 时）", "所有群都回复", s.replyTo.groups, (all) => putReply(s.replyTo.private, all ? ["*"] : []),
            (n) => putReply(s.replyTo.private, s.replyTo.groups.filter((x) => x !== n)),
            () => contactPicker("添加要回复的群", "groups", (c) => putReply(s.replyTo.private, [...new Set(s.replyTo.groups.filter((x) => x !== "*").concat(c.name))])))),
        el("div", { class: "muted small", style: { padding: "4px 22px" } }, `主人的私聊、群里主人 @ 它，还有「${s.ownerChat}」，都总是会回复。`),
        el("div", { class: "section" }, "其他人能用什么"),
        el("div", { class: "panel" },
          el("div", { class: "row" }, el("div", { class: "main" }, "每人每天最多回复", el("div", { class: "muted small" }, "用完后当天提示一次，第二天恢复")),
            el("div", { class: "stepper" },
              el("button", { disabled: s.limits.dailyReplies <= 0, onclick: () => putLimit("dailyReplies", Math.max(0, s.limits.dailyReplies - 10)) }, "−"),
              el("b", {}, s.limits.dailyReplies ? s.limits.dailyReplies + " 次" : "不限"),
              el("button", { onclick: () => putLimit("dailyReplies", s.limits.dailyReplies + 10) }, "+"))),
          [["web", "联网查资料", "搜索、看网页"], ["voice", "发语音", "会用掉每天的语音额度"], ["reminders", "设提醒", "给自己设提醒"],
            ["memos", "记备忘", "也包括记账和清单"], ["tasks", "定时任务", "每次执行都要花一次 AI 费用"]].map(([k, t, sub]) =>
            el("div", { class: "row" }, el("div", { class: "main" }, t, el("div", { class: "muted small" }, sub)),
              el("label", { class: "switch" }, el("input", { type: "checkbox", checked: s.limits[k], onchange: (e) => putLimit(k, e.target.checked) }), el("span"))))),
        el("div", { class: "section" }, "关于"),
        el("div", { class: "panel" },
          el("div", { class: "row" }, el("img", { src: "icon-192.png", alt: "", style: { width: "42px", height: "42px", borderRadius: "50%" } }),
            el("div", { class: "main" }, S.appName, el("div", { class: "muted small" }, "网页版 · 在 Safari 里「分享 → 添加到主屏幕」"))),
          st && st.version ? el("div", { class: "row" }, el("div", { class: "main" }, "版本", el("div", { class: "muted small" }, st.version))) : null,
          st ? el("div", { class: "row" }, el("div", { class: "main" }, "AI 模型", el("div", { class: "muted small" }, st.model))) : null,
          st && st.voice ? el("div", { class: "row" }, el("div", { class: "main" }, "今天的语音额度",
            el("div", { class: "muted small" }, `已用 ${st.voiceCreditsToday} / ${st.voiceDailyCredits} 字`))) : null));
    };
    draw();
  }
  function replyScope(title, allLabel, names, onAll, onRemove, onAdd) {
    const all = names.includes("*");
    return el("div", { style: { padding: "10px 16px", borderBottom: "1px solid var(--line)" } },
      el("div", { style: { display: "flex", alignItems: "center", gap: "8px" } },
        el("div", { class: "main", style: { flex: 1 } }, el("div", { style: { fontWeight: 500 } }, title),
          el("div", { class: "muted small" }, all ? allLabel : names.length ? "只回复下面这些" : "只回复主人")),
        el("label", { class: "switch" }, el("input", { type: "checkbox", checked: all, onchange: (e) => onAll(e.target.checked) }), el("span"))),
      all ? null : el("div", { class: "chips", style: { marginTop: "8px" } },
        names.map((n) => el("button", { class: "chip", onclick: () => onRemove(n) }, n + "  ✕")),
        el("button", { class: "chip on", onclick: onAdd }, "＋ 添加")));
  }
  async function bindDialog() {
    const before = await run(() => api("GET", "settings"));
    const b = await run(() => api("POST", "owners/bind"));
    if (!b || !before) return;
    const expires = b.expires * 1000;
    let timer, poll;
    const done = await dialog((box, close) => {
      const left = el("div", { class: "muted" });
      const stop = (v) => { clearInterval(timer); clearInterval(poll); close(v); };
      box.append(el("h2", {}, "添加主人"), el("div", {}, `用要当主人的那个微信，私聊「${S.bot}」发送：`),
        el("div", { class: "code" }, "绑定 " + b.code), left,
        el("div", { class: "actions" }, el("button", { class: "btn text", onclick: () => { run(() => api("DELETE", "owners/bind")); stop(null); } }, "取消")));
      const tick = () => {
        const s = Math.max(0, Math.round((expires - Date.now()) / 1000));
        left.textContent = s ? `还剩 ${Math.floor(s / 60)}:${pad(s % 60)}，绑定成功后这里会自动关闭` : "验证码过期了，关掉重新生成一个吧";
      };
      tick();
      timer = setInterval(tick, 1000);
      poll = setInterval(async () => {
        try {
          const s = await api("GET", "settings");
          if (s.owners.length > before.owners.length) stop(s.owners[s.owners.length - 1]);
          else if (s.binding && !s.binding.active) {
            // Voided (too many wrong codes) or expired: stop counting down.
            clearInterval(timer); clearInterval(poll);
            left.textContent = "这个验证码已经失效了（输错太多次或者过期了），关掉重新生成一个吧";
          }
        } catch (e) { /* keep waiting */ }
      }, 3000);
    });
    if (done) { toast("已添加主人：" + (done.name || done.wxid)); refreshTab(); }
  }

  // ------------------------------------------------------------------ go
  if ("serviceWorker" in navigator) navigator.serviceWorker.register("sw.js").catch(() => {});
  // The name comes from the manifest, so brain/web-custom/manifest.webmanifest renames the app everywhere.
  async function loadAppName() {
    try {
      const m = await (await fetch("manifest.webmanifest", { cache: "no-cache" })).json();
      const name = String(m.short_name || m.name || "").trim();
      if (!name) return;
      S.appName = name;
      document.title = name;
      const meta = document.querySelector('meta[name="apple-mobile-web-app-title"]');
      if (meta) meta.setAttribute("content", name);
    } catch (e) { /* keep the default name */ }
  }
  loadAppName().finally(() => { if (S.token) start(); else loginScreen(""); });
})();
