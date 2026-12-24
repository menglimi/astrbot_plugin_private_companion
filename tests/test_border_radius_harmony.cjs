/* 统一圆角尺度体系与同心嵌套几何门禁。
 *
 * 验证五项不可退回的视觉不变量：
 * 1. tokens.css 是主站圆角唯一数据源，默认遵循 4px 偶数网格和谐阶梯，
 *    且 sharp / standard / round 三档全部为严格递增整数像素；
 * 2. 色彩主题（6 套 data-theme）与圆角几何彻底解耦，零 --skin-r-* 声明/引用，
 *    零粗暴 :root[data-radius] .panel 全局覆写；
 * 3. 首页视觉重点区严格遵守同心圆角公式 R_inner = max(4px, R_outer - pad)
 *    （天气条 16/8、3D 舞台 20 + HUD 12px 贴角精确 8px 同心圆角、底部 7 枚家具按钮 8px、
 *    左侧导航与滑块 8px 对齐、状态面板 16px 内边距 8px -> 子卡 8px 精确同心）；
 * 4. 严格收口 var(--r-pill) 白名单：全站非正圆交互按钮/HUD/分段条/工具条/超 22px 胶囊零残留，
 *    且全站嵌套容器-子元素圆角无反同心或等大挤压；
 * 5. 全站主界面零写死 px 圆角、零 calc() 幽灵小数圆角、零裸 999px、零圆角裁切左竖条反模式；
 * 6. sync_framework_page 同步出的工作区 bundle 携带与 tokens.css 一致的圆角阶梯。
 */
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const test = require('node:test');

const ROOT = path.resolve(__dirname, '..');
const HOUSE_DIR = path.join(ROOT, 'pages', '陪伴小屋');

function readHouseCss(name) {
  return fs.readFileSync(path.join(HOUSE_DIR, name), 'utf8');
}

function stripComments(css) {
  return css.replace(/\/\*[\s\S]*?\*\//g, m => '\n'.repeat((m.match(/\n/g) || []).length));
}

function extractBlocks(css, exactSelector) {
  const bodies = [];
  for (const m of css.matchAll(/([^{}]+)\{([^{}]+)\}/g)) {
    const selectors = m[1].split(',').map(s => s.replace(/\s+/g, ' ').trim());
    if (selectors.includes(exactSelector)) {
      bodies.push(m[2]);
    }
  }
  return bodies.join('\n');
}

function parseRadiusMap(block) {
  const map = {};
  for (const m of block.matchAll(/--(r-(?:micro|2xs|xs|sm|md|lg|xl|pill))\s*:\s*([^;}\n]+)/g)) {
    map[m[1]] = m[2].trim();
  }
  return map;
}

test('tokens.css 声明 4px 偶数网格默认圆角阶梯、eco 别名与三档整数 data-radius 模式', () => {
  const css = stripComments(readHouseCss('tokens.css'));

  // 默认 :root 阶梯
  const rootBlock = extractBlocks(css, ':root');
  const rootMap = parseRadiusMap(rootBlock);
  assert.deepEqual(rootMap, {
    'r-micro': '4px',
    'r-2xs': '4px',
    'r-xs': '6px',
    'r-sm': '8px',
    'r-md': '12px',
    'r-lg': '16px',
    'r-xl': '20px',
    'r-pill': '999px',
  }, '默认 :root 圆角阶梯必须精确匹配 4/4/6/8/12/16/20/999');

  // 跨生态 --eco-r-* 语义别名映射（6/8/12/16/20/999px 统一标尺）
  const expectedEco = {
    micro: 'r-xs',
    control: 'r-sm',
    subcard: 'r-md',
    panel: 'r-lg',
    stage: 'r-xl',
    pill: 'r-pill',
  };
  for (const [alias, target] of Object.entries(expectedEco)) {
    assert.match(
      rootBlock,
      new RegExp(`--eco-r-${alias}\\s*:\\s*var\\(--${target}\\)`),
      `缺少跨生态语义别名 --eco-r-${alias}: var(--${target})`,
    );
  }

  // sharp / standard / round 三档严格递增整数阶梯
  const expectedModes = {
    sharp: { 'r-micro': 2, 'r-2xs': 2, 'r-xs': 4, 'r-sm': 6, 'r-md': 8, 'r-lg': 12, 'r-xl': 16 },
    standard: { 'r-micro': 4, 'r-2xs': 4, 'r-xs': 6, 'r-sm': 8, 'r-md': 12, 'r-lg': 16, 'r-xl': 20 },
    round: { 'r-micro': 6, 'r-2xs': 6, 'r-xs': 8, 'r-sm': 10, 'r-md': 14, 'r-lg': 20, 'r-xl': 24 },
  };
  for (const [mode, expected] of Object.entries(expectedModes)) {
    const block = extractBlocks(css, `:root[data-radius="${mode}"]`);
    assert.ok(block, `缺少 :root[data-radius="${mode}"] 档位块`);
    const actual = parseRadiusMap(block);
    const ordered = [];
    for (const [key, num] of Object.entries(expected)) {
      assert.equal(actual[key], `${num}px`, `data-radius="${mode}" 的 --${key} 应为 ${num}px`);
      if (key !== 'r-2xs') ordered.push(num);
    }
    for (let i = 1; i < ordered.length; i += 1) {
      assert.ok(ordered[i] > ordered[i - 1], `data-radius="${mode}" 阶梯必须严格递增`);
    }
  }
});

test('色彩主题与圆角几何彻底解耦：6 套色板零圆角覆写、全站零 --skin-r-*、零粗暴 .panel 强覆写', () => {
  const tokensCss = stripComments(readHouseCss('tokens.css'));
  const themes = ['dawn', 'courtyard', 'dusk', 'night', 'walnut', 'contrast'];
  for (const theme of themes) {
    const block = extractBlocks(tokensCss, `:root[data-theme="${theme}"]`);
    assert.ok(block, `缺少色板 :root[data-theme="${theme}"]`);
    assert.equal(/--(?:skin-r|r)-[a-z0-9]+\s*:/.test(block), false,
      `色板 ${theme} 不应声明圆角令牌，应由 data-radius 独立控制`);
  }

  // 禁止粗暴覆写 .panel / .card
  for (const name of ['tokens.css', 'tokens-bridge.css']) {
    const css = stripComments(readHouseCss(name));
    assert.equal(/:root\[data-radius\]\s+\.panel\b/.test(css), false,
      `${name} 不应包含粗暴覆写 :root[data-radius] .panel`);
  }

  // 全站零 --skin-r-*
  for (const name of fs.readdirSync(HOUSE_DIR).filter(f => f.endsWith('.css') && !['bundle.css', 'home-bundle.css', 'subpages-bundle.css'].includes(f))) {
    const css = stripComments(readHouseCss(name));
    assert.equal(css.includes('--skin-r-'), false, `${name} 不应再引用或声明 --skin-r-*`);
  }
});

test('首页同心几何规范：3D 舞台 HUD 与底部家具钮统一 8px 精确同心、零 999px 大胶囊', () => {
  const homeCss = stripComments(readHouseCss('home.css'));
  const shellCss = stripComments(readHouseCss('shell.css'));
  const stylesCss = stripComments(readHouseCss('styles.css'));
  const motionCss = stripComments(readHouseCss('page-motion.css'));

  // 1. 顶部天气条 16px > 刷新按钮 8px
  assert.match(extractBlocks(homeCss, '.home-environment'), /border-radius\s*:\s*var\(--r-lg\)/);
  assert.match(extractBlocks(homeCss, '.home-environment-refresh'), /border-radius\s*:\s*var\(--r-sm\)/);

  // 2. 3D 舞台 20px；舞台三大 HUD（角色/操作/提示）12px(sp-3) 贴角精确同心 20 - 12 = 8px (var(--r-sm))，严禁 999px 大胶囊
  assert.match(extractBlocks(shellCss, '.stage-region .room-stage'), /border-radius\s*:\s*var\(--r-xl\)/);
  assert.match(extractBlocks(stylesCss, '.room-stage'), /border-radius\s*:\s*var\(--r-xl\)/);
  const stageOverlay = extractBlocks(shellCss, '.stage-overlay');
  assert.match(stageOverlay, /top\s*:\s*var\(--sp-3\)/);
  assert.match(stageOverlay, /right\s*:\s*var\(--sp-3\)/);
  const stageRole = extractBlocks(shellCss, '.stage-role');
  assert.match(stageRole, /top\s*:\s*var\(--sp-3\)/);
  assert.match(stageRole, /left\s*:\s*var\(--sp-3\)/);
  assert.match(stageRole, /border-radius\s*:\s*var\(--r-sm\)/);
  assert.doesNotMatch(stageRole, /--r-pill|999px/);
  const stageRolePicker = extractBlocks(shellCss, '.stage-role-picker');
  assert.match(stageRolePicker, /border-radius\s*:\s*var\(--r-xs\)/);
  assert.doesNotMatch(stageRolePicker, /--r-pill|999px/);
  const stageOverlayBtn = extractBlocks(shellCss, '.stage-overlay-button');
  assert.match(stageOverlayBtn, /border-radius\s*:\s*var\(--r-sm\)/);
  assert.doesNotMatch(stageOverlayBtn, /--r-pill|999px/);
  const voxelHint = extractBlocks(stylesCss, '.voxel-hint');
  assert.match(voxelHint, /left\s*:\s*var\(--sp-3\)/);
  assert.match(voxelHint, /bottom\s*:\s*var\(--sp-3\)/);
  assert.match(voxelHint, /border-radius\s*:\s*var\(--r-sm\)/);
  assert.doesNotMatch(voxelHint, /--r-pill|999px/);

  // 3. 底部 7 枚家具按钮统一 var(--r-sm) (8px)，绝不使用 999px 大胶囊
  const furnitureBtn = extractBlocks(shellCss, '.stage-furniture-strip button');
  assert.match(furnitureBtn, /border-radius\s*:\s*var\(--r-sm\)/);
  assert.doesNotMatch(furnitureBtn, /--r-pill|999px/);

  // 4. 移动端悬浮收起态角色卡精确同心：12px 外框 (pad 4px) -> 8px 内嵌头像 (12 - 4 = 8px)
  const roleCardPill = extractBlocks(shellCss, 'body:not(.room-editing) #homeShell[data-away="true"] .stage-role-card-pill:not([hidden])');
  assert.match(roleCardPill, /border-radius\s*:\s*var\(--r-md\)/);
  assert.doesNotMatch(roleCardPill, /--r-pill|999px/);
  assert.match(extractBlocks(shellCss, '.stage-role-card-pill-avatar'), /border-radius\s*:\s*var\(--r-sm\)/);

  // 5. 搜索弹窗分段切换器精确同心：12px 轨道 (pad 4px) -> 8px 按钮 (12 - 4 = 8px)
  const searchScope = extractBlocks(stylesCss, '.search-scope');
  assert.match(searchScope, /border-radius\s*:\s*var\(--r-md\)/);
  assert.match(extractBlocks(stylesCss, '.search-scope button'), /border-radius\s*:\s*var\(--r-sm\)/);

  // 6. 左侧导航按钮与滑动指示器统一 var(--r-sm)，且改用内缩 ::before 竖条
  assert.match(extractBlocks(shellCss, '.shell-nav-link'), /border-radius\s*:\s*var\(--r-sm\)/);
  assert.match(extractBlocks(motionCss, '.shell-nav-indicator'), /border-radius\s*:\s*var\(--r-sm\)/);
  assert.match(extractBlocks(shellCss, '.shell-nav-link[aria-current="page"]::before'), /border-radius\s*:\s*var\(--r-pill\)/);
  assert.match(extractBlocks(motionCss, '.shell-nav-indicator::before'), /border-radius\s*:\s*var\(--r-pill\)/);

  // 7. 首页状态看板精确同心：外框 var(--r-lg)=16px，内边距 var(--sp-2)=8px，内卡 var(--r-sm)=8px (16 - 8 = 8)
  const boardB2 = extractBlocks(homeCss, '.home-state-board.is-b2');
  assert.match(boardB2, /padding\s*:\s*var\(--sp-2\)/);
  assert.match(boardB2, /border-radius\s*:\s*var\(--r-lg\)/);
  assert.match(extractBlocks(homeCss, '.home-state-hero'), /border-radius\s*:\s*var\(--r-sm\)/);
  assert.match(extractBlocks(homeCss, '.home-state-row'), /border-radius\s*:\s*var\(--r-sm\)/);
  assert.match(extractBlocks(homeCss, '.home-state-point'), /border-radius\s*:\s*var\(--r-sm\)/);
  const stateOpen = extractBlocks(homeCss, '.home-state-open');
  assert.match(stateOpen, /top\s*:\s*var\(--sp-3\)/);
  assert.match(stateOpen, /right\s*:\s*var\(--sp-3\)/);

  // 8. 三档 data-radius（sharp/standard/round）均严格满足核心同心公式 R_inner = max(4, R_outer - pad)
  const tokensCss = stripComments(readHouseCss('tokens.css'));
  const modes = {
    sharp: { padHud: 10, padBoard: 6, padTab: 2 },
    standard: { padHud: 12, padBoard: 8, padTab: 4 },
    round: { padHud: 14, padBoard: 10, padTab: 4 },
  };
  for (const [mode, pads] of Object.entries(modes)) {
    const map = parseRadiusMap(extractBlocks(tokensCss, `:root[data-radius="${mode}"]`));
    const px = k => Number.parseInt(map[k], 10);
    assert.equal(px('r-xl') - pads.padHud, px('r-sm'), `${mode}: 舞台(${px('r-xl')}) - ${pads.padHud} 应等于 HUD(${px('r-sm')})`);
    assert.equal(px('r-lg') - pads.padBoard, px('r-sm'), `${mode}: 看板(${px('r-lg')}) - ${pads.padBoard} 应等于内卡(${px('r-sm')})`);
    assert.equal(px('r-md') - pads.padTab, px('r-sm'), `${mode}: 轨(${px('r-md')}) - ${pads.padTab} 应等于项(${px('r-sm')})`);
  }
});

test('全站 --r-pill 严格白名单与嵌套同心守卫：零交互大胶囊、零超 22px 胶囊标签、零反同心嵌套', () => {
  const pillViolations = [];
  const nestViolations = [];
  const R_VAL = {
    '--r-micro': 4, '--r-2xs': 4, '--r-xs': 6, '--r-sm': 8,
    '--r-md': 12, '--r-lg': 16, '--r-xl': 20, '--r-pill': 999,
    '--t-tab-radius': 8, '--t-tab-track-radius': 12,
    '--field-radius': 8, '--radius': 12, '--m-r': 12,
  };
  const SP_VAL = { '--sp-1': 4, '--sp-2': 8, '--sp-3': 12, '--sp-4': 16, '--sp-5': 22, '--sp-6': 30 };
  const switchExactAllow = new Set([
    '.model-switch i', '.model-switch i::after', '.switch', '.switch::after',
    '.wb-switch-track', '.wb-switch-thumb', '.all-feature-toggle-visual',
    '.model-tabs .c', '.self-page .wb-journal .wb-identity-picker .wb-source-count',
  ]);

  for (const name of fs.readdirSync(HOUSE_DIR).filter(f => f.endsWith('.css') && !['bundle.css', 'home-bundle.css', 'subpages-bundle.css', 'tokens.css', 'tokens-bridge.css'].includes(f))) {
    const css = stripComments(readHouseCss(name));
    const parsedRules = [];

    for (const m of css.matchAll(/([^{}]+)\{([^{}]+)\}/g)) {
      const sel = m[1].replace(/\s+/g, ' ').trim();
      const body = m[2];
      const sl = sel.toLowerCase();
      const nb = body.replace(/\s+/g, '');

      // 1. 收集带圆角与内边距的规则用于嵌套同心校验
      const rm = body.match(/border-radius\s*:\s*([^;]+)/);
      if (rm) {
        let rNum = null;
        for (const [k, v] of Object.entries(R_VAL)) {
          if (rm[1].includes(`var(${k}`)) { rNum = v; break; }
        }
        let pad = null;
        const pm = body.match(/(?<![-\w])padding\s*:\s*([^;]+)/);
        if (pm) {
          const p0 = pm[1].trim().split(/\s+/)[0];
          if (p0.startsWith('var(') && p0.endsWith(')')) {
            pad = SP_VAL[p0.slice(4, -1)] ?? null;
          } else if (/^\d+px$/.test(p0)) {
            pad = Number.parseInt(p0, 10);
          }
        }
        if (rNum !== null) parsedRules.push({ sel, rNum, pad });
      }

      // 2. 校验 var(--r-pill) 白名单
      if (!body.includes('var(--r-pill)')) continue;
      if (switchExactAllow.has(sel)) continue;
      if (/scrollbar|slider-runnable-track|slider-thumb|range-track|range-thumb|meter|progress/.test(sl)) continue;
      if (/::(?:before|after)/.test(sel) && /(?:width|height)\s*:\s*[1-6]px/.test(body)) continue;
      const wm = body.match(/(?<![-\w])width\s*:\s*([0-9.]+(?:px|rem|em))/);
      const hm = body.match(/(?<![-\w])height\s*:\s*([0-9.]+(?:px|rem|em))/);
      if (wm && hm && wm[1] === hm[1]) continue; // 正圆头像/圆点/正圆微型按钮
      if (hm && /^([1-9]|1[0-2])px$/.test(hm[1])) continue; // 细进度条/轨道/竖条
      if (wm && hm && /switch|toggle-visual|toggle-track|care-track|config-toggle>span|model-switch/.test(sl)) continue;

      const isInteractive = nb.includes('cursor:pointer')
        || /(?:^|[\s>,+~])(?:button|a|input|select|summary)(?:$|[\s.:#\[>+~])/.test(sl)
        || /-btn|button|-tab|-filter|-action|-link|-picker|-close|-reset|-clear|-manage|-apply|-allow|-open|-refresh|-copy|-jump|-opt|stage-role|stage-overlay|voxel-hint|room-stage::after|furniture|dock|segment|unit-switch|stepper/.test(sl);
      const mhm = body.match(/min-height\s*:\s*(\d+)px/);
      const hmPx = body.match(/(?<![-\w])height\s*:\s*(\d+)px/);
      const mh = mhm ? Number.parseInt(mhm[1], 10) : (hmPx ? Number.parseInt(hmPx[1], 10) : 0);
      const pm = body.match(/(?<![-\w])padding\s*:\s*([^;]+)/);
      const p0 = pm ? pm[1].trim().split(/\s+/)[0] : '';
      const tallPad = ['var(--sp-1)', 'var(--sp-2)', 'var(--sp-3)', 'var(--sp-4)'].includes(p0) || /^(?:[3-9]|[1-9]\d)px$/.test(p0);

      if (isInteractive) {
        pillViolations.push(`${name}: 交互控件不应使用 --r-pill (${sel})`);
      } else if (mh > 22 || tallPad) {
        pillViolations.push(`${name}: 高度超过 22px 的非正圆标签/容器不应使用 --r-pill (${sel})`);
      }
    }

    // 3. 校验同文件直接父子选择器的同心圆角关系
    for (const parent of parsedRules) {
      if (parent.rNum >= 999 || parent.pad === null) continue;
      for (const child of parsedRules) {
        if (child.sel === parent.sel || child.sel.includes('::') || child.rNum >= 999) continue;
        if (child.sel.startsWith(parent.sel + ' ') || child.sel.startsWith(parent.sel + '>')) {
          if (child.rNum > parent.rNum || (child.rNum === parent.rNum && parent.pad >= 4)) {
            nestViolations.push(`${name}: 非同心嵌套 ${parent.sel}(r=${parent.rNum}, pad=${parent.pad}) -> ${child.sel}(r=${child.rNum})`);
          }
        }
      }
    }
  }

  assert.deepEqual(pillViolations, [], '发现超出白名单的 --r-pill 用法：\n' + pillViolations.join('\n'));
  assert.deepEqual(nestViolations, [], '发现非同心圆角嵌套：\n' + nestViolations.join('\n'));
});

test('workspace-bundles 同步携带统一的 4px 偶数网格圆角阶梯', () => {
  const bundleDir = path.join(HOUSE_DIR, 'workspace-bundles');
  const files = fs.readdirSync(bundleDir).filter(f => f.endsWith('.js'));
  assert.ok(files.length >= 6, '应存在 6 份工作区同步产物');
  for (const name of files) {
    const content = fs.readFileSync(path.join(bundleDir, name), 'utf8');
    assert.match(content, /--r-2xs:\s*4px/, `${name} 缺少 --r-2xs: 4px`);
    assert.match(content, /--r-sm:\s*8px/, `${name} 缺少 --r-sm: 8px`);
    assert.match(content, /--r-md:\s*12px/, `${name} 缺少 --r-md: 12px`);
    assert.match(content, /--r-lg:\s*16px/, `${name} 缺少 --r-lg: 16px`);
    assert.match(content, /--r-xl:\s*20px/, `${name} 缺少 --r-xl: 20px`);
    assert.equal(content.includes('--skin-r-'), false, `${name} 不应携带废弃 --skin-r-*`);
  }
});

test('全站主界面零写死 px 圆角、零 calc() 幽灵小数、零裸 999px、零圆角裁切左竖条反模式', () => {
  const radiusPropRe = /border(?:-(?:top|bottom)-(?:left|right)|-(?:start|end)-(?:start|end))?-radius\s*:\s*([^;{}]+)/g;
  const allowedTokenRe = /^(?:0(?:px)?|50%|100%|28%|inherit|initial|unset|var\(\s*--(?:r-(?:micro|2xs|xs|sm|md|lg|xl|pill)|eco-r-(?:micro|control|subcard|panel|stage|pill)|t-tab-(?:radius|track-radius)|field-radius|radius|m-r|entrance-radius)(?:\s*,\s*(?:0px|var\(\s*--r-(?:micro|2xs|xs|sm|md|lg|xl|pill)\s*\)))?\s*\))$/;
  const allowUnroundedInset = new Set(['.maint-table--pin tbody tr:hover td:first-child']);

  const violations = [];
  for (const name of fs.readdirSync(HOUSE_DIR).filter(f => f.endsWith('.css') && !['bundle.css', 'home-bundle.css', 'subpages-bundle.css'].includes(f))) {
    const css = stripComments(readHouseCss(name));
    for (const m of css.matchAll(radiusPropRe)) {
      const val = m[1].trim().replace(/\s*!important\s*$/, '');
      if (val.includes('calc(')) {
        violations.push(`${name}: 幽灵小数圆角 ${m[0].trim()}`);
        continue;
      }
      // 顶层按空格拆分
      const tokens = [];
      let buf = '';
      let depth = 0;
      for (const ch of val) {
        if (ch === '(') { depth += 1; buf += ch; }
        else if (ch === ')') { depth = Math.max(0, depth - 1); buf += ch; }
        else if (/\s/.test(ch) && depth === 0) { if (buf) { tokens.push(buf); buf = ''; } }
        else { buf += ch; }
      }
      if (buf) tokens.push(buf);
      for (const tok of tokens) {
        if (tok === '/') continue;
        if (!allowedTokenRe.test(tok)) {
          violations.push(`${name}: 非令牌圆角 ${m[0].trim()} (${tok})`);
        }
      }
    }
    for (const m of css.matchAll(/([^{}]+)\{([^{}]+)\}/g)) {
      const sel = m[1].replace(/\s+/g, ' ').trim();
      const body = m[2];
      const hasRad = [...body.matchAll(radiusPropRe)].some(r => !/^0(?:px)?$/.test(r[1].trim()));
      if (hasRad && /border-left\s*:\s*[2-9](?:\.\d+)?px\b/.test(body)) {
        violations.push(`${name}: 圆角 + border-left 裁角反模式 (${sel})`);
      }
      if (/box-shadow\s*:[^;]*\binset\s+[2-9](?:\.\d+)?px\s+0\b/.test(body) && !allowUnroundedInset.has(sel)) {
        violations.push(`${name}: inset 左竖条裁角反模式 (${sel})`);
      }
    }
  }
  assert.deepEqual(violations, [], '发现圆角规范违规：\n' + violations.join('\n'));
});

test('语音模型页严格 5 级同心圆角几何规范（扁平 BEM 嵌套防反同心守卫）', () => {
  const tokensCss = stripComments(readHouseCss('tokens.css'));
  const modelsCss = stripComments(readHouseCss('models-page.css'));
  const modelsJs = fs.readFileSync(path.join(HOUSE_DIR, 'models-page.js'), 'utf8');

  function extractRadiusToken(css, exactSel) {
    const block = extractBlocks(css, exactSel);
    assert.ok(block, `models-page.css 缺少预期选择器：${exactSel}`);
    const m = block.match(/border-radius\s*:\s*([^;}\n]+)/);
    assert.ok(m, `${exactSel} 必须显式声明 border-radius`);
    return m[1].trim();
  }

  function resolveTokenPx(tokenExpr, modeMap) {
    if (tokenExpr === '50%') return Infinity;
    const m = tokenExpr.match(/var\(\s*(--[a-z0-9-]+)\s*\)/);
    assert.ok(m, `非法圆角声明（非令牌）：${tokenExpr}`);
    const tok = m[1];
    if (tok === '--m-r') return Number.parseInt(modeMap['r-md'], 10);
    if (tok === '--m-rs') return Number.parseInt(modeMap['r-sm'], 10);
    const key = tok.slice(2);
    assert.ok(modeMap[key], `tokens.css 缺少令牌 ${tok}`);
    return Number.parseInt(modeMap[key], 10);
  }

  // 1. 扁平 BEM 显式嵌套图：每一对 [外层, 内层, 允许最大差值或严格小于] 必须在 sharp / standard / round 三档全部严格递减
  const bemPairs = [
    ['.model-voice>.model-card', '.model-vtabs button', 'L0 卡片 -> L1 语种卡'],
    ['.model-voice>.model-card', '.model-voice-fb-box', 'L0 卡片 -> L1 备用列'],
    ['.model-voice>.model-card', '.model-vmatrix', 'L0 卡片 -> L1 渠道矩阵'],
    ['.model-voice>.model-card', '.model-voice-chain-bar', 'L0 卡片 -> L2 生效链路条'],
    ['.model-voice-stickybar', '.model-voice-stickybar .model-switches', 'L0 吸顶条 -> L2 作用域轨'],
    ['.model-voice-stickybar', '.model-voice-stickybar .button.small', 'L0 吸顶条 -> L2 按钮'],
    ['.model-voice-stickybar .model-switches', '.model-voice-stickybar .model-switches button', 'L2 作用域轨 -> L3 作用域项'],
    ['.model-vtabs button', '.model-voice-pill-tag', 'L1 语种卡 -> L3 跟随标签'],
    ['.model-voice-chain-bar', '.model-voice-chain-node', 'L2 链路条 -> L3 链路节点'],
    ['.model-voice-fb-box', '.model-voice-fb-tabs', 'L1 备用列 -> L2 分语种轨'],
    ['.model-voice-fb-box', '.model-voice-fb-row', 'L1 备用列 -> L2 备用条目'],
    ['.model-voice-fb-box', '.model-voice-fb-empty', 'L1 备用列 -> L2 空态槽'],
    ['.model-voice-fb-tabs', '.model-voice-fb-tab', 'L2 分语种轨 -> L3 分语种项'],
    ['.model-voice-fb-tab', '.model-voice-fb-tab-badge', 'L3 分语种项 -> L4 计数徽标'],
    ['.model-voice-fb-row', '.model-voice-fb-rank', 'L2 备用条目 -> L4 序号标'],
    ['.model-voice-fb-row', '.model-voice-fb-op', 'L2 备用条目 -> L3 幽灵图标钮'],
    ['.model-voice-fb-row', '.model-voice-inline-link', 'L2 备用条目 -> L4 移除重复芯片'],
    ['.model-vmatrix', '.model-vmatrix-clear', 'L1 渠道矩阵 -> L4 全部跟随钮'],
  ];

  // 2. 禁止 --r-pill 文本胶囊与 50% 序号圆圈回流
  assert.doesNotMatch(extractRadiusToken(modelsCss, '.model-voice-pill-tag'), /--r-pill|999px|50%/);
  assert.doesNotMatch(extractRadiusToken(modelsCss, '.model-voice-chain-node'), /--r-pill|999px|50%/);
  assert.doesNotMatch(extractRadiusToken(modelsCss, '.model-voice-fb-rank'), /--r-pill|999px|50%/);

  // 3. 禁止 .model-note 假输入框回流到 .model-voice-fb-box（反同心 12px > 8px 根因）
  const fbCardSection = modelsJs.slice(
    modelsJs.indexOf('function voiceFallbackCardMarkup'),
    modelsJs.indexOf('function voicePane'),
  );
  assert.ok(fbCardSection.length > 200, '未能定位 voiceFallbackCardMarkup 模板段');
  assert.equal(fbCardSection.includes('class="model-note"'), false,
    'voiceFallbackCardMarkup / voiceLangFallbackCardMarkup 不得再嵌套 .model-note 边框假输入框，应使用无框 .model-voice-fb-desc');

  // 4. 在 sharp / standard / round 三档下逐对校验严格同心递减（R_inner < R_outer）
  for (const mode of ['sharp', 'standard', 'round']) {
    const modeMap = parseRadiusMap(extractBlocks(tokensCss, `:root[data-radius="${mode}"]`));
    for (const [outerSel, innerSel, label] of bemPairs) {
      const outerPx = resolveTokenPx(extractRadiusToken(modelsCss, outerSel), modeMap);
      const innerPx = resolveTokenPx(extractRadiusToken(modelsCss, innerSel), modeMap);
      assert.ok(
        innerPx < outerPx,
        `[${mode}] 语音页扁平 BEM 反同心/等大挤压：${label} (${outerSel} ${outerPx}px -> ${innerSel} ${innerPx}px)`,
      );
    }
    // 吸顶条精确同心校验：R_outer (r-lg) - pad (sp-2=8px) === R_inner (r-sm) 在 standard 档精确相等
    if (mode === 'standard') {
      const barPx = resolveTokenPx(extractRadiusToken(modelsCss, '.model-voice-stickybar'), modeMap);
      const ctrlPx = resolveTokenPx(extractRadiusToken(modelsCss, '.model-voice-stickybar .button.small'), modeMap);
      assert.equal(barPx - 8, ctrlPx, 'standard 档吸顶栏必须满足 16px - 8px = 8px 精确同心');
    }
  }
});
