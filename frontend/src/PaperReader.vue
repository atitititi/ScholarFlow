<script setup lang="ts">
import { ref, computed, nextTick, onMounted, onBeforeUnmount } from "vue";
import {
  ArrowLeft,
  Languages,
  ChevronLeft,
  ChevronRight,
  Files,
  MessagesSquare,
  BookOpen,
  Check,
  Search,
  FileText,
} from "lucide-vue-next";
import { request, readable, type Paper } from "./library";
import { render, renderPaper } from "./markdown";
import ResearchChat from "./ResearchChat.vue";
const props = defineProps<{
  initial: Paper;
  papers: Paper[];
  owner: string;
  token: string;
  folders: Record<string, string[]>;
  returnChat: boolean;
}>();
const emit = defineEmits(["exit", "brief", "recent"]);
const paper = ref(props.initial),
  page = ref(1),
  search = ref(""),
  panel = ref("read");
const list = computed(() =>
  props.papers.filter(
    (p) =>
      readable(p) &&
      p.filename.toLowerCase().includes(search.value.toLowerCase()),
  ),
);
const root = ref<HTMLElement>(),
  loading = ref(false),
  error = ref(""),
  enabled = ref(false);
type Block = {
  text: string;
  html: string;
  translation?: string;
  status?: string;
};
const blocks = ref<Block[]>([]);
let generation = 0;
function eligible(block: Block) {
  return (
    !block.html.includes("<img ") &&
    block.text.length <= 2400 &&
    !/<table\b/i.test(block.text)
  );
}
const translatable = computed(() => blocks.value.filter(eligible));
const completed = computed(
  () => translatable.value.filter((b) => b.translation).length,
);
const endpoint = computed(() => "/documents/" + paper.value.doc_id);
const position = new Map<string, number>();
let writes = Promise.resolve();
const exiting = ref(false);
function save(data: {state: Paper["state"]} | {page:number; paragraph:number}) {
  const target = paper.value;
  const path = endpoint.value + "/reading?version=" + target.version;
  writes = writes.then(async () => {
    try {
      await request(path, props.token, {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(data),
      });
      Object.assign(target, data);
      const entry = props.papers.find(p => p.version === target.version);
      if (entry) Object.assign(entry, data);
    } catch {
      if (target.version === paper.value.version) error.value = "阅读进度保存失败";
    }
  });
}
async function leave() {
  if (exiting.value) return;
  exiting.value = true;
  clearTimeout(bookmark);
  generation++;
  enabled.value = false;
  await writes;
  emit("exit");
}
async function load(n: number, para = 1) {
  const id = ++generation;
  page.value = Math.max(1, Math.min(n || 1, paper.value.page_count || 1));
  position.set(paper.value.version, page.value);
  blocks.value = [];
  error.value = "";
  loading.value = true;
  try {
    const data = await request(
      endpoint.value +
        "/pages/" +
        page.value +
        "?version=" +
        paper.value.version,
      props.token,
    );
    if (id !== generation) return;
    blocks.value = data.blocks.map((b: { text: string }) => ({
      text: b.text,
      html: renderPaper(b.text),
    }));
    if (paper.value.state === "unread") save({state:"reading"});
    loading.value = false;
    await nextTick();
    if (id !== generation || !root.value) return;
    root.value.scrollTop = 0;
    const anchor =
      root.value.querySelectorAll<HTMLElement>(".passage")[para - 1];
    if (para > 1 && anchor) {
      anchor.scrollIntoView({ block: "start" });
      anchor.animate(
        [{ background: "#cbead9" }, { background: "transparent" }],
        1800,
      );
    }
    if (!blocks.value.length) error.value = "这一页没有识别到文字。";
    else void save({ page: page.value, paragraph: anchor ? para : 1 });
    schedule();
  } catch {
    if (id === generation) {
      error.value = "加载失败，请重试";
      loading.value = false;
    }
  }
}
function switchPaper(p: Paper, cite = false) {
  panel.value = "read";
  if (p.version !== paper.value.version) {
    enabled.value = false;
    paper.value = p;
    emit("recent", p);
  }
  load(
    cite ? p.page || 1 : position.get(p.version) || p.page || 1,
    cite ? p.paragraph || 1 : 1,
  );
}
function visible() {
  if (!root.value || !root.value.clientHeight) return [];
  const box = root.value.getBoundingClientRect();
  return Array.from(root.value.querySelectorAll(".passage")).flatMap(
    (node, i) => {
      const rect = node.getBoundingClientRect();
      return rect.bottom > box.top + 4 && rect.top < box.bottom - 4 ? [i] : [];
    },
  );
}
let bookmark: number | undefined;
function scrolled() {
  if (exiting.value) return;
  clearTimeout(bookmark);
  const id = generation;
  bookmark = window.setTimeout(() => {
    const first = visible()[0];
    if (first !== undefined && generation === id)
      void save({ page: page.value, paragraph: first + 1 });
  }, 700);
}
function schedule() {
  if (!enabled.value) return;
  blocks.value.forEach((block, i) => {
    if (block.translation || block.status || block.html.includes("<img "))
      return;
    if (!eligible(block)) {
      block.status = "表格或长段落暂不支持翻译";
      return;
    }
    void translateBlock(block, i, generation);
  });
}
async function translateBlock(block: Block, i: number, id: number) {
  const valid = () => id === generation && enabled.value;
  block.status = "翻译中…";
  const params = {
    doc_id: paper.value.doc_id!,
    version: paper.value.version,
    page: String(page.value),
    paragraph: String(i + 1),
  };
  const api = (path: string) => request(path, props.token);
  try {
    let job = await api("/translations?" + new URLSearchParams(params));
    if (!valid()) return;
    if (!job) {
      job = await request("/translate", props.token, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          "Idempotency-Key": crypto.randomUUID(),
        },
        body: JSON.stringify({
          ...params,
          page: page.value,
          paragraph: i + 1,
          allow_external: true,
        }),
      });
    }
    while (["pending", "running"].includes(job.state)) {
      await new Promise((resolve) => setTimeout(resolve, 650));
      if (!valid()) return;
      job = await api("/jobs/" + job.job_id);
    }
    if (job.state !== "ready") throw Error();
    block.translation = (
      await api("/jobs/" + job.job_id + "/export")
    ).translation;
  } catch {
    block.status = "翻译失败，点击重试";
  } finally {
    if (block.status === "翻译中…") block.status = "";
    if (valid() && !block.translation && !block.status) schedule();
  }
}
onMounted(() => {
  load(paper.value.page || 1, paper.value.paragraph || 1);
});
onBeforeUnmount(() => {
  clearTimeout(bookmark);
  generation++;
  enabled.value = false;
});
</script>
<template>
  <div class="desk" :class="panel">
    <div class="tabs">
      <button @click="leave"><ArrowLeft /></button
      ><button @click="panel = 'files'"><Files />文献</button
      ><button
        @click="
          panel = 'read';
          schedule();
        "
      >
        <BookOpen />阅读</button
      ><button @click="panel = 'chat'"><MessagesSquare />助手</button>
    </div>
    <div class="catalog">
      <button class="back" @click="leave">
        <ArrowLeft />{{ returnChat ? "返回对话" : "返回文献库" }}
      </button>
      <label
        ><Search /><input
          v-model="search"
          placeholder="查找论文"
          aria-label="查找论文"
      /></label>
      <div class="count">可阅读文献 · {{ list.length }}</div>
      <button
        v-for="p in list"
        :key="p.version"
        class="entry"
        :class="{ chosen: p.version === paper.version }"
        @click="switchPaper(p)"
      >
        <FileText /><span
          >{{ p.filename }}<small>{{ p.page_count }} 页</small></span
        >
      </button>
    </div>
    <div class="center">
      <div class="bar">
        <button title="上一页" :disabled="page <= 1" @click="load(page - 1)">
          <ChevronLeft />上一页
        </button>
        <input
          type="number"
          aria-label="页码"
          :value="page"
          min="1"
          :max="paper.page_count || 1"
          @change="
            load(Math.floor(Number(($event.target as HTMLInputElement).value)))
          "
        />
        / {{ paper.page_count }}
        <button
          title="下一页"
          :disabled="page >= Number(paper.page_count)"
          @click="load(page + 1)"
        >
          下一页<ChevronRight />
        </button>
        <button
          class="translate"
          :aria-pressed="enabled"
          title="开启后，将当前整页可翻译段落发送至配置的翻译 API，可能计费"
          @click="
            enabled = !enabled;
            schedule();
          "
        >
          <Languages />{{ enabled ? "双语开启" : "双语翻译" }}
        </button>
      </div>
      <div ref="root" class="sheet" @scroll.passive="scrolled">
        <div class="running">{{ paper.filename }}</div>
        <small v-if="enabled"
          >整页翻译 {{ completed }} / {{ translatable.length }} 段 · 调用 API
          可能计费</small
        >
        <p v-if="loading">正在加载…</p>
        <p v-if="error">
          {{ error }} <button @click="load(page)">重试</button>
        </p>
        <div
          v-for="(b, i) in blocks"
          :key="i"
          class="passage"
          @click="save({ page, paragraph: i + 1 })"
        >
          <div class="md" v-html="b.html"></div>
          <div
            v-if="enabled && b.translation"
            class="md translated"
            v-html="render(b.translation)"
          ></div>
          <button
            v-else-if="enabled && b.status"
            class="state"
            :disabled="!b.status.includes('重试')"
            @click.stop="
              b.status = '';
              schedule();
            "
          >
            {{ b.status }}
          </button>
        </div>
        <div class="end">
          <button
            v-if="page < Number(paper.page_count)"
            @click="load(page + 1)"
          >
            下一页 <ChevronRight /></button
          ><button
            v-else
            @click="
              save({ state: 'read' });
            "
          >
            <Check />{{ paper.state === "read" ? "已读完" : "标为已读" }}
          </button>
        </div>
      </div>
    </div>
    <div class="assistant">
      <ResearchChat
        embedded
        :key="paper.version"
        :initial="paper"
        :papers="papers"
        :owner="owner"
        :token="token"
        :folders="folders"
        @cite="switchPaper($event, true)"
        @brief="(p, r) => emit('brief', p, r)"
      />
    </div>
  </div>
</template>
<style scoped>
.desk {
  height: 100dvh;
  display: grid;
  grid-template-rows: minmax(0, 1fr);
  grid-template-columns: clamp(200px, 17vw, 290px) minmax(0, 1fr) clamp(
      310px,
      27vw,
      490px
    );
  background: #f2f6f3;
  overflow: hidden;
}
.catalog,
.sheet {
  overflow: auto;
  min-height: 0;
}
.catalog {
  padding: 0 12px;
  border-right: 1px solid #d5e2db;
}
.back {
  height: 60px;
  font-weight: 600;
}
.catalog label {
  padding: 9px;
  background: #fff;
  border: 1px solid #dde6df;
  border-radius: 9px;
}
.catalog input {
  min-width: 0;
  width: 100%;
  border: 0;
}
.count {
  font-size: 12px;
  color: #667d75;
  margin: 22px 8px 8px;
}
.entry {
  width: 100%;
  justify-content: flex-start;
  text-align: left;
  align-items: start;
  padding: 12px 9px;
  font-size: 13px;
}
.entry span {
  overflow-wrap: anywhere;
}
.entry small {
  display: block;
  margin-top: 5px;
}
.chosen {
  background: #d8ece1;
  color: #125f51;
}
.center {
  display: grid;
  grid-template-rows: auto minmax(0, 1fr);
  min-width: 0;
  background: #fffefa;
}
.bar,
.tabs,
.end {
  display: flex;
  align-items: center;
}
.bar {
  padding: 9px 14px;
  gap: 3px;
  min-height: 60px;
  background: white;
  border-bottom: 1px solid #e3eae5;
  font-size: 13px;
  flex-wrap: wrap;
}
.bar input {
  width: 46px;
  border: 1px solid #d7e5dd;
  border-radius: 6px;
  text-align: center;
  padding: 4px;
}
.translate {
  margin-left: auto;
  color: #126856;
  background: #e9f3ee;
}
.translate[aria-pressed="true"] {
  background: #116856;
  color: white;
}
.sheet {
  padding: 25px max(6%, calc((100% - 760px) / 2)) 60px;
  scroll-padding-top: 24px;
}
.running {
  font-size: 12px;
  color: #627a70;
  overflow-wrap: anywhere;
  border-bottom: 1px solid #e5ebe4;
  padding-bottom: 12px;
  margin-bottom: 24px;
}
.passage {
  margin: 0 0 1.1em;
}
.md {
  font:
    17px/1.85 Georgia,
    "Microsoft YaHei",
    serif;
  color: #22332f;
  overflow-wrap: anywhere;
}
.md :deep(p) {
  margin: 0;
  color: inherit;
  line-height: inherit;
}
.md :deep(h1),
.md :deep(h2),
.md :deep(h3) {
  font-family: Arial, "Microsoft YaHei", sans-serif;
  letter-spacing: -0.025em;
  line-height: 1.32;
  margin: 1em 0 0.45em;
}
.md :deep(h1) {
  font-size: 1.75em;
}
.md :deep(table) {
  display: block;
  overflow: auto;
  border-collapse: collapse;
  font: 13px/1.6 system-ui;
}
.md :deep(th),
.md :deep(td) {
  padding: 7px 10px;
  border: 1px solid #cedbd5;
  white-space: nowrap;
}
.md :deep(th) {
  background: #eef5f1;
}
.md :deep(pre),
.md :deep(.katex-display) {
  overflow: auto;
}
.translated {
  font: 15px/1.9 system-ui;
  color: #225e50;
  margin-top: 10px;
  padding: 9px 14px;
  border-left: 3px solid #8cc3ac;
  background: #f0f7f2;
}
.state {
  font-size: 12px;
  color: #23705d;
}
.end {
  justify-content: center;
  margin-top: 30px;
}
.assistant {
  border-left: 1px solid #dce5df;
  min-width: 0;
  min-height: 0;
}
.tabs {
  display: none;
}
@media (max-width: 960px) {
  .desk {
    grid-template-columns: 100%;
    grid-template-rows: 48px minmax(0, 1fr);
  }
  .tabs {
    display: flex;
    justify-content: space-around;
  }
  .desk:not(.read) .center,
  .desk:not(.files) .catalog,
  .desk:not(.chat) .assistant {
    display: none;
  }
  .bar {
    padding: 6px;
    font-size: 12px;
  }
  .bar button {
    padding: 5px;
  }
  .sheet {
    padding: 18px;
  }
  .md {
    font-size: 16px;
  }
}
.md :deep(img) {
  display: block;
  max-width: 100%;
  height: auto;
  margin: 1.4em auto;
}
</style>
