"use strict";

window.CompanionWeeklySchedule = (() => {
  const field = "planning_weekly_schedule";
  const schema = "companion.weekly-schedule.v1";
  const maxBytes = 32768;
  const weekdays = ["周一", "周二", "周三", "周四", "周五", "周六", "周日"];
  const parity = {all: "每周", odd: "单周", even: "双周"};
  const object = value => value !== null && typeof value === "object" && !Array.isArray(value);

  function read(raw) {
    if (raw == null || (typeof raw === "string" && !raw.trim())) return {schema, entries: []};
    try {
      const data = JSON.parse(raw);
      if (!object(data) || data.schema !== schema
          || (data.slots !== undefined && !object(data.slots))
          || (data.entries !== undefined && (!Array.isArray(data.entries)
            || data.entries.some(row => !object(row) || !Number.isInteger(row.weekday)
              || !weekdays[row.weekday - 1])))) return null;
      data.entries ??= [];
      return data;
    } catch {
      return null;
    }
  }

  function problem(raw) {
    if (typeof raw !== "string" || new TextEncoder().encode(raw).length > maxBytes)
      return "课表最多可保存 32 KB，请减少条目或缩短备注。";
    return read(raw) ? "" : "请使用陪伴插件导出的课表 JSON（companion.weekly-schedule.v1）。";
  }

  function markup(draft, escape) {
    const raw = draft.values[field] || "";
    const schedule = read(raw);
    const day = draft.weeklyDay || 1;
    const rawMode = draft.weeklyRaw || !schedule;
    const actions = `<div class="state-weekly-actions">
      <label class="state-weekly-file">导入 JSON<input type="file" accept=".json,application/json" data-weekly-import aria-label="导入课表 JSON"></label>
      <button type="button" class="memory-button" data-weekly-action="export">导出 JSON</button>
      <button type="button" class="memory-button" data-weekly-action="mode">${rawMode ? "返回周视图" : "编辑 JSON"}</button>
    </div>`;
    if (rawMode) return `${actions}<p class="state-edit-help">节次模板和临时停课、换班可在 JSON 中配置。</p>
      <label for="state-weekly-json">课表 JSON<textarea id="state-weekly-json" data-state-field="${field}" rows="8" spellcheck="false">${escape(raw)}</textarea></label>`;

    const row = (key, label, type, value, index = "", attributes = "") => {
      const token = index === "" ? key : `${index}:${key}`;
      const id = "state-weekly-" + token.replace(":", "-");
      const checked = type === "checkbox" && value ? "checked" : "";
      const val = type === "checkbox" ? checked : `value="${escape(value ?? "")}"`;
      return `<label for="${id}">${label}
        <input id="${id}" type="${type}" data-weekly-input="${token}" ${val} ${attributes}>
      </label>`;
    };
    const select = (index, key, label, options, picked) => {
      const token = `${index}:${key}`;
      const id = `state-weekly-${index}-${key}`;
      return `<label for="${id}">${label}<select id="${id}" data-weekly-input="${token}">
        ${Object.entries(options).map(([value, text]) => `<option value="${escape(value)}" ${value === picked ? "selected" : ""}>${escape(text)}</option>`).join("")}
      </select></label>`;
    };
    const slots = Object.fromEntries(Object.entries(schedule.slots || {}).map(([name, time]) =>
      [name, `${name} · ${time?.start ?? "?"}–${time?.end ?? "?"}`]));
    let dayEntry = 0;
    const cards = schedule.entries.map((entry, index) => {
      if (entry.weekday !== day) return "";
      const slot = entry.slot;
      dayEntry += 1;
      return `<fieldset class="state-weekly-entry"><legend>${weekdays[day - 1]}第 ${dayEntry} 项</legend>
        <div class="state-weekly-fields">${row("title", "安排名称", "text", entry.title, index, 'maxlength="96"')}
          ${Object.keys(slots).length || slot ? select(index, "slot", "时间来源", {"": "自定义时间", ...slots}, slot ?? "") : ""}
          ${slot ? "" : row("start", "开始时间", "time", entry.start, index) + row("end", "结束时间", "time", entry.end, index)}
          ${select(index, "parity", "重复周期", parity, entry.parity || "all")}
          ${row("weekFrom", "起始周（可选）", "number", entry.weeks?.[0], index, 'min="1" max="53"')}
          ${row("weekTo", "结束周（可选）", "number", entry.weeks?.[1], index, 'min="1" max="53"')}
          ${row("location", "地点", "text", entry.location, index, 'maxlength="128"')}
          ${select(index, "interruptibility", "忙闲状态", {busy: "忙碌", free: "空闲"}, entry.interruptibility || "busy")}
          ${row("presence", "公开短文案", "text", entry.presence, index, 'maxlength="8"')}
          ${row("detail", "备注", "text", entry.detail, index, 'maxlength="512"')}</div>
        <button type="button" class="memory-button" data-weekly-action="remove" data-weekly-index="${index}">删除该安排</button>
      </fieldset>`;
    }).join("");
    const counts = weekdays.map((_, index) => schedule.entries.filter(item => item.weekday === index + 1).length);
    return `<div class="state-weekly-fields">
      ${row("term_start", "起始日期（可选）", "date", schedule.term_start)}
      ${row("term_end", "结束日期（可选）", "date", schedule.term_end)}
      ${row("skip_holidays", "法定节假日暂停", "checkbox", schedule.skip_holidays !== false)}
    </div>
    <p class="state-edit-help">填写起始日期后，可按单双周或周次安排课程和班次。</p>
    <div class="state-weekly-grid" role="group" aria-label="选择星期">${weekdays.map((name, index) =>
      `<button type="button" id="state-weekly-day-${index + 1}" class="memory-button" aria-pressed="${day === index + 1}"
        data-weekly-action="day" data-weekly-index="${index + 1}"><span>${name}</span><small>${counts[index] ? counts[index] + " 项" : "空闲"}</small></button>`).join("")}</div>
    ${cards || `<p class="state-edit-help">${weekdays[day - 1]}还没有固定安排。</p>`}
    <button type="button" class="memory-button" data-weekly-action="add">添加${weekdays[day - 1]}安排</button>
    ${actions}`;
  }

  function input(draft, control) {
    const schedule = read(draft.values[field]);
    if (!schedule) return false;
    const [first, key] = control.dataset.weeklyInput.split(":");
    if (!key) {
      schedule[first] = first === "skip_holidays" ? control.checked : control.value || null;
    } else {
      const entry = schedule.entries[Number(first)];
      if (!entry) return false;
      if (key === "slot") {
        if (control.value) {
          entry.slot = control.value;
          delete entry.start;
          delete entry.end;
        } else {
          const previous = schedule.slots?.[entry.slot];
          entry.start = previous?.start ?? "";
          entry.end = previous?.end ?? "";
          delete entry.slot;
        }
      } else if (key === "weekFrom" || key === "weekTo") {
        const weeks = entry.weeks ? entry.weeks.slice() : [null, null];
        weeks[key === "weekFrom" ? 0 : 1] = control.value ? Number(control.value) : null;
        if (weeks.every(week => week === null)) delete entry.weeks;
        else entry.weeks = weeks;
      } else {
        entry[key] = control.value;
      }
    }
    draft.values[field] = JSON.stringify(schedule);
    return key === "slot";
  }

  function action(draft, button) {
    const {weeklyAction, weeklyIndex} = button.dataset;
    const raw = draft.values[field];
    const schedule = read(raw);
    if (weeklyAction === "day") {
      draft.weeklyDay = Number(weeklyIndex);
    } else if (weeklyAction === "mode") {
      const rawMode = draft.weeklyRaw || !schedule;
      const error = rawMode ? problem(raw) : "";
      if (error) throw new Error(error);
      draft.weeklyRaw = !rawMode;
    } else if (weeklyAction === "export") {
      const error = problem(raw);
      if (error) throw new Error(error);
      const blob = new Blob([JSON.stringify(schedule, null, 2) + "\n"], {type: "application/json"});
      const url = URL.createObjectURL(blob);
      const link = document.createElement("a");
      link.href = url;
      link.download = "weekly-schedule.json";
      link.click();
      setTimeout(() => URL.revokeObjectURL(url), 1000);
      return false;
    } else if (schedule) {
      if (weeklyAction === "add") {
        if (schedule.entries.length >= 128) throw new Error("课表最多可保存 128 条每周安排。");
        schedule.entries.push({weekday: draft.weeklyDay || 1, title: "", start: "", end: ""});
      } else if (weeklyAction === "remove") {
        schedule.entries.splice(Number(weeklyIndex), 1);
      }
      draft.values[field] = JSON.stringify(schedule);
    }
    return true;
  }

  async function importFile(file) {
    if (file.size > maxBytes) throw new Error("课表文件最多 32 KB。");
    const raw = new TextDecoder("utf-8", {fatal: true}).decode(await file.arrayBuffer());
    if (!raw.trim() || problem(raw)) throw new Error("请选择有效的课表 JSON 文件。");
    return raw.trim();
  }

  return {markup, input, action, problem, importFile};
})();
