"use strict";

window.CompanionPhoneFlow = (() => {
  const escape = value => String(value ?? "").replace(/[&<>"']/g, char => ({
    "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;",
  })[char]);
  const judgments = {
    effective: ["有效", "ok"], ineffective: ["无效", "risk"], pending: ["待确认", "accent"],
    executed: ["已执行 · 未核实", "muted"], transition: ["已验证跳转", "muted"], stopped: ["结束尝试", "muted"],
  };
  const taskStates = {
    done: "已完成", failed: "未完成", uncertain: "结果待核对", cancelled: "已取消", skipped: "已跳过",
    active: "进行中", awaiting_confirmation: "待确认",
  };
  const practiceStates = {enabled: "已启用", disabled: "已停用", removed: "已移除"};

  function practiceState(item) {
    return item.state === "enabled" && item.eligible === false ? "等待验证" : practiceStates[item.state];
  }

  function stepJudgment(step) {
    return judgments[step.manual?.judgment || step.judgment] || judgments.executed;
  }

  function practiceNodes(item) {
    const condition = {title: "适用条件", body: [item.condition], tone: "accent"};
    const path = [
      ...item.steps.map((method, index) => ({
        title: "操作 " + (index + 1), body: [method], tone: item.edited ? "muted" : "ok",
        status: item.edited ? "用户调整" : "已验证",
      })),
      ...(item.check ? [{title: "核对依据", body: [item.check], tone: "accent"}] : []),
    ];
    const avoid = (item.avoid || []).map(method => ({
      title: "无效走法", status: item.edited ? "用户标注" : "已观察到未推进",
      body: [method], tone: "risk", branch: true,
    }));
    return {condition, path, avoid};
  }

  function reportFor(kind, item, includeDetails) {
    if (kind === "practice") {
      const {condition, path, avoid} = practiceNodes(item);
      return {title: "手机操作范式", subtitle: [item.package, practiceState(item)].join(" · "),
        nodes: [condition, ...path, ...avoid]};
    }
    const nodes = (item.steps || []).map(step => {
      const [status, tone] = stepJudgment(step);
      return {
        title: step.number + ". " + step.label,
        status: status + (step.manual?.judgment ? " · 人工复核" : ""),
        tone,
        body: includeDetails ? [...new Set([step.decision, step.evidence, step.receipt, step.manual?.note].filter(Boolean))] : [],
      };
    });
    const state = taskStates[item.state] || "待核对";
    return {
      title: includeDetails ? item.title || item.goal || "手机任务流程" : "手机任务流程",
      subtitle: [state, nodes.length + " 步", includeDetails && item.date].filter(Boolean).join(" · "),
      nodes, summary: includeDetails ? [item.reason, item.learned && "学到的经验 · " + item.learned].filter(Boolean).join("。") : "",
    };
  }

  function reportText(report) {
    const lines = [report.title, report.subtitle, report.summary].filter(Boolean);
    return lines.concat("", report.nodes.map((node, index) =>
      [index ? (node.branch ? "↳" : "↓") : "",
        node.title + (node.status ? " [" + node.status + "]" : ""),
        ...node.body.map(line => "  " + line)].filter(Boolean).join("\n")
    )).join("\n").trim();
  }

  function reportImage(report) {
    const width = 740, inset = 38;
    const canvas = document.createElement("canvas");
    const ctx = canvas.getContext("2d");
    const font = 'system-ui, "Microsoft YaHei UI", sans-serif';
    function wrap(text, size, weight, maxWidth) {
      ctx.font = weight + " " + size + "px " + font;
      const lines = [];
      let line = "";
      for (const char of text || "") {
        if (line && ctx.measureText(line + char).width > maxWidth) {
          lines.push(line);
          line = "";
        }
        line += char;
      }
      if (line) lines.push(line);
      return lines;
    }
    const title = wrap(report.title, 26, 700, width - 2 * inset);
    const intro = wrap(report.subtitle + (report.summary ? " · " + report.summary : ""), 15, 400, width - 2 * inset);
    const nodes = report.nodes.map(node => {
      const heading = wrap(node.title, 16, 700, width - 2 * inset - 44);
      const body = node.body.flatMap(line => wrap(line, 14, 400, width - 2 * inset - 44));
      return {...node, heading, body, height: 28 + heading.length * 23 + body.length * 22 + (node.status ? 22 : 0)};
    });
    const height = 112 + title.length * 34 + intro.length * 23 +
      nodes.reduce((total, node) => total + node.height + 23, 0);
    const scale = Math.min(2, 8192 / height);
    canvas.width = width * scale;
    canvas.height = height * scale;
    ctx.scale(scale, scale);
    ctx.textBaseline = "top";
    ctx.fillStyle = "#f7f8f5";
    ctx.fillRect(0, 0, width, height);
    function drawLines(lines, x, y, size, weight, spacing, color) {
      ctx.fillStyle = color;
      ctx.font = weight + " " + size + "px " + font;
      for (const line of lines) {
        ctx.fillText(line, x, y);
        y += spacing;
      }
      return y;
    }
    let top = drawLines(title, inset, 35, 26, 700, 34, "#172721");
    top = drawLines(intro, inset, top + 5, 15, 400, 23, "#40554b") + 18;
    const tones = {ok: "#176046", risk: "#9c352e", accent: "#245b87", muted: "#54675d"};
    nodes.forEach((node, index) => {
      ctx.fillStyle = "#ffffff";
      ctx.fillRect(inset, top, width - 2 * inset, node.height);
      ctx.fillStyle = tones[node.tone];
      ctx.fillRect(inset, top, 4, node.height);
      let y = drawLines(node.heading, inset + 20, top + 14, 16, 700, 23, "#172721");
      if (node.status) y = drawLines([node.status], inset + 20, y, 14, 600, 22, tones[node.tone]);
      drawLines(node.body, inset + 20, y, 14, 400, 22, "#40554b");
      top += node.height;
      if (index !== nodes.length - 1) {
        drawLines([nodes[index + 1].branch ? "↳" : "↓"], inset + 18, top + 2, 16, 600, 20, "#54675d");
      }
      top += 23;
    });
    return new Promise((resolve, reject) => canvas.toBlob(
      blob => blob ? resolve(blob) : reject(new Error("image export failed")), "image/png"));
  }

  function taskStep(item, step, zone) {
    if (!step) return '<p class="phone-diary-empty">这次任务没有操作回执。</p>';
    const [automatic, tone] = judgments[step.judgment] || judgments.executed;
    const manual = step.manual || {};
    const date = new Date(step.at);
    const at = Number.isFinite(date.getTime()) ? new Intl.DateTimeFormat("zh-CN", {
      timeZone: zone || undefined, hour: "2-digit", minute: "2-digit", second: "2-digit", hourCycle: "h23",
    }).format(date) : "";
    return '<h4>第 ' + step.number + " 步 · " + escape(step.label) + '</h4>' +
      '<p class="phone-flow-automatic"><span class="phone-diary-pill" data-tone="' + tone +
      '">自动判定 · ' + automatic + '</span><small>' + escape(at) + '</small></p>' +
      (step.decision ? '<dl><dt>决策依据</dt><dd>' + escape(step.decision) + '</dd></dl>' : "") +
      (step.evidence ? '<dl><dt>观察结果</dt><dd>' + escape(step.evidence) + '</dd></dl>' : "") +
      (step.receipt ? '<dl><dt>操作回执</dt><dd>' + escape(step.receipt) + '</dd></dl>' : "") +
      (step.screenshot ? '<details class="phone-diary-screenshot" data-phone-screenshot="' + escape(item.id) +
        '" data-phone-step="' + step.number + '"><summary>查看操作前截图</summary><div data-phone-preview></div></details>' : "") +
      (item.review_revision ? '<form data-phone-flow-edit="step"><fieldset><legend>人工复核</legend>' +
        '<label>步骤标注<select name="judgment"><option value="">沿用自动判定</option>' +
        ["effective", "ineffective", "pending"].map(key => '<option value="' + key + '"' +
          (manual.judgment === key ? " selected" : "") + ">" + judgments[key][0] + '</option>').join("") +
        '</select></label><label>备注<textarea name="note" rows="2" maxlength="240">' +
        escape(manual.note) + '</textarea></label>' +
        '<button type="submit" class="button small primary">保存标注</button></fieldset></form>' : "");
  }

  function taskDiagram(item, selected) {
    return '<ol class="phone-flow-chain" aria-label="任务步骤">' + (item.steps || []).map(step => {
      const [label, tone] = stepJudgment(step);
      return '<li><button type="button" class="phone-flow-node" data-tone="' + tone +
        '" data-phone-flow-step="' + step.number + '" aria-current="' + (step.number === selected ? "step" : "false") +
        '" aria-controls="phone-flow-inspector"><span class="phone-flow-number">' + step.number +
        '</span><span><strong>' + escape(step.label) + '</strong><small>' + label +
        (step.manual?.judgment ? " · 人工复核" : "") + '</small></span></button></li>';
    }).join("") + '</ol>';
  }

  function practiceDiagram(item) {
    const {condition, path, avoid} = practiceNodes(item);
    const nodeMarkup = node => '<div class="phone-flow-node" data-tone="' + node.tone + '"><div><strong>' + node.title +
      (node.status ? ' · ' + node.status : '') + '</strong><small>' + escape(node.body[0]) +
      '</small></div></div>';
    const rows = nodes => nodes.map(node => '<li>' + nodeMarkup(node) + '</li>').join("");
    return '<div class="phone-flow-practice-chain">' + nodeMarkup(condition) +
      '<ol class="phone-flow-chain" aria-label="范式步骤">' + rows(path) + '</ol>' +
      (avoid.length ? '<ul class="phone-flow-avoid" aria-label="从适用条件分出的无效走法">' +
        rows(avoid) + '</ul>' : "") + '</div>';
  }

  function practiceEditor(item) {
    if (item.state === "removed") return '<button type="button" class="button small" ' +
      'data-phone-flow-restore>恢复范式</button>';
    return '<form data-phone-flow-edit="practice"><fieldset><legend>管理范式</legend>' +
      '<label>适用条件<input name="condition" maxlength="120" value="' + escape(item.condition) + '" required></label>' +
      '<label>操作步骤（每行一步）<textarea name="steps" rows="4" required>' +
      escape(item.steps.join("\n")) + '</textarea></label>' +
      '<label>无效走法（每行一步）<textarea name="avoid" rows="2">' + escape((item.avoid || []).join("\n")) + '</textarea></label>' +
      '<label>核对依据<textarea name="check" rows="2" maxlength="180">' + escape(item.check) + '</textarea></label>' +
      '<label>使用状态<select name="state"><option value="enabled">启用</option><option value="disabled"' +
      (item.state === "disabled" ? " selected" : "") + '>停用</option></select></label>' +
      '<div class="phone-flow-actions"><button type="submit" class="button small primary">保存范式</button>' +
      '<button type="button" class="button small" data-phone-flow-remove>移除范式</button></div></fieldset></form>';
  }

  function mount(root, {request, changed, inScope}) {
    const dialog = document.createElement("dialog");
    dialog.className = "phone-flow-dialog";
    dialog.setAttribute("aria-labelledby", "phone-flow-title");
    dialog.innerHTML = '<header class="phone-flow-header"><div><h3 id="phone-flow-title" tabindex="-1"></h3>' +
      '<p data-phone-flow-meta></p></div><button type="button" class="button small" data-phone-flow-close>关闭</button></header>' +
      '<div class="phone-flow-content" data-phone-flow-content></div>' +
      '<footer class="phone-flow-footer"><label data-phone-flow-privacy hidden>' +
      '<input type="checkbox" data-phone-flow-details>包含任务内容与操作依据</label>' +
      '<div class="phone-flow-actions"><button type="button" class="button small" data-phone-flow-copy>复制分享文本</button>' +
      '<button type="button" class="button small" data-phone-flow-download>下载流程图 PNG</button></div>' +
      '<p role="status" aria-live="polite" data-phone-flow-status></p></footer>';
    root.appendChild(dialog);
    const find = key => dialog.querySelector("[data-phone-flow-" + key + "]");
    const title = dialog.querySelector("h3");
    const content = find("content");
    let item, kind, opener, selected, ticket = 0, saving = false;
    let recordZone = "";

    function feedback(text, error = false) {
      find("status").textContent = text;
      find("status").dataset.error = String(error);
    }

    function inspector() {
      content.querySelector("#phone-flow-inspector").innerHTML =
        taskStep(item, item.steps?.find(step => step.number === selected), recordZone);
    }

    function render() {
      find("copy").disabled = find("download").disabled = !item;
      find("privacy").hidden = !item || kind !== "task";
      title.textContent = item ? (kind === "task" ? item.title || item.goal || "手机任务流程" : item.condition)
        : (kind === "task" ? "手机任务流程" : "手机操作范式");
      if (!item) {
        find("meta").textContent = "";
        content.innerHTML = '<p role="status">正在读取任务流程…</p>';
        return;
      }
      if (kind === "task") {
        const scroll = content.querySelector(".phone-flow-chain")?.scrollTop || 0;
        const nodes = item.steps || [];
        const counts = ["effective", "ineffective", "pending"].map(key => {
          const total = nodes.filter(step => (step.manual?.judgment || step.judgment) === key).length;
          return total ? judgments[key][0] + " " + total : "";
        });
        find("meta").textContent = [taskStates[item.state], item.date, nodes.length + " 步", ...counts].filter(Boolean).join(" · ");
        content.innerHTML = taskDiagram(item, selected) + '<section id="phone-flow-inspector" class="phone-flow-inspector"></section>';
        content.querySelector(".phone-flow-chain").scrollTop = scroll;
        inspector();
      } else {
        find("meta").textContent = [item.package, practiceState(item),
          (item.edited ? "原范式验证 " : "验证 ") + item.observations + " 次"].join(" · ");
        content.innerHTML = practiceDiagram(item) + '<section class="phone-flow-inspector">' +
          practiceEditor(item) + '</section>';
      }
    }

    function start(nextKind, button) {
      ++ticket;
      item = null;
      opener = button;
      kind = nextKind;
      selected = 1;
      saving = false;
      find("details").checked = false;
      feedback("");
      if (!dialog.open) dialog.showModal();
    }

    function showError(error) {
      feedback(({
        phone_activity_record_unavailable: "这条记录已删除或不属于当前会话。",
        phone_activity_practice_unavailable: "这个范式已变更，请刷新技能学习页。",
        phone_activity_revision_conflict: "记录已在另一处更新。关闭后重新打开，再保存你的修改。",
        phone_activity_request_invalid: "请检查字段长度、步骤数量和必填项。",
        plugin_route_unavailable: "流程图管理接口尚未加载。",
      })[error?.code] || "操作未完成，请重试。", true);
    }

    async function openTask(identifier, zone, button) {
      start("task", button);
      recordZone = zone;
      render();
      title.focus();
      const pending = ticket;
      try {
        const result = await request("GET", {view: "record", record: identifier});
        if (pending !== ticket || !inScope()) return;
        recordZone = result.timezone || recordZone;
        item = result.item;
        render();
      } catch (error) {
        if (pending !== ticket || !inScope()) return;
        content.replaceChildren();
        showError(error);
      }
    }

    function openPractice(practice, button) {
      start("practice", button);
      item = practice;
      render();
      title.focus();
    }

    async function save(fields) {
      if (!item || saving || !inScope()) return;
      const pending = ticket;
      const editKind = kind;
      const edit = editKind === "task" ? "step" : "practice";
      saving = true;
      const buttons = [...content.querySelectorAll("form button, [data-phone-flow-restore]")];
      buttons.forEach(button => { button.disabled = true; });
      feedback("正在保存…");
      try {
        const result = await request("POST", {kind: edit, id: item.id,
          revision: item.review_revision || item.revision, ...fields});
        if (!inScope()) return;
        changed(editKind, result.item);
        if (pending !== ticket) return;
        item = result.item;
        render();
        feedback("已保存");
        content.querySelector('button[type="submit"]')?.focus({preventScroll: true});
      } catch (error) {
        if (pending === ticket && inScope()) showError(error);
      } finally {
        if (pending === ticket) {
          saving = false;
          buttons.forEach(button => { button.disabled = false; });
        }
      }
    }

    function submit(event) {
      const form = event.target.closest("[data-phone-flow-edit]");
      if (!form) return;
      event.preventDefault();
      const data = new FormData(form);
      if (form.dataset.phoneFlowEdit === "step") {
        void save({step: selected, judgment: data.get("judgment"), note: data.get("note")});
        return;
      }
      const lines = key => String(data.get(key)).split(/\r?\n/).map(line => line.trim()).filter(Boolean);
      const steps = lines("steps"), avoid = lines("avoid");
      if (!steps.length || steps.length > 12 || avoid.length > 6 || [...steps, ...avoid].some(step => step.length > 160)) {
        feedback("操作步骤填 1 至 12 步，无效走法最多 6 条，每行最多 160 字。", true);
        return;
      }
      void save({state: data.get("state"), condition: data.get("condition"), steps, check: data.get("check"), avoid});
    }

    async function share(image) {
      if (!item || !inScope()) return;
      const pending = ticket;
      const report = reportFor(kind, item, find("details").checked);
      try {
        if (!image) {
          const copied = await window.CompanionClipboard.copyText(reportText(report), {title: "复制手机流程"});
          if (copied && pending === ticket) feedback("已复制分享文本");
          return;
        }
        const file = await reportImage(report);
        if (pending !== ticket || !inScope()) return;
        const url = URL.createObjectURL(file);
        const link = document.createElement("a");
        link.href = url;
        link.download = kind === "practice" ? "手机操作范式.png" : "手机任务流程.png";
        dialog.append(link);
        link.click();
        link.remove();
        window.setTimeout(() => URL.revokeObjectURL(url), 1000);
        feedback("流程图已下载");
      } catch {
        if (pending === ticket && inScope()) feedback("导出未完成，请重试。", true);
      }
    }

    function click(event) {
      const button = event.target.closest("button");
      if (!button) return;
      if (button === find("close")) dialog.close();
      if (button === find("copy")) void share(false);
      if (button === find("download")) void share(true);
      if (button.hasAttribute("data-phone-flow-step")) {
        if (saving) return;
        selected = Number(button.dataset.phoneFlowStep);
        for (const node of content.querySelectorAll("[data-phone-flow-step]")) {
          node.setAttribute("aria-current", node === button ? "step" : "false");
        }
        inspector();
        feedback("");
      }
      if (button.hasAttribute("data-phone-flow-remove") || button.hasAttribute("data-phone-flow-restore")) {
        const state = button.hasAttribute("data-phone-flow-remove") ? "removed" : "enabled";
        void save({state, condition: item.condition, steps: item.steps, check: item.check, avoid: item.avoid || []});
      }
    }

    dialog.addEventListener("click", click);
    dialog.addEventListener("submit", submit);
    dialog.addEventListener("close", () => {
      ++ticket;
      content.replaceChildren();
      item = null;
      if (opener?.isConnected) {
        opener.focus({preventScroll: true});
      } else if (opener) {
        const attribute = kind === "task" ? "data-phone-flow-task" : "data-phone-flow-practice";
        const id = CSS.escape(opener.getAttribute(attribute) || "");
        const panel = root.querySelector("[data-phone-view]:not([hidden])");
        (panel?.querySelector("[" + attribute + '="' + id + '"]') || panel)?.focus({preventScroll: true});
      }
    });
    return {
      openTask, openPractice,
      refreshLive(...items) {
        if (!dialog.open || kind !== "task" || !item || item.review_revision) return;
        const next = items.find(entry => entry?.id === item.id);
        if (!next || JSON.stringify(next) === JSON.stringify(item)) return;
        item = next;
        render();
      },
      unmount() {
        ++ticket;
        if (dialog.open) dialog.close();
        dialog.remove();
      },
    };
  }

  return {mount, stepJudgment, practiceState};
})();
