export type Paper = {
  version: string;
  doc_id?: string;
  points?: string[];
  filename: string;
  publication_year: number | null;
  state: "read" | "reading" | "unread";
  page: number | null;
  parsed_pages?: number;
  page_count: number | null;
  paragraph: number | null;
  availability: string;
  author?: string;
  note?: string;
};
export type Prefs = {
  stars: string[];
  folders: Record<string, string[]>;
  recent: string;
  read: string[];
};
export const labels: Record<string, string> = {
  reading: "在读",
  read: "已读",
  unread: "未读",
  queued: "排队中",
  parsing: "解析中",
  parse_failed: "解析失败",
  parse_cancelled: "已取消",
};
export const readable = (p: Paper) =>
  ["indexed", "unindexed"].includes(p.availability);
export const samples: Paper[] = [
  [
    "Attention Is All You Need",
    "Ashish Vaswani et al.",
    2017,
    6,
    15,
    "Transformer 使用自注意力建模序列中不同位置的关系。阅读时可以对照多头注意力与位置编码的作用。",
  ],
  [
    "Retrieval-Augmented Generation for Knowledge-Intensive NLP Tasks",
    "Patrick Lewis et al.",
    2020,
    0,
    19,
    "这篇工作将检索到的文档与生成模型结合，用来回答需要外部知识的问题。",
  ],
  [
    "Deep Residual Learning for Image Recognition",
    "Kaiming He et al.",
    2016,
    12,
    12,
    "残差连接让网络学习输入与目标映射之间的差值。",
  ],
  [
    "BERT: Pre-training of Deep Bidirectional Transformers for Language Understanding",
    "Jacob Devlin et al.",
    2019,
    4,
    16,
    "通过掩码语言模型任务，BERT 利用左右两侧的语境学习表示。",
  ],
  [
    "Denoising Diffusion Probabilistic Models",
    "Jonathan Ho et al.",
    2020,
    0,
    25,
    "扩散模型学习逆转逐步添加噪声的过程。",
  ],
  [
    "Language Models are Few-Shot Learners",
    "Tom B. Brown et al.",
    2020,
    0,
    75,
    "论文通过在提示中加入示例来研究语言模型的少样本学习表现。",
  ],
  [
    "An Image is Worth 16x16 Words: Transformers for Image Recognition at Scale",
    "Alexey Dosovitskiy et al.",
    2021,
    0,
    22,
    "将图像切分成小块，就可以用 Transformer 处理图像序列。",
  ],
].map(([name, author, year, page, count, note], i) => ({
  version: String(i),
  filename: String(name),
  author: String(author),
  publication_year: Number(year),
  page: Number(page),
  page_count: Number(count),
  note: String(note),
  points: [
    ["自注意力建模序列依赖", "多头并行捕捉不同关系", "位置编码保留顺序"],
    ["结合检索与生成", "从外部文档获取知识"],
    ["学习残差映射", "跳跃连接保留输入"],
    ["双向上下文编码", "掩码语言模型预训练"],
    ["逐步添加噪声", "学习逆向去噪"],
    ["提示中提供示例", "评估少样本学习"],
    ["图像切分为小块", "按序列输入 Transformer"],
  ][i],
  paragraph: 1,
  availability: "indexed",
  state: page === count ? "read" : page ? "reading" : "unread",
}));
export function preferences(id: string): Prefs {
  const saved = localStorage.getItem("sf-library:" + id);
  if (saved) return JSON.parse(saved);
  return {
    stars: id ? [] : ["0", "3"],
    recent: "",
    read: [],
    folders: id
      ? {}
      : {
          自然语言处理: ["0", "1", "3", "5"],
          计算机视觉: ["2", "4", "6"],
          检索与生成: ["1"],
        },
  };
}
export async function request(
  path: string,
  token = "",
  options: RequestInit = {},
) {
  const r = await fetch("/api/v1" + path, {
    ...options,
    headers: {
      ...options.headers,
      ...(token ? { Authorization: "Bearer " + token } : {}),
    },
  });
  if (!r.ok && path === "/documents") {
    const { code } = await r.json().catch(() => ({}));
    const issues: Record<string, string> = {
      too_many_pages: "超过 300 页",
      too_large: "超过 50 MiB",
      invalid_pdf: "无效 PDF",
      unreadable_pdf: "无法读取 PDF",
      encrypted_pdf: "请先解除 PDF 加密",
      invalid_filename: "文件名无效",
      pdf_check_timeout: "文件检查超时",
      storage_unavailable: "存储不可用",
    };
    if (issues[code]) throw Error(issues[code]);
  }
  if (r.status === 422 && path === "/desktop/settings")
    throw Error("请输入有效的 HTTPS 地址和模型名称。更换地址时需填写密钥。");
  if (!r.ok && path === "/auth/register")
    throw Error(
      (
        {
          403: "当前服务未开放注册",
          409: "用户名已存在，请登录或更换用户名",
          422: "请检查用户名和密码格式",
        } as Record<number, string>
      )[r.status] || "注册失败，请检查服务",
    );
  if (!r.ok)
    throw Error(
      r.status === 401
        ? token
          ? import.meta.env.VITE_WORKSPACE === "accounts"
            ? "登录已过期，请重新登录"
            : "服务已重启，请刷新页面"
          : "用户名或密码错误"
        : "请求失败（" + r.status + "），请检查服务或文件",
    );
  return r.json();
}
export async function shelf(token: string) {
  const list: Paper[] = [];
  for (;;) {
    const { items } = await request(
      "/shelf?include_unavailable=true&selection=all&limit=100&offset=" +
        list.length,
      token,
    );
    list.push(...items);
    if (items.length < 100) return list;
  }
}
