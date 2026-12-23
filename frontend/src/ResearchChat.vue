<script setup lang="ts">
import { computed, nextTick, ref } from "vue";
import {
  ArrowLeft,
  ArrowUp,
  BookOpen,
  FileText,
  MessageSquare,
  Plus,
  X,
} from "lucide-vue-next";
import { type Paper } from "./library";

type Reply = {
  answer: string;
  covered?: number;
  total?: number;
  turn_id?: string;
  citations: {
    version?: string;
    filename?: string;
    evidence: string;
    page: number;
    paragraph: number;
    quote: string;
  }[];
};
type Thread = {
  id: string;
  files: string[];
  turns: { question: string; reply: Reply }[];
};
const props = defineProps<{
  papers: Paper[];
  initial?: Paper;
  embedded?: boolean;
  token: string;
  owner: string;
  folders: Record<string, string[]>;
}>();
const emit = defineEmits<{ exit: []; cite: [Paper]; brief: [Paper, Reply] }>();
import { render } from "./markdown";
const key =
  "sf-research:" +
  props.owner +
  (props.embedded ? ":paper:" + props.initial?.version : "");
const threads = ref<Thread[]>([]);
try {
  threads.value = JSON.parse(localStorage.getItem(key) || "[]");
} catch {}
const active = ref("");
const indexed = computed(() =>
  props.papers.filter((p) => p.availability === "indexed"),
);
const thread = computed(() => threads.value.find((t) => t.id === active.value));
const papersByVersion = computed(
  () => new Map(indexed.value.map((p) => [p.version, p])),
);
const selected = computed(
  () => thread.value?.files.map((id) => papersByVersion.value.get(id)) || [],
);
const draft = ref("");
const busy = ref(false);
const streamText = ref("");
const phase = ref("");
const pendingQuestion = ref("");
const error = ref("");
const picking = ref(false);
const find = ref("");
const log = ref<HTMLElement>();
function persist() {
  try {
    localStorage.setItem(key, JSON.stringify(threads.value));
    localStorage.setItem(key + ":active", active.value);
  } catch {
    error.value = "浏览器无法保存对话，当前会话仍可继续使用。";
  }
}
function select(id: string) {
  active.value = id;
  draft.value = error.value = "";
  picking.value = false;
  persist();
  nextTick(() => log.value?.scrollTo(0, log.value.scrollHeight));
}
function create(files: string[] = []) {
  const id = crypto.randomUUID();
  threads.value.unshift({ id, files: [...files], turns: [] });
  select(id);
}
const prior = localStorage.getItem(key + ":active");
if (props.initial && (!props.embedded || !threads.value.length))
  create([props.initial.version]);
else if (threads.value.length)
  select(threads.value.find((t) => t.id === prior)?.id || threads.value[0].id);
else create();
function toggle(p: Paper) {
  const t = thread.value;
  if (!t) return;
  const files = t.files.includes(p.version)
    ? t.files.filter((x) => x !== p.version)
    : [...t.files, p.version];
  changeFiles(files);
}
function changeFiles(files: string[]) {
  const t = thread.value;
  if (!t) return;
  if (t.turns.length) {
    const text = draft.value;
    create(files);
    draft.value = text;
  } else {
    t.files = files;
    persist();
  }
}
function enter(event: KeyboardEvent) {
  if (
    event.isComposing ||
    event.keyCode === 229 ||
    event.shiftKey ||
    event.ctrlKey ||
    event.metaKey ||
    event.altKey
  )
    return;
  event.preventDefault();
  send();
}
async function send(summary = false) {
  const t = thread.value;
  const papers = selected.value;
  const question = summary
    ? "提炼这篇论文的关键要点，每点简短，保留引用。"
    : draft.value.trim();
  if (busy.value || !t || papers.some((p) => !p) || !question) return;
  const targets = papers.map((p) => ({
    doc_id: p!.doc_id,
    version: p!.version,
  }));
  const previous = t.turns.at(-1)?.reply.turn_id;
  busy.value = true;
  streamText.value = "";
  phase.value = "正在思考…";
  pendingQuestion.value = question;
  error.value = "";
  picking.value = false;
  await nextTick();
  log.value?.scrollTo(0, log.value.scrollHeight);
  try {
    let reply: Reply;
    if (!props.token && !papers.length) throw Error("示例模式请选择示例论文。");
    if (!props.token && papers.every((p) => p?.note)) {
      reply = {
        answer: papers.map((p) => p!.filename + "\n" + p!.note).join("\n\n"),
        citations: [],
      };
    } else {
      const response = await fetch("/api/v1/assistant", {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          Authorization: "Bearer " + props.token,
        },
        body: JSON.stringify({ query: question, previous, targets }),
      });
      if (!response.ok || !response.body)
        throw Error("对话请求失败，请检查文献范围或刷新页面。");
      const reader = response.body
        .pipeThrough(new TextDecoderStream())
        .getReader();
      let buffer = "";
      let result: Reply | undefined;
      while (true) {
        const part = await reader.read();
        if (part.done) break;
        buffer += part.value;
        const lines = buffer.split("\n");
        buffer = lines.pop() || "";
        for (const line of lines) {
          const item = JSON.parse(line);
          if (item.error) throw Error(item.error + " " + item.reason);
          if (item.delta) streamText.value += item.delta;
          if (item.status) phase.value = item.status;
          if (item.result) result = item.result;
        }
        await nextTick();
        log.value?.scrollTo(0, log.value.scrollHeight);
      }
      if (!result) throw Error("连接中断，请重试");
      reply = result;
    }
    t.turns.push({ question, reply });
    draft.value = "";
    persist();
    if (summary && papers.length === 1 && papers[0] && reply.citations.length)
      emit("brief", papers[0], reply);
  } catch (e) {
    error.value = (e as Error).message;
  } finally {
    busy.value = false;
    pendingQuestion.value = "";
    await nextTick();
    log.value?.scrollTo(0, log.value.scrollHeight);
  }
}
function cite(c: Reply["citations"][number]) {
  const paper =
    indexed.value.find((p) => p.version === c.version) ||
    (!c.version && selected.value.length === 1 ? selected.value[0] : undefined);
  if (paper) emit("cite", { ...paper, page: c.page, paragraph: c.paragraph });
}
</script>

<template>
  <div class="chat-workspace" :class="{ embedded }">
    <div v-if="!embedded" class="threads">
      <button class="back" :disabled="busy" @click="emit('exit')">
        <ArrowLeft />文献库
      </button>
      <button class="new" :disabled="busy" @click="create()">
        <Plus />新对话
      </button>
      <nav aria-label="对话列表">
        <button
          v-for="t in threads"
          :key="t.id"
          :disabled="busy"
          :class="{ active: t.id === active }"
          @click="select(t.id)"
        >
          <MessageSquare /><span>{{ t.turns[0]?.question || "新对话" }}</span>
        </button>
      </nav>
    </div>
    <div class="chat-main">
      <div class="chat-top">
        <select
          v-if="embedded && threads.length > 1"
          aria-label="切换对话"
          :value="active"
          :disabled="busy"
          @change="select(($event.target as HTMLSelectElement).value)"
        >
          <option v-for="(t, index) in threads" :value="t.id">
            {{ t.turns[0]?.question || "新对话 " + (threads.length - index) }}
          </option></select
        ><strong v-else>{{ embedded ? "论文助手" : "AI 研究" }}</strong
        ><button
          v-if="embedded"
          :disabled="busy"
          @click="create(initial ? [initial.version] : [])"
        >
          <Plus />新对话</button
        ><button
          v-if="!embedded"
          :disabled="busy"
          :aria-expanded="picking"
          @click="
            picking = !picking;
            find = '';
          "
        >
          <FileText />选择论文<span v-if="thread?.files.length"
            >· {{ thread.files.length }}</span
          >
        </button>
      </div>
      <div v-if="picking" class="picker">
        <input
          v-model="find"
          aria-label="搜索已索引论文"
          placeholder="搜索已索引论文"
        />
        <small>未指定时可按需搜索整个文库。切换范围会开启新对话。</small>
        <div class="bulk">
          <button @click="changeFiles([])">清空选择</button
          ><button @click="changeFiles(indexed.map((p) => p.version))">
            全选
          </button>
          <button
            v-for="(ids, name) in folders"
            :disabled="!indexed.some((p) => ids.includes(p.version))"
            @click="
              changeFiles(
                indexed
                  .filter((p) => ids.includes(p.version))
                  .map((p) => p.version),
              )
            "
          >
            {{ name }}
          </button>
        </div>
        <label
          v-for="p in indexed.filter((p) =>
            p.filename.toLowerCase().includes(find.trim().toLowerCase()),
          )"
          :key="p.version"
        >
          <input
            type="checkbox"
            :checked="thread?.files.includes(p.version)"
            @change="toggle(p)"
          />
          <span>{{ p.filename }}</span>
        </label>
        <p v-if="!indexed.length">文库中暂无已索引的论文。</p>
      </div>
      <div ref="log" class="chat-log" aria-live="polite">
        <div v-if="!thread?.turns.length && !busy" class="chat-empty">
          <BookOpen />
          <h1>{{ embedded ? "想了解这篇论文的什么内容？" : "开始研究" }}</h1>
          <p v-if="!embedded">可以直接聊天，也可以让我查阅文库。</p>
          <button v-else @click="draft = '论文使用了什么研究方法？'">
            研究方法是什么？
          </button>
          <button v-if="!selected.length" class="solid" @click="picking = true">
            选择论文
          </button>
          <button
            v-if="selected.length === 1 && selected[0]"
            class="solid"
            @click="send(true)"
          >
            提炼要点
          </button>
        </div>
        <div v-for="(turn, i) in thread?.turns" :key="i" class="turn">
          <div class="question">{{ turn.question }}</div>
          <div class="reply">
            <strong>ScholarFlow</strong>
            <div class="answer-md" v-html="render(turn.reply.answer)"></div>
            <small v-if="turn.reply.covered"
              >本轮返回证据 {{ turn.reply.covered }} /
              {{ turn.reply.total }} 篇</small
            >
            <button
              v-for="c in turn.reply.citations"
              :key="c.evidence"
              :disabled="busy"
              :title="c.quote"
              @click="cite(c)"
            >
              {{ c.evidence }} · {{ c.filename }} 第 {{ c.page }} 页 ↗
            </button>
          </div>
        </div>
        <div v-if="busy">
          <div class="question">{{ pendingQuestion }}</div>
          <p class="thinking" role="status">{{ streamText || phase }}</p>
        </div>
      </div>
      <form class="composer" @submit.prevent="send()">
        <div
          v-if="!embedded && selected.length <= 5 && selected.length"
          class="attachments"
        >
          <span v-for="(p, i) in selected" :key="i" :title="p?.filename"
            ><FileText />{{ p?.filename || "论文已不可用"
            }}<button
              v-if="p"
              type="button"
              :disabled="busy"
              :aria-label="'移除 ' + p.filename"
              @click="toggle(p)"
            >
              <X /></button
          ></span>
        </div>
        <button
          type="button"
          v-if="selected.length > 5"
          @click="picking = true"
        >
          已选择 {{ selected.length }} 篇论文
        </button>
        <div class="compose-row">
          <textarea
            v-model="draft"
            :disabled="busy"
            aria-label="输入研究问题"
            placeholder="输入问题，或让我查阅文库…"
            maxlength="16000"
            rows="2"
            @keydown.enter="enter"
          /><button
            class="primary"
            :disabled="busy || !draft.trim() || selected.some((p) => !p)"
            aria-label="发送"
          >
            <ArrowUp />
          </button>
        </div>
        <small v-if="error" role="alert">{{ error }}</small>
        <small v-else>{{
          token
            ? "问题、近期对话及按需检索的文献内容会发送至配置的 API，可能计费。"
            : "示例对话使用预写导读。"
        }}</small>
      </form>
    </div>
  </div>
</template>

<style scoped>
.bulk {
  display: flex;
  flex-wrap: wrap;
}
.thinking {
  white-space: pre-wrap;
  overflow-wrap: anywhere;
}
.chat-workspace {
  height: 100dvh;
  display: grid;
  grid-template-columns: minmax(170px, 244px) minmax(0, 1fr);
  background: #fcfdfa;
}
.threads {
  min-height: 0;
  overflow: auto;
  padding: 18px 14px;
  background: #eff4ef;
  border-right: 1px solid #dbe6de;
}
.threads button {
  justify-content: flex-start;
  text-align: left;
  width: 100%;
}
.threads .new {
  margin: 20px 0 12px;
  border: 1px solid #bfd6ca;
  background: #fff;
  color: #125c50;
}
.threads span {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.chat-main {
  position: relative;
  display: grid;
  grid-template-rows: auto minmax(0, 1fr) auto;
  min-width: 0;
}
.chat-top {
  height: 66px;
  border-bottom: 1px solid #dbe6de;
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 0 30px;
}
.chat-top button,
.reply button {
  background: #edf5ef;
  color: #126454;
}
.picker {
  position: absolute;
  z-index: 2;
  top: 61px;
  right: 24px;
  width: min(425px, 92%);
  max-height: 55vh;
  overflow: auto;
  display: grid;
  gap: 10px;
  padding: 14px;
  background: white;
  border: 1px solid #c9ddd0;
  border-radius: 13px;
  box-shadow: 0 12px 22px #163e351b;
}
.picker input:not([type="checkbox"]) {
  padding: 8px;
  border: 1px solid #b9d4c5;
  border-radius: 7px;
}
.picker label {
  align-items: start;
  padding: 6px 0;
  overflow-wrap: anywhere;
}
.chat-log {
  overflow: auto;
  padding: 28px max(6%, calc((100% - 800px) / 2));
  min-width: 0;
}
.chat-empty {
  min-height: 100%;
  display: grid;
  justify-items: center;
  align-content: center;
  text-align: center;
  gap: 9px;
}
.chat-empty h1,
.chat-empty p {
  margin: 0;
}
.chat-empty svg {
  color: #167766;
}
.turn {
  margin-bottom: 28px;
}
.question {
  margin-left: auto;
  width: fit-content;
  max-width: 85%;
  background: #e4f0e8;
  padding: 10px 15px;
  border-radius: 16px 16px 3px 16px;
}
.reply {
  margin-top: 20px;
}
.reply p,
.question {
  white-space: pre-wrap;
  overflow-wrap: anywhere;
}
.reply button {
  display: inline-flex;
  margin: 0 6px 5px 0;
  font-size: 12px;
}
.composer {
  width: min(800px, 92%);
  margin: 0 auto 20px;
  padding: 10px 12px;
  border: 1px solid #c7dace;
  border-radius: 15px;
  background: white;
  gap: 6px;
  box-shadow: 0 3px 10px #163e3510;
}
.compose-row,
.attachments,
.attachments span {
  display: flex;
  align-items: center;
  gap: 8px;
}
textarea {
  width: 100%;
  resize: vertical;
  max-height: 150px;
  border: 0;
  padding: 8px;
  font: inherit;
  color: inherit;
}
.attachments {
  flex-wrap: wrap;
}
.attachments span {
  max-width: 100%;
  overflow-wrap: anywhere;
  background: #ecf4ef;
  border-radius: 8px;
  padding: 2px 6px;
  font-size: 12px;
}
.attachments button {
  padding: 3px;
}
@media (max-width: 620px) {
  .chat-workspace {
    grid-template-columns: 1fr;
    grid-template-rows: auto minmax(0, 1fr);
  }
  .threads {
    border-right: 0;
    border-bottom: 1px solid #dbe6de;
    padding: 7px;
    display: flex;
    align-items: center;
    gap: 7px;
  }
  .threads .new {
    margin: 0;
  }
  .threads > .back,
  .threads > .new {
    width: auto;
    flex: none;
  }
  .threads nav {
    display: flex;
    min-width: 0;
    overflow: auto;
  }
  .threads nav button {
    width: 110px;
    flex: none;
  }
  .chat-top {
    height: 52px;
    padding: 0 12px;
  }
  .picker {
    top: 49px;
  }
}
.chat-workspace.embedded {
  display: block;
  height: 100%;
  background: #f7faf8;
}
.embedded .chat-main {
  height: 100%;
  min-height: 0;
  grid-template-rows: 60px minmax(0, 1fr) auto;
}
.embedded .chat-top select {
  position: static;
  opacity: 1;
  max-width: 55%;
  border: 0;
  background: transparent;
  font-weight: 600;
  text-overflow: ellipsis;
}
.embedded .chat-log {
  min-height: 0;
}
.embedded .chat-top {
  padding: 0 16px;
  height: 60px;
}
.embedded .chat-log {
  padding: 20px 16px;
  overflow-wrap: anywhere;
}
.embedded .chat-empty h1 {
  font-size: 17px;
  letter-spacing: 0;
}
.embedded .composer {
  margin-bottom: 12px;
}
.embedded .reply button {
  overflow-wrap: anywhere;
  white-space: normal;
  max-width: 100%;
}
.answer-md {
  overflow: auto;
  line-height: 1.8;
}
.answer-md :deep(pre) {
  white-space: pre-wrap;
}
</style>
