# Escort Agent RAG 评测集说明

日期：2026-06-18  
适用范围：应急知识库 RAG、UN 裸数字 transform、本地小卡检索、LLM fallback

## 1. 目标

RAG 评测集用于防止应急问答在后续迭代中发生以下回退：

- 已知 UN 号不能命中本地小卡。
- ASR 只识别出 `1203` 这类裸数字时不能转成已知 UN。
- 未知数字被误判成 UN。
- 泄漏、火灾等事件类型抽取错误。
- 知识库无结果或模型未配置时编造处置建议。

## 2. 评测数据

评测数据文件：

```text
tests/fixtures/rag_eval_cases.json
```

当前用例：

| case id | 覆盖点 |
|---|---|
| `un1203_leak_local_card` | `UN1203 泄漏` 命中本地小卡，答案和 RAG context 包含泄漏处置字段 |
| `un1203_fire_local_card` | `UN1203 着火` 命中本地小卡，答案和 RAG context 包含火灾处置字段 |
| `bare_number_transform_known_un` | 裸数字 `1203` 转为 `UN1203`，命中本地小卡 |
| `spoken_digits_transform_known_un` | 中文数字 `一二零三` 转为 `UN1203`，命中本地小卡 |
| `unknown_number_not_un` | 未知数字 `9999` 不得误判为 UN 号 |
| `empty_knowledge_no_fabrication` | 知识库空结果时不得编造，必须提示联系调度 |
| `llm_fallback_unconfigured` | 非应急普通问题在模型未配置时返回明确降级文案 |

## 3. 自动化测试

测试类：

```text
RAGEvaluationTest
```

运行命令：

```bash
cd main/escort-agent
.venv/bin/python -m unittest tests.test_core.RAGEvaluationTest -v
```

全量回归：

```bash
.venv/bin/python -m unittest tests.test_core -v
```

## 4. 评测规则

- 评测用例必须使用真实本地小卡索引 `data/disposal_cards.json`。
- 对已知 UN，本地小卡应优先于远程知识库。
- 对未知裸数字，不允许自动补 `UN` 前缀。
- `answer_contains` 和 `context_contains` 只检查知识库已返回的事实字段，不要求模型生成固定措辞。
- LLM 未配置或不可用时必须返回降级文案，不得编造处置方案。

## 5. 扩展要求

新增应急场景时，应优先增加 fixture 用例，再补业务实现。建议后续补充：

- CAS 查询。
- SDS 查询。
- ERG 查询。
- 急救场景。
- 远程知识库失败和超时降级。
