<script setup lang="ts">
import { computed, ref } from "vue";
import {
  CloudUpload,
  FileText,
  X,
  Check,
  RotateCw,
  ArrowRight,
} from "lucide-vue-next";
import { request } from "./library";
const props = defineProps<{ token: string; busy: boolean }>();
const emit = defineEmits<{ busy: [value: boolean]; done: []; tasks: [] }>();
type Item = {
  file: File;
  key: string;
  state: "waiting" | "sending" | "ok" | "invalid" | "error";
  message: string;
};
const queue = ref<Item[]>([]);
const input = ref<HTMLInputElement>();
const dragging = ref(false);
const pending = computed(() =>
  queue.value.filter((i) => i.state === "waiting" || i.state === "error"),
);
const accepted = computed(
  () => queue.value.filter((i) => i.state === "ok").length,
);
function add(files?: FileList | null) {
  dragging.value = false;
  if (!files || props.busy) return;
  for (const file of Array.from(files)) {
    if (
      queue.value.some(
        (i) =>
          i.file.name === file.name &&
          i.file.size === file.size &&
          i.file.lastModified === file.lastModified,
      )
    )
      continue;
    const issue = !file.name.toLowerCase().endsWith(".pdf")
      ? "仅支持 PDF"
      : !file.size
        ? "空文件"
        : file.size > 50 * 1024 ** 2
          ? "超过 50 MiB"
          : "";
    queue.value.push({
      file,
      key: crypto.randomUUID(),
      state: issue ? "invalid" : "waiting",
      message: issue || "待上传",
    });
  }
  if (input.value) input.value.value = "";
}
async function send() {
  if (props.busy) return;
  emit("busy", true);
  try {
    // A retry reuses the original key, including after a lost HTTP response.
    for (const item of pending.value) {
      item.state = "sending";
      item.message = "上传并检查中…";
      const body = new FormData();
      body.append("file", item.file);
      try {
        const result = await request("/documents", props.token, {
          method: "POST",
          headers: { "Idempotency-Key": item.key },
          body,
        });
        item.state = "ok";
        item.message =
          (
            {
              ready: "已有结果",
              running: "解析中",
              failed: "已有失败任务",
              cancelled: "任务已取消",
            } as Record<string, string>
          )[result.state] || "已入队";
      } catch (e) {
        item.state = "error";
        item.message = (e as Error).message;
      }
    }
  } finally {
    emit("busy", false);
    emit("done");
  }
}
</script>
<template>
  <p class="hint">一次导入多篇论文，按顺序上传并在本机解析。</p>
  <input
    hidden
    ref="input"
    type="file"
    accept=".pdf,application/pdf"
    multiple
    @change="add(input?.files)"
  />
  <button
    class="drop"
    :class="{ dragging }"
    :disabled="busy"
    @click="input?.click()"
    @dragover.prevent="dragging = true"
    @dragleave="dragging = false"
    @drop.prevent="add($event.dataTransfer?.files)"
  >
    <span><CloudUpload /></span>
    <strong>{{
      dragging ? "松开以添加文件" : "将 PDF 拖到这里，或点击选择"
    }}</strong>
    <small>支持多选 · 每篇最多 50 MiB、300 页</small>
  </button>
  <div v-if="queue.length" class="files" aria-live="polite">
    <div v-for="(item, i) in queue" :key="item.key" :class="item.state">
      <FileText />
      <div>
        <strong>{{ item.file.name }}</strong
        ><small
          >{{ (item.file.size / 1024 / 1024).toFixed(2) }} MiB ·
          {{ item.message }}</small
        >
      </div>
      <Check v-if="item.state === 'ok'" /><RotateCw
        v-else-if="item.state === 'sending'"
      />
      <button
        v-else
        :disabled="busy"
        aria-label="移除"
        @click="queue.splice(i, 1)"
      >
        <X />
      </button>
    </div>
  </div>
  <footer>
    <button v-if="accepted" :disabled="busy" @click="emit('tasks')">
      查看处理任务 <ArrowRight />
    </button>
    <small v-else>{{
      queue.length ? "已选择 " + queue.length + " 个文件" : "文件保存在本机"
    }}</small>
    <button
      class="primary"
      v-if="pending.length || !accepted"
      :disabled="busy || !pending.length"
      @click="send"
    >
      {{
        busy
          ? "上传中…"
          : pending.some((i) => i.state === "error")
            ? "重试未完成项"
            : "开始上传" + (pending.length ? " · " + pending.length : "")
      }}
    </button>
    <strong v-if="accepted && !pending.length">已接收 {{ accepted }} 篇</strong>
  </footer>
</template>
<style scoped>
.hint {
  margin: 0 0 18px;
}
.drop {
  width: 100%;
  padding: 30px 10px;
  background:
    radial-gradient(#14695516 0.8px, transparent 1px) 0 0/12px 12px,
    #f2f8f4;
  border: 1.5px dashed #84b3a3;
  border-radius: 16px;
  flex-direction: column;
}
.drop > * {
  pointer-events: none;
}
.drop.dragging,
.drop:hover {
  background-color: #e0f4e8;
  border-color: #0d7765;
}
.drop span {
  background: white;
  border: 1px solid #d3e6dc;
  box-shadow: 0 3px #d9eae1;
  border-radius: 16px;
  padding: 13px;
  margin-bottom: 7px;
  display: flex;
}
.drop svg {
  color: #0b7665;
  width: 30px;
  height: 30px;
}
.files {
  overflow: auto;
  max-height: 32vh;
  margin-top: 12px;
}
.files > div,
footer {
  display: flex;
  align-items: center;
  gap: 13px;
  padding: 12px 2px;
  border-bottom: 1px solid var(--line);
}
.files > div > div {
  flex: 1;
  min-width: 0;
}
.files strong {
  display: block;
  text-overflow: ellipsis;
  overflow: hidden;
  white-space: nowrap;
}
.files small {
  display: block;
}
.files .invalid small,
.files .error small {
  color: #a43727;
}
.ok,
.ok small,
footer strong {
  color: #116453;
}
footer {
  justify-content: space-between;
  border: none;
  padding-bottom: 2px;
  flex-wrap: wrap;
}
</style>
