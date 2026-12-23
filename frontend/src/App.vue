<script setup lang="ts">
import { ref, computed, onMounted } from "vue";
import {
  LibraryBig,
  Star,
  BookOpen,
  Search,
  Plus,
  Folder,
  LogIn,
  LogOut,
  ArrowRight,
  ArrowUpDown,
  LayoutGrid,
  List,
  Ellipsis,
  Menu,
  X,
  RefreshCw,
  Upload,
  Check,
  Layers3,
  FileText,
} from "lucide-vue-next";
import {
  type Paper,
  labels,
  readable,
  samples,
  preferences,
  request,
  shelf,
} from "./library";
import { MessagesSquare } from "lucide-vue-next";
import UploadQueue from "./UploadQueue.vue";
const settings = ref<{
  base_url: string;
  model: string;
  configured: boolean;
  usage: Record<string, number>;
}>();
const apiSecret = ref("");
const savedSettings = ref(false);
async function showSettings() {
  show("设置");
  settings.value = undefined;
  apiSecret.value = "";
  savedSettings.value = false;
  await run(async () => {
    settings.value = await request("/desktop/settings", token.value);
  });
}
async function saveSettings() {
  if (!settings.value) return;
  const { base_url, model } = settings.value;
  await request("/desktop/settings", token.value, {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ base_url, model, api_key: apiSecret.value || null }),
  });
  apiSecret.value = "";
  settings.value = await request("/desktop/settings", token.value);
  savedSettings.value = true;
}
const desktop = import.meta.env.VITE_WORKSPACE !== "accounts";
const ready = ref(!desktop);
import { defineAsyncComponent } from "vue";
const PaperReader = defineAsyncComponent(() => import("./PaperReader.vue"));
const ResearchChat = defineAsyncComponent(() => import("./ResearchChat.vue"));
import Wave from "./Wave.vue";

type Result = {
  answer: string;
  citations: {
    evidence: string;
    page: number;
    paragraph: number;
    quote: string;
  }[];
};
const summaries = ref<Record<string, Result>>({});
const confirmPassword = ref("");
const chat = ref(false);
const chatPaper = ref<Paper>();
const auth = computed(() => ["登录", "注册"].includes(panel.value));
function brief(p: Paper) {
  return (
    p.points?.join("  ·  ") ||
    summaries.value[p.version]?.answer.replace(/\[E[\d.]+\]|[*#]/g, "").trim()
  );
}
function research(p?: Paper) {
  close();
  sidebar.value = false;
  chatPaper.value = p;
  chat.value = true;
}
function storeBrief(p: Paper, result: Result) {
  summaries.value[p.version] = result;
  saveSummaries();
}
function saveSummaries() {
  const slim = Object.fromEntries(
    Object.entries(summaries.value).map(([key, r]) => [
      key,
      {
        answer: r.answer,
        citations: r.citations.map((c) => ({ ...c, quote: "" })),
      },
    ]),
  );
  localStorage.setItem("sf-brief:" + uid.value, JSON.stringify(slim));
}
const papers = ref<Paper[]>(desktop ? [] : samples),
  pref = ref(preferences(""));
const user = ref(""),
  uid = ref(""),
  token = ref(""),
  password = ref(""),
  account = ref("");
const busy = ref(false),
  error = ref(""),
  panel = ref(""),
  dialog = ref<HTMLDialogElement>();
const q = ref(""),
  search = ref<HTMLInputElement>(),
  grid = ref(false),
  sidebar = ref(false);
const section = ref("文献库"),
  folder = ref(""),
  name = ref(""),
  tab = ref(""),
  sort = ref("默认顺序");
const picked = ref<Paper>(),
  reading = ref<Paper>();
const nav = [
  ["文献库", LibraryBig],
  ["我的星标", Star],
  ["正在阅读", BookOpen],
  ["处理任务", Layers3],
] as const;
const colors = ["#287c70", "#229d87", "#e68b46", "#4884cd", "#b66850"];
const tasks = computed(() => section.value === "处理任务");
const all = computed(() =>
  papers.value.map((p) =>
    p.note && pref.value.read.includes(p.version)
      ? { ...p, state: "read" as const, page: p.page_count }
      : p,
  ),
);
const source = computed(() =>
  all.value.filter((p) => {
    if (folder.value)
      return pref.value.folders[folder.value].includes(p.version);
    if (tasks.value) return true;
    return (
      readable(p) &&
      (section.value === "文献库" ||
        (section.value === "我的星标" ? star(p) : p.state === "reading"))
    );
  }),
);
const current = computed(() => {
  const list = source.value.filter((p) => p.state === "reading");
  const last = source.value.find((p) => p.version === pref.value.recent);
  return (
    last ||
    list[0] ||
    source.value.find((p) => p.state === "unread") ||
    source.value[0]
  );
});
const visible = computed(() => {
  const list = source.value.filter(
    (p) =>
      (!tab.value || p.state === tab.value) &&
      [p.filename, p.author, p.publication_year, brief(p)]
        .join(" ")
        .toLowerCase()
        .includes(q.value.trim().toLowerCase()),
  );
  if (sort.value === "年份降序")
    list.sort((a, b) => (b.publication_year || 0) - (a.publication_year || 0));
  if (sort.value === "标题顺序")
    list.sort((a, b) => a.filename.localeCompare(b.filename));
  return list;
});
function go(s = "文献库", f = "") {
  section.value = s;
  folder.value = f;
  tab.value = q.value = "";
  sidebar.value = false;
}
function save() {
  localStorage.setItem("sf-library:" + uid.value, JSON.stringify(pref.value));
}
function star(p: Paper) {
  return pref.value.stars.includes(p.version);
}
function toggle(list: string[], p: Paper) {
  const i = list.indexOf(p.version);
  if (i < 0) list.push(p.version);
  else list.splice(i, 1);
  save();
}
function show(s: string, p?: Paper) {
  sidebar.value = false;
  panel.value = s;
  confirmPassword.value = password.value = "";
  picked.value = p;
  error.value = name.value = "";

  dialog.value?.showModal();
}
function close() {
  dialog.value?.close();
  panel.value = "";
  confirmPassword.value = password.value = "";
  error.value = "";
  picked.value = undefined;
}
function add() {
  const f = name.value.trim();
  if (!f || Object.hasOwn(pref.value.folders, f)) {
    error.value = "请输入未使用的文件夹名称";
    return;
  }
  pref.value.folders = {
    ...pref.value.folders,
    [f]: picked.value ? [picked.value.version] : [],
  };
  save();
  close();
}
async function run(action: () => Promise<void>) {
  if (busy.value) return;
  busy.value = true;
  error.value = "";
  try {
    await action();
  } catch (e) {
    error.value = (e as Error).message;
  } finally {
    busy.value = false;
  }
}
async function login() {
  const register = panel.value === "注册";
  if (register && confirmPassword.value !== password.value)
    throw Error("两次输入的密码不一致");
  const { access_token } = await request(
    register ? "/auth/register" : "/auth/login",
    "",
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        username: account.value,
        password: password.value,
      }),
    },
  );
  await enter(access_token);
}
async function enter(access_token: string) {
  const profile = await request("/auth/me", access_token);
  const list = await shelf(access_token);
  pref.value = preferences(profile.id);
  uid.value = profile.id;
  summaries.value = JSON.parse(
    localStorage.getItem("sf-brief:" + profile.id) || "{}",
  );
  user.value = desktop ? "本机文库" : profile.username;
  ready.value = true;
  token.value = access_token;
  papers.value = list;
  close();
  go();
}
async function refresh() {
  if (token.value) papers.value = await shelf(token.value);
}
async function boot() {
  const { access_token } = await request("/desktop/session", "", {
    method: "POST",
    headers: { "X-ScholarFlow": "desktop" },
  });
  await enter(access_token);
}
function open(p: Paper) {
  if (!readable(p)) {
    show("文献详情", p);
    return;
  }
  pref.value.recent = p.version;
  save();
  if (p.note) show("示例阅读", p);
  else reading.value = p;
}
function rememberPaper(p: Paper) {
  pref.value.recent = p.version;
  save();
}
function key(e: KeyboardEvent) {
  if (dialog.value?.open || reading.value) return;
  if (e.key === "Escape") sidebar.value = false;
  if ((e.ctrlKey || e.metaKey) && e.key === "k") {
    e.preventDefault();
    search.value?.focus();
  }
}
onMounted(() => {
  window.addEventListener("keydown", key);
  if (desktop) run(boot);
  let polling = false;
  setInterval(async () => {
    if (
      !token.value ||
      busy.value ||
      polling ||
      reading.value ||
      document.hidden ||
      !papers.value.some((p) =>
        ["queued", "parsing", "unindexed"].includes(p.availability),
      )
    )
      return;
    const original = token.value;
    const snapshot = papers.value;
    polling = true;
    try {
      const list = await shelf(original);
      if (
        original === token.value &&
        snapshot === papers.value &&
        !reading.value
      )
        papers.value = list;
    } catch {
      error.value = "刷新任务失败，请检查本地服务后刷新页面";
    } finally {
      polling = false;
    }
  }, 5000);
});
</script>
<template>
  <div v-if="!ready" class="empty">
    <strong>ScholarFlow · 本机文库</strong
    >{{ busy ? "正在打开文库…" : "无法连接本机版服务，请启动本机 API 后重试。"
    }}<small>{{ error }}</small
    ><button v-if="!busy" class="primary" @click="run(boot)">重试连接</button>
  </div>
  <PaperReader
    v-else-if="reading"
    :initial="reading"
    :papers="papers"
    :token="token"
    :owner="uid"
    :folders="pref.folders"
    :return-chat="chat"
    @exit="
      reading = undefined;
      run(refresh);
    "
    @recent="rememberPaper"
    @brief="storeBrief"
  />
  <ResearchChat
    v-else-if="chat"
    :papers="papers"
    :initial="chatPaper"
    :token="token"
    :owner="uid"
    :folders="pref.folders"
    @exit="
      chat = false;
      chatPaper = undefined;
    "
    @cite="
      chatPaper = undefined;
      open($event);
    "
    @brief="storeBrief"
  />
  <template v-else>
    <div v-if="sidebar" class="shade" @click="sidebar = false"></div>
    <aside :class="{ reveal: sidebar }">
      <strong class="brand"
        ><svg width="32" height="34" viewBox="0 0 32 34">
          <path fill="#143f3b" d="M1 10 15 16 15 33 1 26Z" />
          <path fill="#138574" d="M17 16 31 9 31 26 17 33Z" />
          <path fill="#f7a452" d="M2 6 16 0 30 6 16 13Z" /></svg
        >ScholarFlow</strong
      >
      <nav>
        <button
          v-for="[s, icon] in nav"
          :class="{ active: s === section && !folder }"
          @click="
            go(s);
            if (s === '处理任务') run(refresh);
          "
        >
          <component :is="icon" />{{ s }}
        </button>
        <button @click="research()">
          <MessagesSquare />AI 研究 <small v-if="!user">体验</small>
        </button>
      </nav>
      <div class="cap">
        文件夹<button title="新建文件夹" @click="show('新建文件夹')">
          <Plus />
        </button>
      </div>
      <nav>
        <button
          v-for="(ids, f, i) in pref.folders"
          :class="{ active: f === folder }"
          @click="go('文献库', String(f))"
        >
          <Folder :style="{ color: colors[i % 5] }" /><span>{{ f }}</span
          ><small>{{
            papers.filter((p) => ids.includes(p.version)).length
          }}</small>
        </button>
      </nav>
      <div class="bottom">
        <button v-if="desktop" class="local-label" @click="showSettings">
          <LibraryBig /><span>本机文库<small>设置与用量</small></span>
        </button>
        <button
          v-else
          :disabled="busy"
          @click="user ? show('退出登录') : show('登录')"
        >
          <b>{{ user ? user[0].toUpperCase() : "S" }}</b><span
            >{{ user || "示例工作区"
            }}<small>{{ user ? "退出登录" : "登录个人账户" }}</small></span
          ><LogOut v-if="user" /><LogIn v-else />
        </button>
      </div>
    </aside>
    <main>
      <header>
        <button class="mobile" aria-label="菜单" @click="sidebar = true">
          <Menu />
        </button>
        <label class="search"
          ><Search /><input
            ref="search"
            v-model="q"
            placeholder="搜索文献…"
            aria-label="搜索文献"
          /><button v-if="q" aria-label="清空搜索" @click="q = ''"><X /></button
          ><kbd v-else>Ctrl K</kbd></label
        >
        <button v-if="user" title="刷新" :disabled="busy" @click="run(refresh)">
          <RefreshCw />
        </button>
        <button v-else class="login" @click="show('登录')">登录 / 注册</button>
        <button
          class="primary"
          :disabled="busy"
          @click="show(user ? '上传论文' : '登录')"
        >
          <Plus />上传论文
        </button>
      </header>
      <section>
        <p v-if="error && !dialog?.open" role="alert">{{ error }}</p>
        <h1>
          {{ folder || section }}<sup>{{ source.length }}</sup
          ><small v-if="!user" class="demo">示例工作区</small>
        </h1>
        <button
          v-if="current && !tasks && !q && !folder && section === '文献库'"
          class="hero"
          @click="open(current)"
        >
          <Wave />
          <div class="intro">
            <b
              ><BookOpen />{{
                { read: "重温已读", reading: "继续阅读", unread: "开始阅读" }[
                  current.state
                ]
              }}</b
            >
            <h2>{{ current.filename }}</h2>
            <div class="meta">
              {{ current.author || "PDF" }} ·
              {{ current.publication_year || "年份未知" }}
            </div>
            <div class="progress">
              <i
                ><em
                  :style="{
                    width:
                      Math.min(
                        100,
                        ((current.state === 'read'
                          ? current.page_count || 1
                          : current.page || 0) /
                          (current.page_count || 1)) *
                          100,
                      ) + '%',
                  }" /></i
              >{{
                current.state === "read"
                  ? "已读完 · 共 " + current.page_count + " 页"
                  : current.state === "unread"
                    ? "未读 · 共 " + current.page_count + " 页"
                    : "第 " +
                      (current.page || 1) +
                      " / " +
                      current.page_count +
                      " 页"
              }}
            </div>
          </div>
          <span class="arrow"><ArrowRight /></span>
        </button>
        <button
          v-else-if="
            !source.length && !tasks && !q && !folder && section === '文献库'
          "
          class="hero"
          @click="show('上传论文')"
        >
          <Wave />
          <div class="intro">
            <b><BookOpen />个人文献库</b>
            <h2>从第一篇论文开始</h2>
            <div class="meta">导入 PDF 后，在这里继续阅读</div>
          </div>
          <span class="arrow"><Plus /></span>
        </button>
        <div class="tools">
          <template v-if="!tasks && section !== '正在阅读'"
            ><button
              v-for="s in ['', 'unread', 'reading', 'read']"
              :class="{ chosen: s === tab }"
              @click="tab = s"
            >
              {{ labels[s] || "全部" }}
            </button></template
          >
          <strong v-else>{{ tasks ? "导入状态" : "在读文献" }}</strong>
          <label title="排序"
            ><ArrowUpDown /><span>{{ sort }}</span
            ><select v-model="sort" aria-label="排序">
              <option>默认顺序</option>
              <option>年份降序</option>
              <option>标题顺序</option>
            </select></label
          >
          <div class="switch">
            <button title="列表" :class="{ on: !grid }" @click="grid = false">
              <List /></button
            ><button title="网格" :class="{ on: grid }" @click="grid = true">
              <LayoutGrid />
            </button>
          </div>
        </div>
        <div :class="{ grid }">
          <article v-for="p in visible" :key="p.version">
            <button class="paper" @click="open(p)">
              <svg
                class="cover"
                viewBox="0 0 48 60"
                :style="{ color: colors[p.version.charCodeAt(0) % 5] }"
              >
                <rect width="48" height="60" fill="currentColor" opacity=".2" />
                <g stroke="currentColor" stroke-width=".85" fill="none">
                  <ellipse
                    v-for="i in 19"
                    cx="24"
                    cy="30"
                    :rx="8 + (p.version.charCodeAt(0) % 6)"
                    ry="23"
                    :transform="
                      'rotate(' +
                      i * (3 + (p.version.charCodeAt(0) % 9)) +
                      ',24,30) translate(' +
                      (i - 10) * 0.64 +
                      ',0)'
                    "
                  />
                </g>
              </svg>
              <div>
                <strong>{{ p.filename }}</strong><small
                  >{{ p.author || "PDF" }}　·　{{
                    p.publication_year || "年份未知"
                  }}　·　{{ p.page_count || "—" }} 页</small
                ><span v-if="brief(p)" class="brief">{{ brief(p) }}</span>
              </div>
            </button>
            <span
              class="status"
              :class="[tasks ? p.availability : p.state, { task: tasks }]"
              ><i />{{
                tasks
                  ? { indexed: "已索引", unindexed: "待索引" }[
                      p.availability
                    ] ||
                    labels[p.availability] ||
                    p.availability
                  : labels[p.state]
              }}</span
            >
            <div
              v-if="
                tasks &&
                [
                  'queued',
                  'parsing',
                  'parse_failed',
                  'parse_cancelled',
                ].includes(p.availability) &&
                p.page_count
              "
              class="parse-progress"
            >
              <progress
                :value="p.parsed_pages || 0"
                :max="p.page_count"
                :aria-label="'解析进度 ' + p.filename"
              />
              <small>{{ p.parsed_pages || 0 }} / {{ p.page_count }} 页</small>
            </div>
            <button
              v-if="!tasks && p.availability === 'indexed'"
              class="insight"
              :title="brief(p) ? '查看要点与问答' : '生成要点与问答'"
              @click="research(p)"
            >
              <MessagesSquare /><span>{{
                brief(p) ? "问答" : "提炼要点"
              }}</span>
            </button>
            <button
              :title="star(p) ? '取消星标' : '添加星标'"
              @click="toggle(pref.stars, p)"
            >
              <Star :class="{ gold: star(p) }" />
            </button>
            <button title="文献详情" @click="show('文献详情', p)">
              <Ellipsis />
            </button>
          </article>
        </div>
        <div v-if="!visible.length" class="empty">
          <FileText />{{
            busy ? "加载中…" : q || tab ? "没有匹配的文献" : "这里还没有文献"
          }}<button v-if="q || tab" @click="q = tab = ''">清除筛选</button>
        </div>
      </section>
    </main>
  </template>
  <dialog
    :class="{ auth, studio: panel === 'AI 研究' || panel === '上传论文' }"
    ref="dialog"
    @cancel="busy ? $event.preventDefault() : close()"
  >
    <div v-if="auth" class="authArt">
      <Wave /><strong>ScholarFlow</strong>
      <h2>你的研究文库</h2>
      <p>阅读论文，整理发现，回到证据。</p>
    </div>
    <div class="heading">
      {{ panel
      }}<button aria-label="关闭" :disabled="busy" @click="close"><X /></button>
    </div>
    <template v-if="panel === '设置' && settings">
      <h3>API 设置</h3>
      <form @submit.prevent="run(saveSettings)">
        <label
          >API 地址<input v-model.trim="settings.base_url" type="url" required
        /></label>
        <label
          >模型<input v-model.trim="settings.model" required maxlength="128"
        /></label>
        <label
          >API Key<input
            v-model="apiSecret"
            type="password"
            autocomplete="new-password"
            :placeholder="
              settings.configured ? '已配置，留空保留' : '输入密钥'
            "
        /></label>
        <small>更换 HTTPS 地址时需要填写对应密钥。</small>
        <button class="primary" :disabled="busy">保存设置</button>
        <p v-if="savedSettings" role="status">
          已保存，新请求使用更新后的配置。
        </p>
      </form>
      <h3>
        文库 Token 用量 ·
        {{
          Object.values(settings.usage)
            .reduce((a, b) => a + b, 0)
            .toLocaleString()
        }}
      </h3>
      <ul class="usage">
        <li
          v-for="[id, label] in [
            ['research', 'AI 研究'],
            ['chat', '论文问答'],
            ['compare', '跨篇比较'],
            ['translation', '翻译'],
          ]"
          :key="id"
        >
          <span>{{ label }}</span><strong>{{
            (settings.usage[id] || 0).toLocaleString()
          }}</strong>
        </li>
      </ul>
      <small
        >统计当前文库已保存且有用量记录的结果。费用以 API
        服务商账单为准。</small
      >
    </template>
    <form v-if="auth" @submit.prevent="run(login)">
      <p>
        {{
          panel === "注册"
            ? "创建独立文库，已注册的用户可直接登录。"
            : "登录后可上传论文、同步进度并使用 AI 研究。"
        }}
      </p>
      <span v-if="panel === '注册'"
        >用户名 3–32 位，支持中文、字母、数字、下划线和短横线。密码至少 10
        位。</span
      >
      <input
        required
        v-model.trim="account"
        autocomplete="username"
        placeholder="用户名"
      />
      <input
        required
        type="password"
        v-model="password"
        :autocomplete="panel === '注册' ? 'new-password' : 'current-password'"
        :minlength="panel === '注册' ? 10 : 1"
        maxlength="256"
        placeholder="密码"
      />
      <input
        v-if="panel === '注册'"
        type="password"
        required
        v-model="confirmPassword"
        autocomplete="new-password"
        placeholder="再次输入密码"
      />
      <button class="primary" :disabled="busy">
        {{
          busy ? "请稍候…" : panel === "注册" ? "注册并登录" : "登录个人账户"
        }}
      </button>
      <button
        type="button"
        :disabled="busy"
        @click="show(panel === '注册' ? '登录' : '注册')"
      >
        {{ panel === "注册" ? "已有账号，返回登录" : "没有账号？立即注册" }}
      </button>
      <button
        type="button"
        :disabled="busy"
        @click="
          close();
          research();
        "
      >
        免登录体验 AI 示例
      </button>
    </form>
    <template v-if="panel === '退出登录'"
      ><p>退出后将返回示例工作区。</p>
      <button
        class="solid"
        @click="
          token = '';
          uid = user = '';
          pref = preferences('');
          papers = samples;
          summaries = {};
          close();
          go();
        "
      >
        确认退出
      </button></template
    >
    <UploadQueue
      v-if="panel === '上传论文'"
      :token="token"
      :busy="busy"
      @busy="busy = $event"
      @done="run(refresh)"
      @tasks="
        close();
        go('处理任务');
        run(refresh);
      "
    />
    <form v-if="panel === '新建文件夹'" @submit.prevent="add">
      <input
        required
        maxlength="40"
        v-model="name"
        placeholder="文件夹名称"
      /><button class="primary">创建{{ picked ? "并加入" : "" }}</button>
    </form>
    <template v-if="panel !== 'AI 研究' && picked && panel !== '新建文件夹'">
      <h3>{{ picked.filename }}</h3>
      <template v-if="panel === '示例阅读'"
        ><p>{{ picked.author }} · {{ picked.publication_year }}</p>
        <p>{{ picked.note }}</p>
        <p>以上为示例导读。登录后可阅读自己上传的论文。</p>
        <button
          v-if="picked.state !== 'read'"
          class="solid"
          @click="
            toggle(pref.read, picked);
            close();
          "
        >
          标为已读
        </button></template
      >
      <template v-else>
        <button
          v-if="readable(picked)"
          class="solid"
          @click="
            open(picked);
            if (!picked?.note) close();
          "
        >
          <BookOpen />{{ user ? "阅读与研究" : "查看导读" }}
        </button>
        <p v-else>{{ labels[picked.availability] }}</p>
        <p>文件夹 · 仅保存在本浏览器</p>
        <button
          class="choice"
          v-for="(ids, f) in pref.folders"
          @click="toggle(ids, picked)"
        >
          <Folder />{{ f }}<Check v-if="ids.includes(picked.version)" />
        </button>
        <button @click="panel = '新建文件夹'">
          <Plus />新建文件夹
        </button></template
      >
    </template>
    <p role="alert" v-if="error">{{ error }}</p>
  </dialog>
</template>
