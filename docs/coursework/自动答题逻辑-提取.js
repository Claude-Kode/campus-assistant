/*
 * ============================================================================
 * 网课小助手 v0.2.9 - 自动答题逻辑提取版
 * 源文件: campus\🥇超星学习通｜知到智慧树--网课小助手-...-0.2.9.txt
 *
 * 本文件只包含"自动答题"相关的逻辑:
 *   1. 题库答案查询 API (search.tikuhai.com) 与答案提取
 *   2. 题目文本清洗, 选项相似度匹配, 判断题识别
 *   3. 超星视频弹题的监听, 自动选择, 提交与重试枚举
 *   4. 超星章节作业 / 新版作业 / 考试 的题目解析与填写
 *   5. 智慧树考试的题目解析, 填写与页面脚本拦截
 *   6. 上述流程的入口函数
 *
 * 不包含: 视频播放控制, 章节任务点遍历, 文档/电子书阅读, 设置面板 UI,
 *         Vue 面板渲染, 公告等与答题无关的功能.
 *
 * 依赖适配层是提取时补的 (原脚本依赖油猴 API, pinia, vue, ElementPlus).
 * 每个功能块上方标注了在原脚本中的行号范围, 方便对照修改.
 * ============================================================================
 */

// ============================================================================
// 0. 依赖适配层 (提取时补充, 原脚本中对应油猴 API / 打包后的运行时)
// ============================================================================

var __defProp = Object.defineProperty;
var __defNormalProp = (obj, key, value) => key in obj ? __defProp(obj, key, { enumerable: true, configurable: true, writable: true, value }) : obj[key] = value;
var __publicField = (obj, key, value) => {
  __defNormalProp(obj, typeof key !== "symbol" ? key + "" : key, value);
  return value;
};

// 原脚本从油猴 API 注入的变量, 这里给出最小兼容实现.
const _GM_info = typeof GM_info !== "undefined" ? GM_info : {
  script: { name: "网课小助手", author: "isMobile", namespace: "noshuang", version: "0.2.9", description: "自动答题逻辑提取版" }
};
const _GM_getValue = typeof GM_getValue === "function" ? GM_getValue : (key, def) => {
  try { const v = localStorage.getItem(key); return v == null ? def : v; } catch { return def; }
};
const _GM_setValue = typeof GM_setValue === "function" ? GM_setValue : (key, val) => {
  try { localStorage.setItem(key, String(val)); } catch {}
};
const _GM_getResourceText = typeof GM_getResourceText === "function" ? GM_getResourceText : () => "";
const _GM_xmlhttpRequest = typeof GM_xmlhttpRequest === "function" ? GM_xmlhttpRequest : (details) => {
  throw new Error("提取版需要在油猴环境运行, 或自行把 _GM_xmlhttpRequest 替换为 fetch");
};
const _unsafeWindow = typeof unsafeWindow !== "undefined" ? unsafeWindow : window;
// 原脚本使用 vue.reactive 包装题目对象供 UI 响应式展示, 逻辑层不需要响应式.
const vue = { reactive: (target) => target };



// 原脚本使用 pinia 管理配置 / 日志 / 题目列表 (见原脚本 719-894 行).
// 这里用普通对象复刻相同的数据结构, 修改配置时直接改下面的默认值即可.
let __configStore = null;
const createDefaultConfig = () => ({
  version: "0.2.9",
  isMinus: false,
  position: { x: "800px", y: "200px" },
  menuIndex: "0",
  platformName: "cx",
  platformParams: {
    cx: {
      name: "超星网课助手",
      parts: [
        {
          name: "章节设置",
          params: [
            { name: "章节作业自动提交", value: true, type: "boolean" },
            { name: "是否自动下一章节", value: true, type: "boolean" },
            { name: "只答题，不做其他", value: false, type: "boolean" },
            { name: "视频弹题自动处理", value: true, type: "boolean" }
          ]
        },
        {
          name: "考试设置",
          params: [{ name: "是否自动切换", value: true, type: "boolean" }]
        }
      ]
    },
    zhs: {
      name: "智慧树网课助手",
      parts: [{ name: "答题设置", params: [{ name: "是否自动切换", value: true, type: "boolean" }] }]
    }
  },
  otherParams: {
    name: "其他参数",
    params: [
      { name: "切换、答题间隔，单位秒", value: 3, type: "number", min: 1 },
      { name: "正确率达到多少自动提交", value: 85, type: "number" },
      { name: "答案相似度超过多少选择", value: 85, type: "number", min: 0, max: 100, step: 1 }
    ]
  },
  queryApis: [{ name: "题库", token: "", url: "https://search.tikuhai.com" }]
});
const useConfigStore = () => {
  if (!__configStore) __configStore = createDefaultConfig();
  return __configStore;
};
const __logStore = {
  logList: [],
  addLog(message, type) {
    this.logList.push({ message, time: new Date().toTimeString().slice(0, 8), type });
    if (typeof console !== "undefined") console.log("[自动答题][" + type + "] " + message);
  }
};
const useLogStore = () => __logStore;
const __questionStore = {
  questionList: [],
  addQuestion(question) { this.questionList.push(question); },
  clearQuestion() { this.questionList = []; }
};
const useQuestionStore = () => __questionStore;


// ============================================================================
// 1. 脚本信息, 题库 API 常量, 响应解析, 答案提取 (原脚本 106-147 行)
// ============================================================================
const getScriptInfo = () => {
  return {
    name: _GM_info.script.name,
    author: _GM_info.script.author,
    namespace: _GM_info.script.namespace,
    version: _GM_info.script.version,
    description: _GM_info.script.description
  };
};
const OPEN_API_BASE_URL = "https://search.tikuhai.com";
const EXACT_SEARCH_PATH = "/api/open/v1/search/exact";
const isObject = (value) => value !== null && typeof value === "object" && !Array.isArray(value);
const apiError = (message, status) => ({
  success: false,
  data: null,
  error: {
    code: status && status >= 400 ? `HTTP_${status}` : "CLIENT_ERROR",
    message,
    details: null
  },
  meta: null
});
const parseExactResponse = (payload, _status, _question) => {
  if (!isObject(payload) || typeof payload.success !== "boolean" || !("data" in payload) || !("error" in payload) || !("meta" in payload)) {
    return apiError("接口响应格式不正确");
  }
  return payload;
};
const getAnswerValues = (response, question) => {
  var _a;
  if (!response.success || !response.data || !Array.isArray(response.data.items))
    return null;
  const items = response.data.items;
  const stem = ((_a = question.searchText) == null ? void 0 : _a.stem) ?? question.title;
  const matches = items.length === 1 ? items : items.filter((item) => item.stem === stem);
  const answer = matches.length === 1 ? matches[0].answer : null;
  if (!answer || !Array.isArray(answer.values) || answer.values.length === 0)
    return null;
  if (answer.kind === "none" || answer.kind === "missing")
    return null;
  return answer.values;
};

// ============================================================================
// 2. 题目文本抽取, 选项清洗, 判断题识别, 视频弹题答案匹配 (原脚本 148-345 行)
// ============================================================================
function extractRawTextFromElement(element) {
  if (!element)
    return "";
  const visit = (node) => {
    if (node.nodeType === 3 || node.nodeType === 4)
      return node.nodeValue || "";
    if (node.nodeType === 11) {
      return Array.from(node.childNodes).map(visit).join("");
    }
    if (node.nodeType !== 1)
      return "";
    const current = node;
    if (current.tagName.toLowerCase() === "img") {
      const src = current.getAttribute("src");
      return src == null ? "<img>" : `<img src="${src}">`;
    }
    if (current.tagName.toLowerCase() === "br")
      return "\n";
    return Array.from(current.childNodes).map(visit).join("");
  };
  return visit(element);
}
function extractRawTextFromHtml(html, ownerDocument) {
  if (html == null || html === "")
    return "";
  const documentRef = ownerDocument || (typeof document !== "undefined" ? document : null);
  if (!documentRef)
    return html;
  const container = documentRef.createElement("div");
  container.innerHTML = html;
  return extractRawTextFromElement(container);
}
function stripOptionLabel(text) {
  if (text == null)
    return "";
  return text.replace(/^\s*[A-Za-z]\s*[.．、:：\]\)]/, "");
}
function stripQuestionTypeLabel(text) {
  if (text == null)
    return "";
  return text.replace(/^\s*[【\[]\s*(?:(?:单选|多选|单项选择|多项选择|选择|判断|填空|简答|问答|论述|计算|分析|阅读理解|完形填空|排序|连线|其它|其他)题|名词解释)\s*[】\]]/u, "");
}
function extractJudgementToken(element, text = "") {
  const values = [text];
  if (element) {
    const collect = (candidate) => values.push(
      candidate.getAttribute("aria-label") || "",
      candidate.getAttribute("data") || "",
      candidate.getAttribute("data-value") || "",
      candidate.getAttribute("value") || "",
      candidate.getAttribute("title") || "",
      candidate.textContent || ""
    );
    collect(element);
    if (typeof element.querySelectorAll === "function") {
      element.querySelectorAll("[aria-label],[data],[data-value],[value],[title]").forEach(collect);
    }
  }
  const normalize2 = (value) => value.trim().toLowerCase().replace(/^[a-z0-9]+[.．、:：\]\)]\s*/i, "").replace(/[\s.．、:：()[\]{}]/g, "");
  for (const value of values) {
    const normalized = normalize2(value);
    if (/^(?:正确|是|对|√|t|true|right)$/.test(normalized) || /^(?:正确|是|对)选择$/.test(normalized))
      return "对";
    if (/^(?:错误|否|错|×|x|f|false|wrong)$/.test(normalized) || /^(?:错误|否|错)选择$/.test(normalized))
      return "错";
  }
  return "";
}
const VIDEO_QUIZ_INPUTS = '.ans-videoquiz-opt input[type="radio"], .ans-videoquiz-opt input[type="checkbox"], input[name="ans-videoquiz-opt"][type="radio"], input[name="ans-videoquiz-opt"][type="checkbox"]';
const parseVideoQuiz = (root, inputs) => {
  const titles = root.querySelectorAll(".tkItem_title, .ans-videoquiz-title");
  if (titles.length !== 1 || !inputs.length || new Set(inputs.map((input) => `${input.type}:${input.name}`)).size !== 1)
    return null;
  const stem = stripQuestionTypeLabel(extractRawTextFromElement(titles[0]));
  const rows = inputs.map((input) => input.closest("label, .ans-videoquiz-opt") || input);
  const texts = rows.map((row, index) => {
    const raw = extractRawTextFromElement(row);
    const withoutLabel = stripOptionLabel(raw);
    return raw === withoutLabel ? raw.replace(new RegExp(`^\\s*${String.fromCharCode(65 + index)}\\s+(?=\\S)`), "") : withoutLabel;
  });
  if (!stem.trim() || texts.some((text) => !text.trim()))
    return null;
  const judgements = texts.map((text) => extractJudgementToken(null, text));
  const isJudgement = inputs[0].type === "radio" && texts.length === 2 && judgements.includes("对") && judgements.includes("错");
  const type = inputs[0].type === "checkbox" ? "1" : isJudgement ? "3" : "0";
  return {
    inputs,
    texts,
    judgements,
    question: {
      element: root,
      type,
      title: stem,
      options: Object.fromEntries(texts.map((text, index) => [text, rows[index]])),
      optionsText: texts,
      searchText: { stem, options: isJudgement ? judgements : texts },
      answer: [],
      answerStatus: "searching",
      workType: "video",
      refer: root.ownerDocument.URL
    }
  };
};
const normalize = (text, document2) => stripOptionLabel(extractRawTextFromHtml(text, document2)).replace(/<img\s+src="([^"]*)">/g, "$1").replace(/[\s\u00a0]+/g, "").toLowerCase();
const similarity = (left, right) => {
  if (!left || !right)
    return 0;
  if (left === right)
    return 100;
  const a = Array.from(left);
  const b = Array.from(right);
  const distances = Array.from({ length: a.length + 1 }, (_, i) => i);
  b.forEach((character, row) => {
    let diagonal = distances[0];
    distances[0] = row + 1;
    a.forEach((other, column) => {
      const above = distances[column + 1];
      distances[column + 1] = character === other ? diagonal : Math.min(diagonal, above, distances[column]) + 1;
      diagonal = above;
    });
  });
  return Math.round((1 - distances[a.length] / Math.max(a.length, b.length)) * 100);
};
const matchVideoQuizAnswers = (parsed, answers, threshold = 85) => {
  if (!answers.length || parsed.question.type !== "1" && answers.length !== 1)
    return null;
  const document2 = parsed.question.element.ownerDocument;
  const texts = parsed.texts.map((text) => normalize(text, document2));
  const minimum = Number.isFinite(threshold) ? Math.max(0, Math.min(100, threshold)) : 85;
  const selected = /* @__PURE__ */ new Set();
  for (const answer of answers) {
    if (!["string", "number", "boolean"].includes(typeof answer))
      return null;
    const raw = String(answer).trim();
    const normalized = normalize(raw, document2);
    if (!normalized)
      return null;
    let matches;
    if (parsed.question.type === "3") {
      const token = extractJudgementToken(null, raw);
      matches = token ? parsed.judgements.flatMap((value, index) => value === token ? [index] : []) : [];
    } else {
      matches = texts.flatMap((text, index) => text === normalized ? [index] : []);
    }
    const letter = raw.match(/^([A-Z])[.．、:：\]\)]?$/i);
    if (letter) {
      const index = letter[1].toUpperCase().charCodeAt(0) - 65;
      if (index < parsed.inputs.length)
        matches = [.../* @__PURE__ */ new Set([...matches, index])];
    }
    if (!matches.length && !letter && parsed.question.type !== "3") {
      const scores = texts.map((text) => similarity(text, normalized));
      const best = Math.max(...scores);
      if (best >= minimum && best > 0)
        matches = scores.flatMap((score, index) => score === best ? [index] : []);
    }
    if (matches.length !== 1)
      return null;
    selected.add(parsed.inputs[matches[0]]);
  }
  return selected.size ? selected : null;
};
const applyVideoQuizAnswers = (parsed, selected, isCurrent) => {
  if (parsed.inputs.some((input) => input.disabled && input.checked !== selected.has(input)))
    return false;
  for (const input of parsed.inputs) {
    if (!isCurrent() || !input.isConnected)
      return false;
    const wanted = selected.has(input);
    if (input.checked === wanted)
      continue;
    if (input.type === "checkbox" || wanted)
      input.click();
  }
  return isCurrent() && parsed.inputs.every((input) => input.checked === selected.has(input));
};
function* enumerateVideoQuizSelections(count, multiple, skip = []) {
  const skipped = skip.join(",");
  if (!multiple) {
    for (let index = 0; index < count; index++) {
      if (String(index) !== skipped)
        yield [index];
    }
    return;
  }
  const selected = Array(count).fill(false);
  while (true) {
    let index = 0;
    while (index < count && selected[index])
      selected[index++] = false;
    if (index === count)
      return;
    selected[index] = true;
    const selection = selected.flatMap((checked, position) => checked ? [position] : []);
    if (selection.join(",") !== skipped)
      yield selection;
  }
}

// ============================================================================
// 3. 视频弹题监听器 watchVideoQuiz (原脚本 346-619 行)
// ============================================================================
const VIDEO_QUIZ_SETTING = "视频弹题自动处理";
const OPTION_INPUTS = VIDEO_QUIZ_INPUTS;
const RETRY_DELAY_MS = 1e3;
const visible = (element) => {
  if (!element.isConnected || !element.getClientRects().length)
    return false;
  const view = element.ownerDocument.defaultView;
  for (let current = element; current; current = current.parentElement) {
    const style2 = view == null ? void 0 : view.getComputedStyle(current);
    if (current.hidden || current.getAttribute("aria-hidden") === "true" || (style2 == null ? void 0 : style2.display) === "none" || (style2 == null ? void 0 : style2.visibility) === "hidden" || (style2 == null ? void 0 : style2.visibility) === "collapse")
      return false;
  }
  return true;
};
const usable = (element) => !!element && visible(element) && !element.matches(':disabled, [disabled], [aria-disabled="true"], .disabled');
const findQuiz = (document2) => Array.from(document2.querySelectorAll(".ans-videoquiz")).find(visible);
const questionKey = (root) => JSON.stringify([
  root.getAttribute("data-question-id"),
  Array.from(root.querySelectorAll(".tkItem_title, .ans-videoquiz-title, .ans-videoquiz-opt")).map((element) => [
    element.textContent,
    Array.from(element.querySelectorAll("img")).map((image) => image.getAttribute("src"))
  ]),
  Array.from(root.querySelectorAll(OPTION_INPUTS)).map((input) => [input.name, input.type, input.value])
]);
const watchVideoQuiz = (options) => {
  const { document: document2, signal } = options;
  let state;
  let disposed = false;
  let timer2;
  let poll;
  let observer;
  const cancelPending = () => {
    if (timer2 !== void 0)
      clearTimeout(timer2);
    timer2 = void 0;
  };
  const cancelSearch = () => {
    var _a;
    const request = state == null ? void 0 : state.request;
    if (request && ((_a = state == null ? void 0 : state.question) == null ? void 0 : _a.answerStatus) === "searching" && !signal.aborted && options.isCurrent()) {
      state.question.answerStatus = "error";
      state.question.answer = ["题目已关闭或查询已取消"];
    }
    if (state)
      state.request = void 0;
    request == null ? void 0 : request.abort();
  };
  const dispose = () => {
    if (disposed)
      return;
    disposed = true;
    cancelPending();
    cancelSearch();
    if (poll !== void 0)
      clearInterval(poll);
    observer == null ? void 0 : observer.disconnect();
    document2.removeEventListener("click", trackManualClick, true);
    signal.removeEventListener("abort", dispose);
    state = void 0;
  };
  const current = () => !disposed && !signal.aborted && options.isCurrent();
  const hasActiveQuiz = () => current() && !!findQuiz(document2);
  const actionFor = (quiz) => {
    if (quiz.blocked || quiz.request)
      return;
    if (!quiz.continued && usable(quiz.root.querySelector("#videoquiz-continue")))
      return "continue";
    if (!quiz.continued && usable(quiz.root.querySelector("#videoquiz-submit"))) {
      if (quiz.submittedAt === null)
        return "submit";
      if (quiz.attempts && Array.from(quiz.root.querySelectorAll(OPTION_INPUTS)).some((input) => !input.disabled))
        return "retry";
    }
  };
  const scan = () => {
    if (!current())
      return dispose();
    const root = findQuiz(document2);
    if (!root) {
      const released = !!state;
      cancelSearch();
      state = void 0;
      cancelPending();
      if (released)
        options.onRelease();
      return;
    }
    const key = questionKey(root);
    if (!state || state.root !== root || state.key !== key) {
      cancelPending();
      cancelSearch();
      state = { root, key, submittedAt: null, continued: false, blocked: false, warned: false };
      options.log("检测到视频弹题，将使用已配置题库搜索答案。", "primary");
    }
    if (!options.isEnabled()) {
      cancelPending();
      if (state.request && state.question) {
        state.question.answerStatus = "error";
        state.question.answer = ["已关闭视频弹题自动处理"];
      }
      return cancelSearch();
    }
    const quiz = state;
    const action = actionFor(quiz);
    if (!action) {
      if (quiz.submittedAt !== null && Date.now() - quiz.submittedAt >= 15e3 && !quiz.warned) {
        quiz.warned = true;
        options.log("视频弹题仍未关闭，正在等待页面提供可用的提交或继续按钮。", "warning");
      }
      return cancelPending();
    }
    if (timer2 !== void 0)
      return;
    const delay = action === "retry" || quiz.submittedAt !== null ? RETRY_DELAY_MS : options.delayMs();
    timer2 = setTimeout(async () => {
      var _a, _b, _c, _d, _e;
      timer2 = void 0;
      if (!current())
        return dispose();
      if (!options.isEnabled() || state !== quiz || findQuiz(document2) !== root || questionKey(root) !== key || actionFor(quiz) !== action)
        return scan();
      let activeRequest;
      let awaitingAnswer = false;
      try {
        if (action === "submit" || action === "retry") {
          const inputs = Array.from(root.querySelectorAll(OPTION_INPUTS)).filter((input) => visible(input.closest(".ans-videoquiz-opt, label") || input));
          const editable = root.querySelectorAll('textarea, select, input[type="text"], input:not([type]), [contenteditable="true"]');
          const parsed = Array.from(editable).some(visible) ? null : parseVideoQuiz(root, inputs);
          if (!parsed || inputs.every((input) => input.disabled)) {
            quiz.blocked = true;
            options.log("视频弹题题干或选项无法识别，请手动作答后继续播放。", "warning");
            return;
          }
          const stillActive = () => current() && options.isEnabled() && state === quiz && !quiz.blocked && findQuiz(document2) === root && questionKey(root) === key;
          let selected;
          let answers;
          if (action === "submit") {
            const request = new AbortController();
            activeRequest = request;
            quiz.request = request;
            const stillCurrent = () => stillActive() && quiz.request === request && !request.signal.aborted && quiz.submittedAt === null;
            const question = quiz.question = ((_a = options.publishQuestion) == null ? void 0 : _a.call(options, parsed.question)) ?? parsed.question;
            options.log("正在搜索视频弹题答案…", "primary");
            awaitingAnswer = true;
            const response = await options.search(question, { signal: request.signal, isCurrent: stillCurrent });
            awaitingAnswer = false;
            if (!stillCurrent())
              return scan();
            const values = getAnswerValues(response, question);
            const matched = (values == null ? void 0 : values.length) ? matchVideoQuizAnswers(parsed, values, (_b = options.similarityThreshold) == null ? void 0 : _b.call(options)) : null;
            quiz.request = void 0;
            if (!matched) {
              quiz.blocked = true;
              question.answerStatus = "error";
              question.answer = [(values == null ? void 0 : values.length) ? "题库答案无法完整且唯一地匹配视频选项，请手动作答" : ((_c = response.error) == null ? void 0 : _c.message) || (((_d = response.meta) == null ? void 0 : _d.billing_result) === "exhausted" ? "题库额度已耗尽，请检查密钥和余额" : "题库未返回可用答案，请手动作答")];
              options.log(`视频弹题搜题未完成，<a class="log-action-link" href="#" data-log-action="show-answer-tab">点击查看原因</a>`, "warning");
              return;
            }
            selected = matched;
            answers = values;
            quiz.attempts = enumerateVideoQuizSelections(
              inputs.length,
              parsed.question.type === "1",
              inputs.flatMap((input, index) => selected.has(input) ? [index] : [])
            );
          } else {
            let next = quiz.attempts.next();
            if (next.done) {
              quiz.attempts = enumerateVideoQuizSelections(inputs.length, parsed.question.type === "1");
              next = quiz.attempts.next();
            }
            if (next.done)
              return;
            selected = new Set(next.value.map((index) => inputs[index]));
            answers = next.value.map((index) => parsed.texts[index]);
            if (!quiz.enumerating) {
              quiz.enumerating = true;
              options.log("视频弹题提交后仍可作答，开始枚举选项，每次间隔 1 秒。", "warning");
            }
          }
          quiz.applying = true;
          const applied = applyVideoQuizAnswers(parsed, selected, stillActive);
          quiz.applying = false;
          if (!stillActive())
            return scan();
          if (!applied) {
            quiz.blocked = true;
            quiz.question.answerStatus = "error";
            quiz.question.answer = ["页面选项无法完整选择，请手动作答"];
            options.log("视频弹题选项未完整填写，已停止自动提交。", "warning");
            return;
          }
          quiz.question.answer = answers;
          quiz.question.answerStatus = "success";
          const submit = root.querySelector("#videoquiz-submit");
          if (!current() || !options.isEnabled() || findQuiz(document2) !== root || questionKey(root) !== key || !usable(submit)) {
            quiz.blocked = true;
            options.log("已填写视频弹题答案，但提交按钮不可用，请手动确认。", "warning");
            return scan();
          }
          quiz.submittedAt = Date.now();
          quiz.applying = true;
          submit.click();
          quiz.applying = false;
          if (action === "submit")
            options.log("已按题库答案提交视频弹题，等待页面反馈。", "primary");
        } else {
          quiz.continued = true;
          quiz.applying = true;
          (_e = root.querySelector("#videoquiz-continue")) == null ? void 0 : _e.click();
          quiz.applying = false;
        }
      } catch {
        if (!current() || state !== quiz || !options.isEnabled() || findQuiz(document2) !== root || questionKey(root) !== key || awaitingAnswer && quiz.request !== activeRequest)
          return scan();
        quiz.request = void 0;
        quiz.applying = false;
        quiz.blocked = true;
        if (quiz.question) {
          quiz.question.answerStatus = "error";
          quiz.question.answer = ["视频弹题搜题或填写失败，请手动处理"];
        }
        options.log("视频弹题自动处理失败，请在播放器内手动完成。", "danger");
      }
      scan();
    }, Number.isFinite(delay) ? Math.max(1e3, delay) : 3e3);
  };
  const trackManualClick = (event) => {
    var _a, _b;
    if (!current() || !state || state.applying)
      return;
    const element = event.target;
    if (((_a = element == null ? void 0 : element.closest) == null ? void 0 : _a.call(element, '.ans-videoquiz-opt, input[name="ans-videoquiz-opt"]')) && state.root.contains(element)) {
      if (state.question) {
        state.question.answerStatus = "error";
        state.question.answer = ["已切换为手动作答"];
      }
      state.blocked = true;
      state.attempts = void 0;
      cancelSearch();
      cancelPending();
    }
    const button = (_b = element == null ? void 0 : element.closest) == null ? void 0 : _b.call(element, "#videoquiz-submit, #videoquiz-continue");
    if (!button || !state.root.contains(button))
      return;
    if (button.id === "videoquiz-submit")
      state.submittedAt = Date.now();
    else
      state.continued = true;
    if ((state.request || state.attempts) && state.question) {
      state.question.answerStatus = "error";
      state.question.answer = ["已切换为手动作答"];
    }
    state.attempts = void 0;
    state.blocked = false;
    cancelSearch();
    cancelPending();
  };
  if (current()) {
    observer = new MutationObserver(scan);
    observer.observe(document2.documentElement, {
      childList: true,
      subtree: true,
      characterData: true,
      attributes: true,
      attributeFilter: ["class", "style", "hidden", "disabled", "aria-hidden", "aria-disabled"]
    });
    poll = setInterval(scan, 500);
    document2.addEventListener("click", trackManualClick, true);
    signal.addEventListener("abort", dispose, { once: true });
    scan();
  }
  return { hasActiveQuiz, dispose };
};

// ============================================================================
// 4. 题目查询请求 getAnswer (原脚本 926-928, 942-1035 行)
// ============================================================================
const sleep = (second) => {
  return new Promise((resolve) => setTimeout(resolve, second * 1e3));
};
const withScriptInfoParams = (url2) => {
  const scriptInfo = getScriptInfo();
  const requestUrl = new URL(url2);
  requestUrl.searchParams.set("s", scriptInfo.author || "OnlineCourseHelper");
  requestUrl.searchParams.set("v", scriptInfo.version);
  return requestUrl.toString();
};
const getAnswerFromTiku = async (question, context = {}) => {
  var _a, _b, _c;
  const isCurrent = () => {
    var _a2, _b2;
    return !((_a2 = context.signal) == null ? void 0 : _a2.aborted) && (((_b2 = context.isCurrent) == null ? void 0 : _b2.call(context)) ?? true);
  };
  if (!isCurrent())
    return apiError("请求已取消");
  const configStore = useConfigStore();
  const queryApi = configStore.queryApis[0];
  const consumerToken = ((_a = queryApi == null ? void 0 : queryApi.token) == null ? void 0 : _a.trim()) || "";
  const apiBaseUrl = (queryApi == null ? void 0 : queryApi.url) || OPEN_API_BASE_URL;
  let url2;
  try {
    const baseUrl = new URL(apiBaseUrl);
    if (baseUrl.protocol !== "https:")
      return apiError("开放 API 地址必须使用 HTTPS");
    url2 = withScriptInfoParams(new URL(EXACT_SEARCH_PATH, baseUrl).toString());
  } catch {
    return apiError("开放 API 地址不正确，请检查配置");
  }
  const headers = {
    "Content-Type": "application/json"
  };
  if (consumerToken)
    headers["X-Consumer-Token"] = consumerToken;
  const data = JSON.stringify({
    "stem": ((_b = question.searchText) == null ? void 0 : _b.stem) ?? question.title,
    "options": ((_c = question.searchText) == null ? void 0 : _c.options) ?? question.optionsText,
    "type": question.type
  });
  if (!context.skipDelay)
    await sleep(configStore.otherParams.params[0].value);
  if (!isCurrent())
    return apiError("请求已取消");
  return new Promise((resolve) => {
    var _a2, _b2;
    let settled = false;
    let request;
    const finish = (result) => {
      var _a3;
      if (settled)
        return;
      settled = true;
      (_a3 = context.signal) == null ? void 0 : _a3.removeEventListener("abort", abort);
      resolve(result);
    };
    const abort = () => {
      finish(apiError("请求已取消"));
      request == null ? void 0 : request.abort();
    };
    (_a2 = context.signal) == null ? void 0 : _a2.addEventListener("abort", abort, { once: true });
    if (!isCurrent())
      return abort();
    try {
      request = _GM_xmlhttpRequest({
        url: url2,
        method: "POST",
        headers,
        data,
        timeout: 15e3,
        onload: (response) => {
          var _a3;
          if (!isCurrent())
            return finish(apiError("请求已取消"));
          let result;
          try {
            result = parseExactResponse(JSON.parse(response.responseText), response.status);
          } catch (e) {
            result = apiError("接口响应解析出错");
          }
          if (response.status === 401 && ((_a3 = result.error) == null ? void 0 : _a3.code) === "CLIENT_ERROR") {
            result = apiError("题库鉴权失败，请填写或检查卡密后刷新重试", response.status);
          }
          finish(result);
        },
        onerror: () => finish(apiError("请求出错")),
        ontimeout: () => finish(apiError("请求超时")),
        onabort: () => finish(apiError("请求已取消"))
      });
      if ((_b2 = context.signal) == null ? void 0 : _b2.aborted)
        request == null ? void 0 : request.abort();
    } catch {
      finish(apiError("请求出错"));
    }
  });
};

// ============================================================================
// 4.5 AI 答题: 通过本地 opencode 桥接服务获取答案 (替换原题库请求)
//     桥接服务见同目录 opencode_ai_bridge.py, 默认 http://127.0.0.1:8765/answer
//     请求体: { stem, options, type }; 返回体与原题库接口格式一致, 可直接复用 getAnswerValues
// ============================================================================
const AI_BRIDGE_URL = "http://127.0.0.1:8765/answer";
const AI_BRIDGE_TIMEOUT_MS = 180000;
const getAnswerFromAI = async (question, context = {}) => {
  var _a, _b;
  const isCurrent = () => {
    var _a2, _b2;
    return !((_a2 = context.signal) == null ? void 0 : _a2.aborted) && (((_b2 = context.isCurrent) == null ? void 0 : _b2.call(context)) ?? true);
  };
  if (!isCurrent())
    return apiError("请求已取消");
  const data = JSON.stringify({
    "stem": ((_a = question.searchText) == null ? void 0 : _a.stem) ?? question.title,
    "options": ((_b = question.searchText) == null ? void 0 : _b.options) ?? question.optionsText,
    "type": question.type
  });
  return new Promise((resolve) => {
    var _a2;
    let settled = false;
    let request;
    const finish = (result) => {
      var _a3;
      if (settled)
        return;
      settled = true;
      (_a3 = context.signal) == null ? void 0 : _a3.removeEventListener("abort", abort);
      resolve(result);
    };
    const abort = () => {
      finish(apiError("请求已取消"));
      request == null ? void 0 : request.abort();
    };
    (_a2 = context.signal) == null ? void 0 : _a2.addEventListener("abort", abort, { once: true });
    if (!isCurrent())
      return abort();
    try {
      request = _GM_xmlhttpRequest({
        url: AI_BRIDGE_URL,
        method: "POST",
        headers: {
          "Content-Type": "application/json"
        },
        data,
        timeout: AI_BRIDGE_TIMEOUT_MS,
        onload: (response) => {
          if (!isCurrent())
            return finish(apiError("请求已取消"));
          let result;
          try {
            result = parseExactResponse(JSON.parse(response.responseText), response.status, question);
          } catch (e) {
            result = apiError("AI 桥接服务响应解析出错");
          }
          if (!result.success && response.status && response.status >= 400) {
            const msg = result.error && result.error.message ? result.error.message : "AI 桥接服务 HTTP " + response.status;
            result = apiError(msg, response.status);
          }
          finish(result);
        },
        onerror: () => finish(apiError("无法连接本地 AI 桥接服务, 请先运行 opencode_ai_bridge.py")),
        ontimeout: () => finish(apiError("AI 答题请求超时")),
        onabort: () => finish(apiError("请求已取消"))
      });
      if (context.signal == null ? void 0 : context.signal.aborted)
        request == null ? void 0 : request.abort();
    } catch {
      finish(apiError("请求出错"));
    }
  });
};
// 默认走 AI 答题; 想切回题库可把下面改成 getAnswerFromTiku
const getAnswer = (question, context = {}) => getAnswerFromAI(question, context);

// ============================================================================
// 5. 题目处理器基类 BaseQuestionHandler (原脚本 5658-5853 行)
// ============================================================================
class BaseQuestionHandler {
  constructor() {
    __publicField(this, "_document", document);
    __publicField(this, "_window", _unsafeWindow);
    __publicField(this, "addLog");
    __publicField(this, "addQuestion");
    __publicField(this, "questions", []);
    __publicField(this, "correctNum", 0);
    __publicField(this, "parseHtml", () => {
      throw new Error("请使用继承类的重写方法");
    });
    __publicField(this, "fillQuestion", (question) => {
      throw new Error("请使用继承类的重写方法");
    });
    __publicField(this, "removeHtml", (html) => {
      if (html == null) {
        return "";
      }
      return html.replace(/<((?!img|sub|sup|br)[^>]+)>/g, "").replace(/&nbsp;/g, " ").replace(/\s+/g, " ").replace(/<br\s*\/?>/g, "\n").replace(/<img.*?src="(.*?)".*?>/g, '<img src="$1"/>').trim();
    });
    __publicField(this, "clean", (str) => {
      return str.replace(/^【*?】\s*/, "").replace(/\s*（\d+\.\d+分）$/, "");
    });
    __publicField(this, "findMatchedOption", (options, answer) => {
      const normalizedAnswer = this.normalizeOptionMatchText(String(answer));
      if (!normalizedAnswer)
        return null;
      let bestElement = null;
      let bestScore = -1;
      for (const [optionText, optionElement] of Object.entries(options)) {
        const score = this.calculateTextSimilarity(
          this.normalizeOptionMatchText(optionText),
          normalizedAnswer
        );
        if (score > bestScore) {
          bestElement = optionElement;
          bestScore = score;
        }
      }
      if (!bestElement)
        return null;
      return bestScore >= this.getAnswerSimilarityThreshold() ? bestElement : null;
    });
    __publicField(this, "inferQuestionTypeByStructure", (questionElement, optionElements, optionTexts) => {
      if (this.hasCheckboxControl(questionElement, optionElements))
        return "1";
      if (this.isJudgementQuestion(questionElement, optionElements, optionTexts))
        return "3";
      if (this.hasRadioControl(questionElement, optionElements))
        return "0";
      if (optionElements.length > 0)
        return "0";
      if (this.hasFillBlankControl(questionElement))
        return "2";
      if (this.hasLongTextControl(questionElement))
        return "4";
      return "8";
    });
    __publicField(this, "hasFillBlankControl", (questionElement) => {
      const textInputs = Array.from(questionElement.querySelectorAll("input")).filter((input) => {
        const type = (input.getAttribute("type") || "text").toLowerCase();
        return ["", "text", "search", "number", "tel", "url", "email"].includes(type) && !input.disabled && !input.hidden;
      });
      const textareas = questionElement.querySelectorAll("textarea");
      const editableElements = questionElement.querySelectorAll('[contenteditable="true"]');
      const inputLikeElements = questionElement.querySelectorAll('input, textarea, [contenteditable="true"]');
      const hasBlankCue = Array.from(inputLikeElements).some((element) => {
        const attrs = [
          element.getAttribute("class") || "",
          element.getAttribute("name") || "",
          element.getAttribute("placeholder") || ""
        ].join(" ").toLowerCase();
        return attrs.includes("blank") || attrs.includes("填空");
      });
      const hasTextCue = /(?:___+|[{（\\[][^）}\\]]*[）}\\]])/.test(questionElement.textContent || "") && /填|空|blank/i.test(questionElement.textContent || "");
      return textInputs.length > 0 || editableElements.length > 0 || textareas.length > 1 || hasBlankCue || textareas.length === 1 && hasTextCue;
    });
    __publicField(this, "hasLongTextControl", (questionElement) => {
      return questionElement.querySelectorAll("textarea").length > 0;
    });
    __publicField(this, "hasCheckboxControl", (questionElement, optionElements) => {
      if (questionElement.querySelector('input[type="checkbox"]'))
        return true;
      return optionElements.some((optionElement) => this.hasControlCue(optionElement, ["checkbox", "multi", "multiple"]));
    });
    __publicField(this, "isJudgementQuestion", (questionElement, optionElements, optionTexts) => {
      if (optionTexts.length !== 2)
        return false;
      const judgementValues = optionTexts.map((optionText) => this.normalizeJudgementText(optionText));
      return judgementValues.includes("true") && judgementValues.includes("false") && this.hasJudgementStructureCue(questionElement, optionElements);
    });
    __publicField(this, "hasJudgementStructureCue", (questionElement, optionElements) => {
      const cueText = [
        this.collectElementCueText(questionElement),
        ...optionElements.map((optionElement) => this.collectElementCueText(optionElement))
      ].join(" ").toLowerCase();
      const judgementCues = [
        "judge",
        "judgement",
        "judgment",
        "truefalse",
        "true-false",
        "true_false",
        "判断",
        "对错"
      ];
      if (judgementCues.some((cue) => cueText.includes(cue)))
        return true;
      const optionAriaLabels = optionElements.map((optionElement) => {
        var _a;
        return [
          optionElement.getAttribute("aria-label"),
          (_a = optionElement.querySelector("[aria-label]")) == null ? void 0 : _a.getAttribute("aria-label")
        ].filter(Boolean).join(" ");
      }).join(" ");
      return optionAriaLabels.includes("对选择") && optionAriaLabels.includes("错选择");
    });
    __publicField(this, "hasRadioControl", (questionElement, optionElements) => {
      if (questionElement.querySelector('input[type="radio"]'))
        return true;
      return optionElements.some((optionElement) => this.hasControlCue(optionElement, ["radio"]));
    });
    __publicField(this, "hasControlCue", (optionElement, cues) => {
      const cueText = this.collectElementCueText(optionElement).toLowerCase();
      return cues.some((cue) => cueText.includes(cue));
    });
    __publicField(this, "collectElementCueText", (element) => {
      const cueAttributes = [
        "aria-label",
        "class",
        "data",
        "data-qtype",
        "data-question-type",
        "data-type",
        "name",
        "role",
        "type",
        "value"
      ];
      const cueElements = [
        element,
        ...Array.from(element.querySelectorAll(
          cueAttributes.map((attribute) => `[${attribute}]`).join(",")
        ))
      ];
      return cueElements.flatMap((cueElement) => cueAttributes.map((attribute) => cueElement.getAttribute(attribute) || "")).filter(Boolean).join(" ");
    });
    __publicField(this, "getAnswerSimilarityThreshold", () => {
      const configStore = useConfigStore();
      const thresholdParam = configStore.otherParams.params.find((param) => param.name.includes("相似"));
      const threshold = Number((thresholdParam == null ? void 0 : thresholdParam.value) ?? 85);
      if (!Number.isFinite(threshold))
        return 85;
      return Math.min(100, Math.max(0, threshold));
    });
    __publicField(this, "normalizeOptionMatchText", (text) => {
      return this.clean(this.removeHtml(text)).replace(/<img\s+src=["']?([^"'>\s]+).*?>/gi, "$1").replace(/&[a-z]+;/gi, "").replace(/^[a-z]\s*[.．、：\]]\s*/i, "").replace(/[\s\u00a0]+/g, "").replace(/[,.，。、：；？！'""''「」【】《》（）()\[\]{}【】<>]/g, "").toLowerCase();
    });
    __publicField(this, "calculateTextSimilarity", (left, right) => {
      if (!left || !right)
        return 0;
      if (left === right)
        return 100;
      const leftChars = Array.from(left);
      const rightChars = Array.from(right);
      const distance = this.getLevenshteinDistance(leftChars, rightChars);
      const maxLength = Math.max(leftChars.length, rightChars.length);
      return Math.round((1 - distance / maxLength) * 100);
    });
    __publicField(this, "getLevenshteinDistance", (left, right) => {
      const distances = Array.from({ length: left.length + 1 }, (_, index) => index);
      right.forEach((rightChar, rightIndex) => {
        let previous = distances[0];
        distances[0] = rightIndex + 1;
        left.forEach((leftChar, leftIndex) => {
          const current = distances[leftIndex + 1];
          distances[leftIndex + 1] = leftChar === rightChar ? previous : Math.min(previous, distances[leftIndex], current) + 1;
          previous = current;
        });
      });
      return distances[left.length];
    });
    __publicField(this, "normalizeJudgementText", (optionText) => {
      const text = this.clean(optionText).replace(/[.．、：\s]/g, "").toLowerCase();
      if (/^(a)?(正确|是|对|√|t|true|right)$/.test(text))
        return "true";
      if (/^(b)?(错误|否|错|×|x|f|false|wrong)$/.test(text))
        return "false";
      return "";
    });
    const logStore = useLogStore();
    const questionStore = useQuestionStore();
    this.addLog = logStore.addLog;
    this.addQuestion = questionStore.addQuestion;
  }
}

// ============================================================================
// 6. 超星题目处理器 CxQuestionHandler (原脚本 5854-6039 行)
//    type 说明: zj = 章节作业 / 视频弹题所在作业, zy = 新版作业, ks = 考试
// ============================================================================
class CxQuestionHandler extends BaseQuestionHandler {
  constructor(type, iframe) {
    super();
    __publicField(this, "type");
    __publicField(this, "init", async (isCurrent = () => true) => {
      var _a, _b;
      if (!isCurrent())
        return 0;
      this.questions = [];
      this.correctNum = 0;
      this.parseHtml();
      if (this.questions.length) {
        this.addLog(`成功解析到${this.questions.length}个题目`, "primary");
        for (const [index, parsedQuestion] of this.questions.entries()) {
          if (!isCurrent())
            return 0;
          const question = vue.reactive({ ...parsedQuestion, answerStatus: "searching" });
          this.addQuestion(question);
          const answerData = await getAnswer(question);
          if (!isCurrent())
            return 0;
          const values = getAnswerValues(answerData, question);
          if (values == null ? void 0 : values.length) {
            question.answer = values;
            question.answerStatus = "success";
            this.fillQuestion(question);
            this.addLog(`第${index + 1}道题搜索成功`, "success");
            this.addLog(`剩余次数:${String(((_a = answerData.meta) == null ? void 0 : _a.credit_remaining) ?? "未知")}`, "primary");
            this.correctNum += 1;
          } else {
            this.addLog(`第${index + 1}道题搜索失败，<a class="log-action-link" href="#" data-log-action="show-answer-tab">点击查看原因</a>`, "danger");
            question.answerStatus = "error";
            question.answer = [((_b = answerData.error) == null ? void 0 : _b.message) || "未查询到答案"];
          }
        }
      } else
        this.addLog("未解析到题目，请进入正确页面", "danger");
      return this.questions.length ? this.correctNum / this.questions.length * 100 : 0;
    });
    __publicField(this, "parseHtml", () => {
      if (!this._document)
        return [];
      if (["zj"].includes(this.type)) {
        const questionElements = this._document.querySelectorAll(".TiMu");
        this.addQuestions(questionElements);
      } else if (["zy", "ks"].includes(this.type)) {
        const questionElements = this._document.querySelectorAll(".questionLi");
        this.addQuestions(questionElements);
      }
    });
    __publicField(this, "fillQuestion", (question) => {
      var _a, _b;
      if (!this._window)
        return;
      if (question.type === "0" || question.type === "1") {
        question.answer.forEach((answer) => {
          const optionElement = this.findMatchedOption(question.options, String(answer));
          if (!optionElement)
            return;
          if (["zj", "zy"].includes(this.type)) {
            if (optionElement.getAttribute("aria-checked") === "true")
              return;
            optionElement == null ? void 0 : optionElement.click();
          } else if (["ks"].includes(this.type)) {
            if (optionElement.querySelector(".check_answer"))
              return;
            if (optionElement.querySelector(".check_answer_dx"))
              return;
            optionElement == null ? void 0 : optionElement.click();
          }
        });
      } else if (question.type === "2") {
        const textareaElements = question.element.querySelectorAll("textarea");
        if (textareaElements.length === 0)
          return;
        textareaElements.forEach((textareaElement, index) => {
          try {
            const ueditor = this._window.UE.getEditor(textareaElement.name);
            ueditor.setContent(String(question.answer[index] ?? ""));
          } catch (e) {
            textareaElement.value = String(question.answer[index] ?? "");
          }
        });
      } else if (question.type === "3") {
        let answer = "true";
        if (String(question.answer[0]).match(/(^|,)(正确|是|对|√|T|ri|right|true)(,|$)/)) {
          answer = "true";
        } else if (String(question.answer[0]).match(/(^|,)(错误|否|错|×|F|wr|wrong|false)(,|$)/)) {
          answer = "false";
        }
        const trueOrFalse = {
          "true": "对",
          "false": "错"
        };
        for (const key in question.options) {
          if (["zj", "zy"].includes(this.type)) {
            if ((_a = question.options[key].getAttribute("aria-label")) == null ? void 0 : _a.includes(`${trueOrFalse[answer]}选择`)) {
              if (question.options[key].getAttribute("aria-checked") === "true")
                return;
              (_b = question.options[key]) == null ? void 0 : _b.click();
            }
          } else if (["ks"].includes(this.type)) {
            const optionElement = question.options[key].querySelector(`span[data='${answer}']`);
            if (optionElement == null ? void 0 : optionElement.querySelector(".check_answer"))
              return;
            optionElement == null ? void 0 : optionElement.click();
          }
        }
      } else if (question.type === "4" || question.type === "6") {
        const textareaElement = question.element.querySelector("textarea");
        if (!textareaElement)
          return;
        const ueditor = this._window.UE.getEditor(textareaElement.name);
        ueditor.setContent(String(question.answer[0] ?? ""));
      } else
        ;
    });
    this.type = type;
    if (iframe) {
      this._document = iframe.contentDocument;
      this._window = iframe.contentWindow;
    }
  }
  extractOptions(optionElements, optionSelector) {
    const optionsObject = {};
    const optionTexts = [];
    optionElements.forEach((optionElement) => {
      var _a;
      const optionTextContent = this.removeHtml(((_a = optionElement.querySelector(optionSelector)) == null ? void 0 : _a.innerHTML) || "");
      optionsObject[optionTextContent] = optionElement;
      optionTexts.push(optionTextContent);
    });
    return [optionsObject, optionTexts];
  }
  addQuestions(questionElements) {
    questionElements.forEach((questionElement) => {
      var _a, _b, _c;
      let questionTitle = "";
      let optionElements = [];
      let optionsObject = {};
      let optionTexts = [];
      let searchStem = "";
      let searchOptions = [];
      let questionKind;
      if (["zy", "ks"].includes(this.type)) {
        const titleElement = ((_a = questionElement == null ? void 0 : questionElement.querySelector("h3")) == null ? void 0 : _a.innerHTML) || "";
        const colorShallowElement = ((_b = questionElement.querySelector(".colorShallow")) == null ? void 0 : _b.outerHTML) || "";
        const titleSource = titleElement.split(colorShallowElement || "")[1] || "";
        questionTitle = this.removeHtml(titleSource);
        const searchTitleSource = colorShallowElement ? titleSource : titleElement;
        searchStem = stripQuestionTypeLabel(
          extractRawTextFromHtml(searchTitleSource, this._document)
        );
        const matchedOptionElements = questionElement.querySelectorAll(".answerBg");
        optionElements = Array.from(matchedOptionElements);
        [optionsObject, optionTexts] = this.extractOptions(matchedOptionElements, ".answer_p");
        searchOptions = Array.from(matchedOptionElements).map((optionElement) => stripOptionLabel(extractRawTextFromElement(optionElement.querySelector(".answer_p"))));
      } else if (["zj"].includes(this.type)) {
        const titleSource = ((_c = questionElement.querySelector(".fontLabel")) == null ? void 0 : _c.innerHTML) || "";
        questionTitle = this.removeHtml(titleSource);
        searchStem = stripQuestionTypeLabel(
          extractRawTextFromHtml(titleSource, this._document)
        );
        const matchedOptionElements = questionElement.querySelectorAll('[class*="before-after"]');
        optionElements = Array.from(matchedOptionElements);
        [optionsObject, optionTexts] = this.extractOptions(matchedOptionElements, ".fl.after");
        searchOptions = Array.from(matchedOptionElements).map((optionElement) => stripOptionLabel(extractRawTextFromElement(optionElement.querySelector(".fl.after"))));
      }
      questionKind = this.inferQuestionTypeByStructure(questionElement, optionElements, optionTexts);
      if (questionKind === "3") {
        searchOptions = optionElements.map((optionElement, index) => extractJudgementToken(optionElement, searchOptions[index] || optionTexts[index]) || searchOptions[index]);
      }
      this.questions.push({
        element: questionElement,
        type: questionKind,
        title: this.clean(questionTitle),
        optionsText: optionTexts,
        options: optionsObject,
        searchText: { stem: searchStem, options: searchOptions },
        answer: [],
        workType: this.type,
        refer: this._window.location.href
      });
    });
  }
}


// ============================================================================
// 7. 外部依赖占位: 超星作业字体解密 decrypt (原脚本 5609-5657 行)
//    原实现依赖内置字体解析库 (Font_1), md5 和 @resource ttf 字体表.
//    答题逻辑本身不修改它; 搬运回原脚本时保留原实现即可, 这里仅作占位保证语法完整.
// ============================================================================
const decrypt = (iframeDocument) => {
  void iframeDocument;
};



// ============================================================================
// 8. 超星章节作业入口 processWork (原脚本 6328-6368 行)
//    原脚本中位于 useCxChapterLogic 内部; 章节作业 iframe 的 src 包含 "api/work" 时调用.
// ============================================================================
  const processWork = async (iframe, iframeDocument, iframeWindow, context) => {
    if (!context.isCurrent())
      return;
    configStore.menuIndex = ANSWER_TAB_NAME2;
    logStore.addLog("发现一个作业，正在解析", "warning");
    if (iframeDocument.documentElement.innerText.includes("已完成") || iframeDocument.documentElement.innerText.includes("待批阅")) {
      logStore.addLog("作业已经完成，跳过", "success");
      return;
    }
    decrypt(iframeDocument);
    logStore.addLog(`题目列表获取成功`, "primary");
    const correctRate = await new CxQuestionHandler("zj", iframe).init(context.isCurrent);
    if (!context.isCurrent())
      return;
    iframeWindow.alert = () => {
    };
    if (configStore.platformParams.cx.parts[0].params[0].value) {
      logStore.addLog("自动提交已开启，尝试提交", "primary");
      if (correctRate < Number(configStore.otherParams.params[1].value)) {
        logStore.addLog(`正确率小于${configStore.otherParams.params[1].value}%，暂存`, "danger");
        await iframeWindow.noSubmit();
      } else {
        logStore.addLog(`正确率大于${configStore.otherParams.params[1].value}%，提交`, "success");
        await iframeWindow.btnBlueSubmit();
        if (!context.isCurrent())
          return;
        await sleep(configStore.otherParams.params[0].value / 2);
        if (!context.isCurrent())
          return;
        await iframeWindow.submitCheckTimes();
        if (!context.isCurrent())
          return;
        logStore.addLog("提交成功", "success");
      }
    } else {
      logStore.addLog("未开启自动提交，暂存", "primary");
      await iframeWindow.noSubmit();
    }
    if (context.isCurrent())
      logStore.addLog("作业已完成", "success");
  };


// ============================================================================
// 9. 超星视频弹题挂载 (对应原脚本 processMedia 内 6287-6315 行的 watchVideoQuiz 调用)
//    原脚本中位于 useCxChapterLogic -> processMedia 内部, 这里参数化后单独提取.
// ============================================================================
const createChapterVideoQuizWatcher = ({
  iframeDocument,
  iframe,
  context,
  mediaElement,
  isFinishedTask,
  onEnded,
  onResume
}) => {
  const configStore = useConfigStore();
  const logStore = useLogStore();
  const questionStore = useQuestionStore();
  const ANSWER_TAB_NAME2 = "1";
  return watchVideoQuiz({
    document: iframeDocument,
    signal: context.signal,
    isCurrent: () => context.isCurrent() && !isFinishedTask(iframe),
    isEnabled: () => {
      var _a;
      return ((_a = configStore.platformParams.cx.parts[0].params.find((param) => param.name === VIDEO_QUIZ_SETTING)) == null ? void 0 : _a.value) !== false;
    },
    delayMs: () => Number(configStore.otherParams.params[0].value) * 1e3,
    search: (question, searchContext) => getAnswer(question, { ...searchContext, skipDelay: true }),
    similarityThreshold: () => {
      var _a;
      return Number(((_a = configStore.otherParams.params.find((param) => param.name.includes("相似"))) == null ? void 0 : _a.value) ?? 85);
    },
    publishQuestion: (question) => {
      configStore.menuIndex = ANSWER_TAB_NAME2;
      const row = vue.reactive(question);
      questionStore.addQuestion(row);
      return row;
    },
    onRelease: () => {
      if (mediaElement == null ? void 0 : mediaElement.ended)
        onEnded();
      else
        onResume();
    },
    log: (message, type) => logStore.addLog(message, type)
  });
};


// ============================================================================
// 10. 超星新版作业入口 useCxWorkLogic 与考试入口 useCxExamLogic (原脚本 6509-6553 行)
// ============================================================================
const useCxWorkLogic = async () => {
  const logStore = useLogStore();
  const questionStore = useQuestionStore();
  questionStore.clearQuestion();
  logStore.addLog(`进入新版作业页面，开始准备答题`, "primary");
  logStore.addLog(`正在解析题目, 请等待5s`, "warning");
  await new CxQuestionHandler("zy").init();
};
const NEXT_STEP_TEXT = "下一步";
const isVisibleElement = (element) => {
  const style2 = window.getComputedStyle(element);
  return style2.display !== "none" && style2.visibility !== "hidden" && style2.opacity !== "0" && element.getClientRects().length > 0;
};
const clickNextStepButton = () => {
  const examDocument = _unsafeWindow.document || document;
  const buttons = Array.from(examDocument.querySelectorAll(".nextDiv a"));
  const nextStepButton = buttons.find((button) => {
    var _a, _b;
    return isVisibleElement(button) && (((_a = button.getAttribute("onclick")) == null ? void 0 : _a.includes("topreview")) || ((_b = button.textContent) == null ? void 0 : _b.trim()) === NEXT_STEP_TEXT);
  });
  if (!nextStepButton)
    return false;
  nextStepButton.click();
  return true;
};
const useCxExamLogic = async () => {
  const logStore = useLogStore();
  const configStore = useConfigStore();
  const questionStore = useQuestionStore();
  questionStore.clearQuestion();
  logStore.addLog("进入新版考试页面，开始准备答题", "primary");
  logStore.addLog("正在解析题目，请稍等", "warning");
  await new CxQuestionHandler("ks").init();
  if (configStore.platformParams.cx.parts[1].params[0].value) {
    logStore.addLog("自动切换已开启，正在前往下一题", "success");
    await sleep(configStore.otherParams.params[0].value);
    if (clickNextStepButton()) {
      logStore.addLog("已经到最后一题，正在点击下一步", "success");
      return;
    }
    _unsafeWindow.getTheNextQuestion(1);
  } else {
    logStore.addLog("已经关闭自动切换，在设置里可更改", "danger");
  }
};

// ============================================================================
// 11. 智慧树题目处理器 ZhsQuestionHandler (原脚本 6554-6711 行)
// ============================================================================
class ZhsQuestionHandler extends BaseQuestionHandler {
  constructor() {
    super();
    __publicField(this, "init", async () => {
      var _a, _b, _c, _d;
      this.questions = [];
      this.parseHtml();
      if (this.questions.length) {
        this.addLog(`成功解析到${this.questions.length}个题目`, "primary");
        for (const [index, parsedQuestion] of this.questions.entries()) {
          const question = vue.reactive({ ...parsedQuestion, answerStatus: "searching" });
          this.addQuestion(question);
          const answerData = await getAnswer(question);
          const values = getAnswerValues(answerData, question);
          if (values == null ? void 0 : values.length) {
            question.answer = values;
            question.answerStatus = "success";
            this.fillQuestion(question);
            this.addLog(`第${index + 1}道题搜索成功`, "success");
            this.addLog(`剩余次数:${String(((_a = answerData.meta) == null ? void 0 : _a.credit_remaining) ?? "未知")}`, "primary");
          } else {
            this.addLog(`第${index + 1}道题搜索失败，<a class="log-action-link" href="#" data-log-action="show-answer-tab">点击查看原因</a>`, "danger");
            question.answerStatus = "error";
            question.answer = [((_b = answerData.error) == null ? void 0 : _b.message) || "未查询到答案"];
          }
          await ((_d = (_c = this._document) == null ? void 0 : _c.querySelectorAll(".switch-btn-box > button")[1]) == null ? void 0 : _d.click());
        }
      } else
        this.addLog("未解析到题目，请刷新重试或进入答题页面", "danger");
    });
    __publicField(this, "parseHtml", () => {
      if (!this._document)
        return [];
      const questionElements = this._document.querySelectorAll(".examPaper_subject");
      this.addQuestions(questionElements);
    });
    __publicField(this, "fillQuestion", (question) => {
      if (!this._window)
        return;
      if (question.type === "单选题" || question.type === "多选题") {
        question.answer.forEach((answer) => {
          const optionElement = this.findMatchedOption(question.options, String(answer));
          if (optionElement)
            this.clickOptionIfNeeded(optionElement);
        });
      } else if (question.type === "判断题") {
        let answer = "true";
        if (String(question.answer[0]).match(/(^|,)(正确|是|对|√|T|ri|right|true)(,|$)/)) {
          answer = "true";
        } else if (String(question.answer[0]).match(/(^|,)(错误|否|错|×|F|wr|wrong|false)(,|$)/)) {
          answer = "false";
        }
        for (const key in question.options) {
          if (this.normalizeJudgementText(key) === answer) {
            this.clickOptionIfNeeded(question.options[key]);
          }
        }
      } else if (question.type === "填空题" || question.type === "简答题") {
        this.fillTextQuestion(question);
      } else
        ;
    });
  }
  extractOptions(optionElements, optionSelector) {
    const optionsObject = {};
    const optionTexts = [];
    optionElements.forEach((optionElement) => {
      var _a;
      const optionTextContent = this.removeHtml(((_a = optionElement.querySelector(optionSelector)) == null ? void 0 : _a.innerHTML) || "");
      optionsObject[optionTextContent] = optionElement;
      optionTexts.push(optionTextContent);
    });
    return [optionsObject, optionTexts];
  }
  addQuestions(questionElements) {
    questionElements.forEach((questionElement) => {
      var _a, _b;
      const titleElement = questionElement == null ? void 0 : questionElement.querySelector(".subject_describe div,.smallStem_describe p");
      const shadowDom = (_b = (_a = titleElement == null ? void 0 : titleElement.__Ivue__) == null ? void 0 : _a._data) == null ? void 0 : _b.shadowDom;
      const questionTitle = (shadowDom == null ? void 0 : shadowDom.textContent) || (titleElement == null ? void 0 : titleElement.textContent) || "";
      let searchStem = "";
      if (shadowDom && typeof shadowDom === "object" && "nodeType" in shadowDom) {
        searchStem = extractRawTextFromElement(shadowDom);
      } else if (typeof shadowDom === "string") {
        searchStem = extractRawTextFromHtml(shadowDom, this._document);
      } else if (typeof (shadowDom == null ? void 0 : shadowDom.innerHTML) === "string") {
        searchStem = extractRawTextFromHtml(shadowDom.innerHTML, this._document);
      }
      const optionElements = questionElement == null ? void 0 : questionElement.querySelectorAll(".label");
      const [optionsObject, optionTexts] = this.extractOptions(optionElements, ".node_detail");
      const questionKind = this.inferQuestionTypeByStructure(questionElement, Array.from(optionElements), optionTexts);
      let searchOptions = Array.from(optionElements).map((optionElement) => stripOptionLabel(extractRawTextFromElement(optionElement.querySelector(".node_detail"))));
      if (questionKind === "3") {
        searchOptions = Array.from(optionElements).map((optionElement, index) => extractJudgementToken(optionElement, searchOptions[index] || optionTexts[index]) || searchOptions[index]);
      }
      const questionType = this.mapQuestionType(questionKind);
      this.questions.push({
        element: questionElement,
        type: questionType,
        title: questionTitle,
        optionsText: optionTexts,
        options: optionsObject,
        searchText: { stem: searchStem, options: searchOptions },
        answer: [],
        workType: "zhs",
        refer: this._window.location.href
      });
    });
  }
  mapQuestionType(type) {
    const typeMap = {
      "0": "单选题",
      "1": "多选题",
      "2": "填空题",
      "3": "判断题",
      "4": "简答题",
      "8": "其他"
    };
    return typeMap[type] || "其他";
  }
  clickOptionIfNeeded(optionElement) {
    const input = optionElement.querySelector("input");
    const className = optionElement.getAttribute("class") || "";
    if (input == null ? void 0 : input.checked)
      return;
    if (optionElement.getAttribute("aria-checked") === "true")
      return;
    if (/\b(active|checked|selected|is-checked)\b/.test(className))
      return;
    if (optionElement.querySelector(".active, .checked, .selected, .is-checked"))
      return;
    optionElement.click();
  }
  fillTextQuestion(question) {
    const fields = [
      ...Array.from(question.element.querySelectorAll("input")),
      ...Array.from(question.element.querySelectorAll("textarea")),
      ...Array.from(question.element.querySelectorAll('[contenteditable="true"]'))
    ].filter((field) => {
      if (field instanceof HTMLInputElement) {
        const type = (field.getAttribute("type") || "text").toLowerCase();
        return ["", "text", "search", "number", "tel", "url", "email"].includes(type) && !field.disabled && !field.hidden;
      }
      return true;
    });
    fields.forEach((field, index) => {
      const answer = String(question.answer[index] ?? question.answer[0] ?? "");
      if (field instanceof HTMLInputElement || field instanceof HTMLTextAreaElement) {
        field.value = String(answer);
        field.dispatchEvent(new Event("input", { bubbles: true }));
        field.dispatchEvent(new Event("change", { bubbles: true }));
        return;
      }
      field.textContent = answer;
      field.dispatchEvent(new Event("input", { bubbles: true }));
    });
  }
}

// ============================================================================
// 12. 智慧树页面拦截与答题入口 useZhsAnswerLogic (原脚本 6712-6777 行)
// ============================================================================
const hookError = () => {
  console.log("hookError");
  const oldset = _unsafeWindow.setInterval;
  const oldout = _unsafeWindow.setTimeout;
  _unsafeWindow.setInterval = function(...args) {
    const err = new Error();
    if (err.stack && err.stack.indexOf("checkoutNotTrustScript") !== -1) {
      return -1;
    }
    return oldset.call(this, ...args);
  };
  _unsafeWindow.setTimeout = function(...args) {
    const err = new Error();
    if (err.stack && err.stack.indexOf("checkoutNotTrustScript") !== -1) {
      return -1;
    }
    return oldout.call(this, ...args);
  };
};
class XMLHttpRequestInterceptor {
  constructor(urlList, callback) {
    __publicField(this, "xhr");
    __publicField(this, "originalOpen");
    __publicField(this, "originalSend");
    __publicField(this, "callback");
    this.xhr = new XMLHttpRequest();
    this.originalOpen = this.xhr.open;
    this.originalSend = this.xhr.send;
    this.callback = callback;
    this.intercept(urlList);
  }
  intercept(urlList) {
    const self = this;
    XMLHttpRequest.prototype.open = function(method, url2) {
      self.originalOpen.apply(this, [method, url2]);
      const shouldIntercept = urlList.some((urlItem) => url2.includes(urlItem));
      if (shouldIntercept) {
        self.callback(this.responseText);
      }
    };
  }
}
const useZhsAnswerLogic = async () => {
  hookError();
  const logStore = useLogStore();
  const questionStore = useQuestionStore();
  questionStore.clearQuestion();
  logStore.addLog(`进入答题页面，开始准备答题`, "primary");
  logStore.addLog(`正在解析题目, 请等待5s`, "warning");
  new XMLHttpRequestInterceptor(["gateway/t/v1/answer/hasAnswer"], async () => {
    await sleep(1);
    _unsafeWindow.document.getSelection = function() {
      return {
        removeAllRanges: function() {
        }
      };
    };
    _unsafeWindow.document.onselectstart = true;
    _unsafeWindow.document.oncontextmenu = true;
    _unsafeWindow.document.oncut = true;
    _unsafeWindow.document.oncopy = true;
    _unsafeWindow.document.onpaste = true;
    await new ZhsQuestionHandler().init();
    return true;
  });
};


// ============================================================================
// 13. 入口路由对照 (原脚本 6798-6808 行)
//    原脚本按 URL 关键字分发; 提取版不包含整套页面 UI, 仅列出对应关系:
//      /mycourse/studentstudy -> useCxChapterLogic -> 其中答题相关为 processWork 与 createChapterVideoQuizWatcher
//      /mooc2/work/dowork     -> useCxWorkLogic
//      /exam-ans/exam         -> useCxExamLogic
//      /stuExamWeb.html       -> useZhsAnswerLogic
// ============================================================================

