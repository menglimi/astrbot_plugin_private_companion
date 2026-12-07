/* 统一圆角尺度体系与同心嵌套几何门禁。
 *
 * 验证五项不可退回的视觉不变量：
 * 1. tokens.css 是主站圆角唯一数据源，默认遵循 4px 偶数网格和谐阶梯，
 *    且 sharp / standard / round 三档全部为严格递增整数像素；
 * 2. 色彩主题（6 套 data-theme）与圆角几何彻底解耦，零 --skin-r-* 声明/引用，
 *    零粗暴 :root[data-radius] .panel 全局覆写；
 * 3. 首页视觉重点区满足同心圆角与对齐法则（天气条 16/8、3D 舞台 20 + HUD 12px 贴角全胶囊、
 *    左侧导航与滑块 8px 对齐、状态面板 16px 内边距 8px -> 子卡 8px 精确同心）；
 * 4. 全站主界面零写死 px 圆角、零 calc() 幽灵小数圆角、零裸 999px、零圆角裁切左竖条反模式；
 * 5. sync_framework_page 同步出的工作区 bundle 携带与 tokens.css 一致的圆角阶梯。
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
  for (const name of fs.readdirSync(HOUSE_DIR).filter(f => f.endsWith('.css') && f !== 'bundle.css')) {
    const css = stripComments(readHouseCss(name));
    assert.equal(css.includes('--skin-r-'), false, `${name} 不应再引用或声明 --skin-r-*`);
  }
});

test('首页视觉精细化契约：同心圆角、3D 舞台 HUD 12px 贴角全胶囊、导航与滑块 8px 一致', () => {
  const homeCss = stripComments(readHouseCss('home.css'));
  const shellCss = stripComments(readHouseCss('shell.css'));
  const stylesCss = stripComments(readHouseCss('styles.css'));
  const motionCss = stripComments(readHouseCss('page-motion.css'));

  // 1. 顶部天气条 16px > 刷新按钮 8px
  assert.match(extractBlocks(homeCss, '.home-environment'), /border-radius\s*:\s*var\(--r-lg\)/);
  assert.match(extractBlocks(homeCss, '.home-environment-refresh'), /border-radius\s*:\s*var\(--r-sm\)/);

  // 2. 3D 舞台 20px；舞台三大 HUD（角色/操作/提示）统一 12px(sp-3) 边距 + 全胶囊
  assert.match(extractBlocks(shellCss, '.stage-region .room-stage'), /border-radius\s*:\s*var\(--r-xl\)/);
  assert.match(extractBlocks(stylesCss, '.room-stage'), /border-radius\s*:\s*var\(--r-xl\)/);
  const stageOverlay = extractBlocks(shellCss, '.stage-overlay');
  assert.match(stageOverlay, /top\s*:\s*var\(--sp-3\)/);
  assert.match(stageOverlay, /right\s*:\s*var\(--sp-3\)/);
  const stageRole = extractBlocks(shellCss, '.stage-role');
  assert.match(stageRole, /top\s*:\s*var\(--sp-3\)/);
  assert.match(stageRole, /left\s*:\s*var\(--sp-3\)/);
  assert.match(stageRole, /border-radius\s*:\s*var\(--r-pill\)/);
  assert.match(extractBlocks(shellCss, '.stage-role-picker'), /border-radius\s*:\s*var\(--r-pill\)/);
  assert.match(extractBlocks(shellCss, '.stage-overlay-button'), /border-radius\s*:\s*var\(--r-pill\)/);
  const voxelHint = extractBlocks(stylesCss, '.voxel-hint');
  assert.match(voxelHint, /left\s*:\s*var\(--sp-3\)/);
  assert.match(voxelHint, /bottom\s*:\s*var\(--sp-3\)/);
  assert.match(voxelHint, /border-radius\s*:\s*var\(--r-pill\)/);

  // 3. 左侧导航按钮与滑动指示器统一 var(--r-sm)，且改用内缩 ::before 竖条
  assert.match(extractBlocks(shellCss, '.shell-nav-link'), /border-radius\s*:\s*var\(--r-sm\)/);
  assert.match(extractBlocks(motionCss, '.shell-nav-indicator'), /border-radius\s*:\s*var\(--r-sm\)/);
  assert.match(extractBlocks(shellCss, '.shell-nav-link[aria-current="page"]::before'), /border-radius\s*:\s*var\(--r-pill\)/);
  assert.match(extractBlocks(motionCss, '.shell-nav-indicator::before'), /border-radius\s*:\s*var\(--r-pill\)/);

  // 4. 首页状态看板精确同心：外框 var(--r-lg)=16px，内边距 var(--sp-2)=8px，内卡 var(--r-sm)=8px (16 - 8 = 8)
  const boardB2 = extractBlocks(homeCss, '.home-state-board.is-b2');
  assert.match(boardB2, /padding\s*:\s*var\(--sp-2\)/);
  assert.match(boardB2, /border-radius\s*:\s*var\(--r-lg\)/);
  assert.match(extractBlocks(homeCss, '.home-state-hero'), /border-radius\s*:\s*var\(--r-sm\)/);
  assert.match(extractBlocks(homeCss, '.home-state-row'), /border-radius\s*:\s*var\(--r-sm\)/);
  assert.match(extractBlocks(homeCss, '.home-state-point'), /border-radius\s*:\s*var\(--r-sm\)/);
  const stateOpen = extractBlocks(homeCss, '.home-state-open');
  assert.match(stateOpen, /top\s*:\s*var\(--sp-3\)/);
  assert.match(stateOpen, /right\s*:\s*var\(--sp-3\)/);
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
  for (const name of fs.readdirSync(HOUSE_DIR).filter(f => f.endsWith('.css') && f !== 'bundle.css')) {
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
