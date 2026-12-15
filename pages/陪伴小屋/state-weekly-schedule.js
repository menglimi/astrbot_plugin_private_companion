"use strict";

window.CompanionWeeklySchedule = (() => {
  const field = "planning_weekly_schedule";
  const schema = "companion.weekly-schedule.v1";
  const maxBytes = 32768;
  const weekdays = ["周一", "周二", "周三", "周四", "周五", "周六", "周日"];
  const parity = {all: "每周", odd: "单周", even: "双周"};
  const actions = {cancel: "取消当天固定安排", replace: "改用当天临时安排"};
  const interruptibility = {busy: "忙碌", free: "空闲", do_not_disturb: "勿扰"};
  const textLimits = {title: 96, location: 128, presence: 8, detail: 512};
  const entryKeys = ["slot", "start", "end", "interruptibility", ...Object.keys(textLimits)];
  const object = value => value !== null && typeof value === "object" && !Array.isArray(value);
  const displayText = value => typeof value === "string" ? value : "";

  function read(raw) {
    if (raw == null || (typeof raw === "string" && !raw.trim())) return {schema, entries: []};
    try {
      const data = JSON.parse(raw);
      if (!object(data) || data.schema !== schema
          || (data.slots !== undefined && (!object(data.slots)
            || Object.values(data.slots).some(slot => !object(slot))))
          || (data.entries !== undefined && (!Array.isArray(data.entries)
            || data.entries.some(row => !object(row) || !Number.isInteger(row.weekday)
              || !weekdays[row.weekday - 1])))
          || (data.overrides !== undefined && (!object(data.overrides)
            || Object.values(data.overrides).some(row => !object(row)
              || (row.entries != null && (!Array.isArray(row.entries)
                || row.entries.some(entry => !object(entry)))))))) return null;
      data.entries ??= [];
      return data;
    } catch {
      return null;
    }
  }

  const hasUnknownFields = (value, fields) => Object.keys(value).some(key => !fields.includes(key));
  const validDay = value => typeof value === "string" && /^(?!0000)\d{4}-\d{2}-\d{2}$/.test(value)
    && Number.isFinite(Date.parse(value)) && new Date(value).toISOString().slice(0, 10) === value;
  const validTime = value => typeof value === "string" && /^(?:[01]\d|2[0-3]):[0-5]\d$/.test(value);
  const validRange = ({start, end}) => validTime(start) && validTime(end) && start < end;
  const overlap = (a, b) => a.start < b.end && b.start < a.end;
  const validText = (value, max) => value == null || (typeof value === "string"
    && !/[\u0000-\u0008\u000b-\u001f]/.test(value) && [...value.trim().replace(/\s+/g, " ")].length <= max);

  function problem(raw) {
    if (typeof raw !== "string" || new TextEncoder().encode(raw).length > maxBytes)
      return "课表最多可保存 32 KB，请减少条目或缩短备注。";
    const schedule = read(raw);
    if (!schedule || hasUnknownFields(schedule, ["schema", "term_start", "term_end", "skip_holidays", "slots", "entries", "overrides"]))
      return "请使用陪伴插件的课表 JSON 格式（companion.weekly-schedule.v1）。";
    if ([schedule.term_start, schedule.term_end].some(value => value != null && !validDay(value))
        || (schedule.term_start && schedule.term_end && schedule.term_end < schedule.term_start))
      return "请检查课表的起止日期。";
    if (schedule.skip_holidays !== undefined && typeof schedule.skip_holidays !== "boolean")
      return "请选择法定节假日是否暂停。";
    const slots = schedule.slots ?? {};
    if (Object.keys(slots).length > 32) return "最多设置 32 个节次。";
    for (const [name, slot] of Object.entries(slots)) {
      if (!name || name !== name.trim() || [...name].length > 32
          || hasUnknownFields(slot, ["start", "end"]) || !validRange(slot))
        return "请填写节次名称和起止时间，结束时间须晚于开始时间。";
    }

    function validateEntry(entry, label, weekly) {
      const allowed = weekly ? [...entryKeys, "weekday", "parity", "weeks"] : entryKeys;
      const usesSlot = entry.slot != null;
      const times = usesSlot
        ? (typeof entry.slot === "string" && Object.hasOwn(slots, entry.slot) ? slots[entry.slot] : null)
        : entry;
      if (hasUnknownFields(entry, allowed) || (usesSlot && (entry.start != null || entry.end != null))
          || !times || !validRange(times))
        return {error: `${label}的节次或起止时间无效。`};
      if (typeof entry.title !== "string" || !entry.title.trim()
          || Object.entries(textLimits).some(([key, max]) => !validText(entry[key], max)))
        return {error: `${label}需要有效的安排名称，请检查文字长度。`};
      if (entry.interruptibility != null && (typeof entry.interruptibility !== "string"
          || !Object.hasOwn(interruptibility, entry.interruptibility.trim().toLowerCase().replaceAll("-", "_"))))
        return {error: `${label}的忙闲状态无效。`};
      const repeat = Object.hasOwn(entry, "parity") ? entry.parity : "all";
      const weeks = entry.weeks;
      if (weekly && (typeof repeat !== "string" || !Object.hasOwn(parity, repeat)
          || (weeks != null && (!Array.isArray(weeks) || weeks.length !== 2
            || !weeks.every(week => Number.isInteger(week) && week >= 1 && week <= 53) || weeks[0] > weeks[1]))
          || ((repeat !== "all" || weeks != null) && !schedule.term_start)))
        return {error: `${label}的重复周期或周次无效。使用单双周或周次时需填写课表起始日期。`};
      return {start: times.start, end: times.end, day: entry.weekday, repeat, weeks};
    }

    if (schedule.entries.length > 128) return "最多设置 128 条每周安排。";
    const previous = [];
    for (const entry of schedule.entries) {
      const label = `${weekdays[entry.weekday - 1]}的「${displayText(entry.title) || "未命名安排"}」`;
      const checked = validateEntry(entry, label, true);
      if (checked.error) return checked.error;
      if (previous.some(item => item.day === checked.day && overlap(item, checked)
          && (item.repeat === "all" || checked.repeat === "all" || item.repeat === checked.repeat)
          && (!item.weeks || !checked.weeks || item.weeks[0] <= checked.weeks[1] && checked.weeks[0] <= item.weeks[1])))
        return `${label}与当天另一项安排的时间重叠。`;
      previous.push(checked);
    }
    const overrides = Object.entries(schedule.overrides ?? {});
    if (overrides.length > 64) return "最多设置 64 天临时调整。";
    for (const [date, override] of overrides) {
      if (!validDay(date) || hasUnknownFields(override, ["action", "reason", "entries"])
          || typeof override.action !== "string" || !Object.hasOwn(actions, override.action)
          || !validText(override.reason, 128)) return "请检查临时调整的日期、方式和备注。";
      if (override.action === "cancel") {
        if (override.entries?.length) return `${date}已取消固定安排，请移除该日的替换项。`;
        continue;
      }
      if (!Array.isArray(override.entries) || override.entries.length > 32)
        return `${date}最多设置 32 项临时安排。`;
      const ranges = [];
      for (const entry of override.entries) {
        const label = `${date}的「${displayText(entry.title) || "未命名安排"}」`;
        const checked = validateEntry(entry, label, false);
        if (checked.error) return checked.error;
        if (ranges.some(range => overlap(range, checked))) return `${label}与当天另一项临时安排的时间重叠。`;
        ranges.push(checked);
      }
    }
    return "";
  }

  function summary(raw) {
    if (raw == null || raw === "") return "未配置";
    if (typeof raw !== "string" || problem(raw)) return "待检查";
    if (!raw.trim()) return "未配置";
    const schedule = read(raw);
    const count = Object.keys(schedule.overrides ?? {}).length;
    return `${schedule.entries.length} 项每周安排${count ? ` · ${count} 天临时调整` : ""}`;
  }

  function markup(draft, escape) {
    const raw = draft.values[field] || "";
    const schedule = read(raw);
    const day = draft.weeklyDay || 1;
    const rawMode = draft.weeklyRaw || !schedule;
    const error = problem(raw);
    const validation = `<p class="state-edit-help state-weekly-problem" data-weekly-problem ${error ? "" : "hidden"}>${escape(error)}</p>`;
    const tools = `<div class="state-weekly-actions">
      <label class="state-weekly-file">导入 JSON<input type="file" accept=".json,application/json" data-weekly-import aria-label="导入课表 JSON"></label>
      <button type="button" class="memory-button" data-weekly-action="export">导出 JSON</button>
      <button type="button" class="memory-button" id="state-weekly-mode" data-weekly-action="mode">${rawMode ? "返回周视图" : "编辑 JSON"}</button>
    </div>`;
    if (rawMode) return `${tools}<label for="state-weekly-json">课表 JSON<textarea id="state-weekly-json" data-state-field="${field}" rows="8" spellcheck="false">${escape(raw)}</textarea></label>${validation}`;

    const idFor = token => "state-weekly-" + token.replaceAll(":", "-");
    const inputField = (token, label, type, value, attributes = "") => {
      const id = idFor(token);
      const text = typeof value === "number" ? value : displayText(value);
      const val = type === "checkbox" ? (value ? "checked" : "") : `value="${escape(text)}"`;
      return `<label for="${id}">${label}<input id="${id}" type="${type}" data-weekly-input="${token}" ${val} ${attributes}></label>`;
    };
    const select = (token, label, options, picked) => {
      const id = idFor(token);
      return `<label for="${id}">${label}<select id="${id}" data-weekly-input="${token}">
        ${Object.entries(options).map(([value, text]) => `<option value="${escape(value)}" ${value === picked ? "selected" : ""}>${escape(text)}</option>`).join("")}
      </select></label>`;
    };
    const button = (action, label, index = "", subindex = "") =>
      `<button type="button" class="memory-button" id="${idFor([action, index, subindex].filter(Boolean).join("-"))}" data-weekly-action="${action}" data-weekly-index="${index}" data-weekly-subindex="${subindex}">${label}</button>`;
    const slots = Object.fromEntries(Object.entries(schedule.slots ?? {}).map(([name, time]) =>
      [name, `${name} · ${displayText(time.start) || "?"}–${displayText(time.end) || "?"}`]));
    const entryFields = (entry, token, weekly) => `<div class="state-weekly-fields">
      ${inputField(`${token}:title`, weekly ? "安排名称" : "临时安排名称", "text", entry.title, 'maxlength="96"')}
      ${Object.keys(slots).length || entry.slot ? select(`${token}:slot`, "时间来源", {"": "自定义时间", ...slots}, entry.slot ?? "") : ""}
      ${entry.slot ? "" : inputField(`${token}:start`, "开始时间", "time", entry.start) + inputField(`${token}:end`, "结束时间", "time", entry.end)}
      ${weekly ? select(`${token}:parity`, "重复周期", parity, entry.parity ?? "all")
        + inputField(`${token}:weekFrom`, "起始周（可选）", "number", entry.weeks?.[0], 'min="1" max="53"')
        + inputField(`${token}:weekTo`, "结束周（可选）", "number", entry.weeks?.[1], 'min="1" max="53"') : ""}
      ${inputField(`${token}:location`, "地点", "text", entry.location, 'maxlength="128"')}
      ${select(`${token}:interruptibility`, "忙闲状态", interruptibility,
        typeof entry.interruptibility === "string" ? entry.interruptibility.trim().toLowerCase().replaceAll("-", "_") : "busy")}
      ${inputField(`${token}:presence`, "公开短文案", "text", entry.presence, 'maxlength="8"')}
      ${inputField(`${token}:detail`, "备注", "text", entry.detail, 'maxlength="512"')}</div>`;
    const slotFields = Object.entries(schedule.slots ?? {}).map(([name, time], index) =>
      `<fieldset class="state-weekly-entry"><legend>节次 ${index + 1}</legend><div class="state-weekly-fields">
      ${inputField(`slot:${index}:name`, "节次名称", "text", name, 'maxlength="32"')}
      ${inputField(`slot:${index}:start`, "节次开始时间", "time", time.start)}
      ${inputField(`slot:${index}:end`, "节次结束时间", "time", time.end)}</div>
      ${button("remove-slot", "删除节次", String(index))}</fieldset>`).join("");
    const overrideFields = Object.entries(schedule.overrides ?? {}).map(([date, override], index) =>
      `<fieldset class="state-weekly-entry"><legend>${escape(date || "临时调整")}</legend><div class="state-weekly-fields">
      ${inputField(`override:${index}:date`, "调整日期", "date", date)}
      ${select(`override:${index}:action`, "当天安排", actions, override.action)}
      ${inputField(`override:${index}:reason`, "调整备注", "text", override.reason, 'maxlength="128"')}</div>
      ${override.action === "replace" ? (override.entries ?? []).map((entry, entryIndex) =>
        `<div class="state-weekly-replacement">${entryFields(entry, `override:${index}:${entryIndex}`, false)}
        ${button("remove-replacement", "删除临时安排", String(index), String(entryIndex))}</div>`).join("")
        + button("add-replacement", "添加临时安排", String(index)) : ""}
      ${button("remove-override", "删除当天调整", String(index))}</fieldset>`).join("");
    const cards = schedule.entries.map((entry, index) => entry.weekday === day
      ? `<fieldset class="state-weekly-entry"><legend>${weekdays[day - 1]} · ${escape(displayText(entry.title) || "新安排")}</legend>
        ${entryFields(entry, String(index), true)}${button("remove", "删除该安排", String(index))}</fieldset>` : "").join("");
    const counts = weekdays.map((_, index) => schedule.entries.filter(item => item.weekday === index + 1).length);
    return `<div class="state-weekly-fields">
      ${inputField("term_start", "起始日期（可选）", "date", schedule.term_start)}
      ${inputField("term_end", "结束日期（可选）", "date", schedule.term_end)}
      ${inputField("skip_holidays", "法定节假日暂停", "checkbox", schedule.skip_holidays !== false)}
    </div>
    <p class="state-edit-help">填写起始日期后，可按单双周或周次安排课程和班次。</p>
    <div class="state-weekly-grid" role="group" aria-label="选择星期">${weekdays.map((name, index) =>
      `<button type="button" id="state-weekly-day-${index + 1}" class="memory-button" aria-pressed="${day === index + 1}"
        data-weekly-action="day" data-weekly-index="${index + 1}"><span>${name}</span><small>${counts[index] ? counts[index] + " 项" : "空闲"}</small></button>`).join("")}</div>
    ${cards || `<p class="state-edit-help">${weekdays[day - 1]}还没有固定安排。</p>`}
    ${button("add", `添加${weekdays[day - 1]}安排`)}
    <details class="state-weekly-panel" data-weekly-panel="slots" ${draft.weeklyPanels?.slots ? "open" : ""}>
      <summary id="state-weekly-slots">节次模板（${Object.keys(slots).length}）</summary>
      <p class="state-edit-help">删除节次后，使用它的安排会保留原起止时间。</p>${slotFields}${button("add-slot", "添加节次")}</details>
    <details class="state-weekly-panel" data-weekly-panel="overrides" ${draft.weeklyPanels?.overrides ? "open" : ""}>
      <summary id="state-weekly-overrides">按日期停课或换班（${Object.keys(schedule.overrides ?? {}).length}）</summary>
      ${overrideFields}<div class="state-weekly-actions">
      <label for="state-weekly-new-date">新增调整日期<input type="date" id="state-weekly-new-date" value="${escape(draft.weeklyNewDate ?? "")}"></label>
      ${button("add-override", "添加当天调整")}</div></details>${tools}${validation}`;
  }

  function rememberPanels(draft, form) {
    draft.weeklyPanels ??= {};
    for (const panel of form?.querySelectorAll?.("[data-weekly-panel]") ?? [])
      draft.weeklyPanels[panel.dataset.weeklyPanel] = panel.open;
    const date = form?.querySelector?.("#state-weekly-new-date");
    if (date) draft.weeklyNewDate = date.value;
  }

  function relatedEntries(draft, schedule) {
    return [...schedule.entries, ...Object.values(schedule.overrides ?? {}).flatMap(override => override.entries ?? []),
      ...Array.from(draft.weeklyReplacements?.values() ?? []).flat()];
  }

  function updateEntry(schedule, entry, key, value) {
    if (!entry) return false;
    if (key === "slot") {
      if (value) {
        entry.slot = value;
        delete entry.start;
        delete entry.end;
      } else {
        const previous = Object.hasOwn(schedule.slots ?? {}, entry.slot) ? schedule.slots[entry.slot] : null;
        entry.start = previous?.start ?? "";
        entry.end = previous?.end ?? "";
        delete entry.slot;
      }
    } else if (key === "weekFrom" || key === "weekTo") {
      const weeks = Array.isArray(entry.weeks) ? entry.weeks.slice() : [null, null];
      weeks[key === "weekFrom" ? 0 : 1] = value ? Number(value) : null;
      if (weeks.every(week => week === null)) delete entry.weeks;
      else entry.weeks = weeks;
    } else {
      entry[key] = value;
    }
  }

  function rename(mapping, oldKey, newKey, collision) {
    if (oldKey === newKey) return mapping;
    if (Object.hasOwn(mapping, newKey)) throw new Error(collision);
    return Object.fromEntries(Object.entries(mapping).map(([key, value]) => [key === oldKey ? newKey : key, value]));
  }

  function input(draft, control, eventType) {
    const schedule = read(draft.values[field]);
    if (!schedule) return false;
    const [kind, index, fieldName, entryField] = control.dataset.weeklyInput.split(":");
    const value = control.value;
    const structural = ["slot", "date", "name", "action"].includes(entryField || fieldName || index);
    if (structural && eventType === "input") return false;
    if (!index) {
      schedule[kind] = kind === "skip_holidays" ? control.checked : value || null;
    } else if (kind === "slot") {
      const name = Object.keys(schedule.slots ?? {})[Number(index)];
      if (name === undefined) return false;
      if (fieldName === "name") {
        const next = value.trim();
        if (!next || [...next].length > 32) throw new Error("节次名称需为 1–32 个字。");
        schedule.slots = rename(schedule.slots, name, next, "已有同名节次。");
        for (const entry of relatedEntries(draft, schedule)) if (entry.slot === name) entry.slot = next;
      } else {
        schedule.slots[name][fieldName] = value;
      }
    } else if (kind === "override") {
      const date = Object.keys(schedule.overrides ?? {})[Number(index)];
      const override = schedule.overrides?.[date];
      if (!override) return false;
      if (entryField) {
        updateEntry(schedule, override.entries?.[Number(fieldName)], entryField, value);
      } else if (fieldName === "date") {
        if (!validDay(value)) throw new Error("请选择有效的调整日期。");
        schedule.overrides = rename(schedule.overrides, date, value, "该日期已有临时调整。");
        if (date !== value && draft.weeklyReplacements?.has(date)) {
          draft.weeklyReplacements.set(value, draft.weeklyReplacements.get(date));
          draft.weeklyReplacements.delete(date);
        }
      } else if (fieldName === "action") {
        if (override.action === value) return false;
        draft.weeklyReplacements ??= new Map();
        if (value === "cancel") {
          draft.weeklyReplacements.set(date, override.entries ?? []);
          delete override.entries;
        } else {
          override.entries = draft.weeklyReplacements.get(date) ?? [];
          draft.weeklyReplacements.delete(date);
        }
        override.action = value;
      } else {
        override[fieldName] = value;
      }
    } else {
      updateEntry(schedule, schedule.entries[Number(kind)], index, value);
    }
    draft.values[field] = JSON.stringify(schedule);
    return structural;
  }

  function action(draft, button) {
    const {weeklyAction, weeklyIndex, weeklySubindex} = button.dataset;
    const raw = draft.values[field];
    const schedule = read(raw);
    rememberPanels(draft, button.closest?.("form"));
    if (weeklyAction === "day") {
      draft.weeklyDay = Number(weeklyIndex);
    } else if (weeklyAction === "mode") {
      const rawMode = draft.weeklyRaw || !schedule;
      if (rawMode && !schedule) throw new Error(problem(raw));
      draft.weeklyRaw = !rawMode;
    } else if (weeklyAction === "export") {
      const error = problem(raw);
      if (error) throw new Error(error);
      const formatted = JSON.stringify(schedule, null, 2) + "\n";
      const blob = new Blob([new TextEncoder().encode(formatted).length <= maxBytes ? formatted : raw],
        {type: "application/json"});
      const url = URL.createObjectURL(blob);
      const link = document.createElement("a");
      link.href = url;
      link.download = "weekly-schedule.json";
      link.click();
      setTimeout(() => URL.revokeObjectURL(url), 1000);
      return false;
    } else if (schedule) {
      const index = Number(weeklyIndex);
      const blankEntry = () => ({title: "", start: "", end: ""});
      if (weeklyAction === "add") {
        if (schedule.entries.length >= 128) throw new Error("最多设置 128 条每周安排。");
        schedule.entries.push({weekday: draft.weeklyDay || 1, ...blankEntry()});
      } else if (weeklyAction === "remove") {
        schedule.entries.splice(index, 1);
      } else if (weeklyAction === "add-slot") {
        schedule.slots ??= {};
        if (Object.keys(schedule.slots).length >= 32) throw new Error("最多设置 32 个节次。");
        let sequence = 1;
        while (Object.hasOwn(schedule.slots, `节次 ${sequence}`)) sequence++;
        schedule.slots[`节次 ${sequence}`] = {start: "", end: ""};
      } else if (weeklyAction === "remove-slot") {
        const name = Object.keys(schedule.slots)[index];
        for (const entry of relatedEntries(draft, schedule)) {
          if (entry.slot !== name) continue;
          Object.assign(entry, schedule.slots[name]);
          delete entry.slot;
        }
        delete schedule.slots[name];
      } else {
        schedule.overrides ??= {};
        const date = Object.keys(schedule.overrides)[index];
        if (weeklyAction === "add-override") {
          const next = draft.weeklyNewDate;
          if (!validDay(next)) throw new Error("请选择新增调整日期。");
          if (Object.hasOwn(schedule.overrides, next)) throw new Error("该日期已有临时调整。");
          if (Object.keys(schedule.overrides).length >= 64) throw new Error("最多设置 64 天临时调整。");
          schedule.overrides[next] = {action: "cancel"};
          draft.weeklyNewDate = "";
        } else if (weeklyAction === "remove-override") {
          delete schedule.overrides[date];
          draft.weeklyReplacements?.delete(date);
        } else if (weeklyAction === "add-replacement") {
          const entries = schedule.overrides[date].entries ??= [];
          if (entries.length >= 32) throw new Error("一天最多设置 32 项临时安排。");
          entries.push(blankEntry());
        } else if (weeklyAction === "remove-replacement") {
          schedule.overrides[date].entries.splice(Number(weeklySubindex), 1);
        }
      }
      draft.values[field] = JSON.stringify(schedule);
    }
    return true;
  }

  async function importFile(file) {
    if (file.size > maxBytes) throw new Error("课表文件最多 32 KB。");
    const raw = new TextDecoder("utf-8", {fatal: true}).decode(await file.arrayBuffer());
    const error = problem(raw);
    if (error || !raw.trim()) throw new Error(error || "请选择有效的课表 JSON 文件。");
    return raw.trim();
  }

  return {markup, input, action, problem, importFile, summary, rememberPanels};
})();
