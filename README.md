# RefCheck-GB7714

**Local-first GB/T 7714-2025 / 2015 reference linter, in-text citation cross-checker, and zero-cost CrossRef/OpenAlex metadata verifier.**

**纯本地运行的学位论文与期刊参考文献 GB/T 7714-2025 / 2015 双标准体检、正文引用核对与真伪校验引擎（论文原文绝不上传云端）。**

---

## 为什么做这个工具？

国家标准 **GB/T 7714-2025** 已于 **2026 年 7 月 1 日**正式实施，全面替代沿用 10 年的 2015 版（例如西文作者姓氏由全大写 `EINSTEIN A` 改为首字母大写 `Einstein A`、新增预印本 `[PP]` 与数据集 `[DS/OL]`、强化电子资源 DOI/PID 要求等）。

现有文献管理工具大多只负责生成，缺乏针对 Word `.docx` 成稿的**本地一键体检 + 2015/2025 互转 + AI 幻觉/错位引文核验**能力。`refcheck-gb7714` 完全在本地解析您的文稿，零服务器上传，开箱可跑自动化回归检查。

## 核心功能

- **多格式本地解析**：直接解析 Word `.docx`（自动定位「参考文献」章节并保留段落位置）、BibTeX `.bib` 与纯文本列表。
- **GB/T 7714-2015 / 2025 双标准校验（18+ 项高频盲审规则）**：
  - 2025 新国标西文作者姓氏首字母大写（兼容 `LeCun`、`McFarland` 等特殊复姓与汉语拼音姓氏）；
  - 欧美作者缩写名多余句点（`Einstein A.` → `Einstein A`）；
  - 中英文 `等` 与 `et al.` 语种错配、拼写错误（`et. al.`）及超 3 人未截断检测；
  - `[J]` 缺年份/卷期/页码、`[C]` 缺 `//` 析出符号、`[M]/[D]` 缺出版地、`[*/OL]` / `[PP]` 缺 DOI/URL；
  - 全半角标点混用、非标准页码连接符（`–`/`—`/`~`）、全角编号 `【1】`、缺结尾句点与多余空格。
- **正文 `[1]` / `[3-5]` 交叉核验**：检测重复编号、跳号/断号、正文引了文末没有（悬空引用）、文末有但正文没引（未引用文献）及顺序编码倒序问题。
- **零成本三级异步真伪核验（防 AI 幻觉引文）**：
  1. CrossRef 免费礼貌池（DOI 精确查 + 题名模糊检索）；
  2. OpenAlex 永久免费单条 DOI 实体查询（`$0`）；
  3. 可选个人免费 Key（BYOK）扩展检索 + 本地 SQLite 缓存，开发者与用户均零 API 账单。

## 快速上手（开发者 CLI 开源版）

```bash
pip install -e ".[dev]"

# 1. 仅本地离线格式体检（GB/T 7714-2025），导出 Markdown 报告
refcheck check examples/sample_dirty_refs.txt --std 2025 --report report.md

# 2. 检测 Word 学位论文（含正文 [1-3] 交叉核对）并开启 CrossRef/OpenAlex 真伪核验
refcheck check thesis.docx --std 2025 --verify --report audit_report.md

# 3. 2015 与 2025 标准一键文本转换
refcheck convert examples/sample_dirty_refs.txt --to 2025 --out fixed_2025.txt

# 4. 运行自动化测试套件
pytest -v
```

## 开源社区版 vs 桌面专业版（RefCheck-Studio）对比

| 功能特性 | `refcheck-gb7714`（MIT 开源 CLI） | `RefCheck-Studio`（免配置桌面打包版） |
|---|---|---|
| 本地解析 `.docx` / `.bib` / `.txt` 与正文 `[n]` 核对 | 支持 | 支持 |
| GB/T 7714-2015 / 2025 双标准校验与报告导出 | 支持 | 支持 |
| CrossRef / OpenAlex 零成本真伪核验与缓存 | 支持（CLI） | 支持（可视化逐条比对与缺漏字段一键回填） |
| 免配 Python 环境 Windows 安装包（拖拽即用 GUI） | 需自行配环境 | **支持（双击安装，纯本地零上传）** |
| **Word 原位非破坏性批注高亮与一键自动修复写回** | 仅输出文本建议 | **支持（自动另存新文件不覆写原稿，完整保留公式与分节符）** |
| **20+ 重点高校（哈工大/清北/华五等）细则预设包** | 基础国标 JSON | **支持（持续随毕业季更新）** |

> **获取免配置桌面版 / 支持作者开发**：爱发电创作者主页（猪肉脯） [https://ifdian.net/a/eatrf](https://ifdian.net/a/eatrf)

## 目录结构

```text
refcheck-gb7714/
├── src/refcheck_core/
│   ├── models.py          # 强类型数据模型与规则配置
│   ├── parsers.py         # .docx / .bib / .txt 与正文 [n] 解析器
│   ├── rules_gb7714.py    # GB/T 7714-2015/2025 双标准规则与转换器
│   ├── verifier.py        # 3 级异步元数据核验与 SQLite 缓存
│   ├── reporter.py        # Markdown / JSON 体检报告生成器
│   └── cli.py             # `refcheck` 命令行入口
├── rules/                 # 2015 & 2025 标准基础配置
├── examples/              # 含常见盲审雷区的演示样本
└── tests/                 # 100+ 真实脏数据边界用例 pytest 套件
```

## 开源协议

本项目核心库与 CLI 基于 [MIT License](LICENSE) 开源。
