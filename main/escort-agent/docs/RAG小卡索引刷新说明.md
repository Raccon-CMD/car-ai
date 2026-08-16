# RAG 小卡索引刷新说明

日期：2026-06-18  
适用范围：应急知识库本地小卡索引 `data/disposal_cards.json`

## 1. 目标

本地小卡索引用于：

- UN 号本地优先检索。
- ASR 裸数字转 UN 号。
- 应急 RAG 上下文构建。
- 远程知识库不可用时降级。

## 2. 输入文件

当前来源：

```text
/Users/hwagent/Downloads/系统小卡20250701.xlsx
```

后续刷新时，应由业务方提供新的 Excel 文件。构建脚本会自动记录：

- 文件名。
- 文件路径。
- sheet 名称。
- 生成时间。
- 记录数量。
- 文件 SHA256 hash。

## 3. 生成命令

```bash
cd /Users/hwagent/Desktop/car-ai/main/escort-agent
.venv/bin/python scripts/build_disposal_cards_index.py /path/to/系统小卡.xlsx
```

默认输出：

```text
data/disposal_cards.json
```

## 4. 刷新后验证

运行单元测试：

```bash
.venv/bin/python -m unittest discover -s tests -v
```

手工验证：

```bash
curl -s \
  -H "Content-Type: application/json" \
  -X POST http://127.0.0.1:8010/knowledge/query \
  -d '{"query":"1203泄漏怎么办"}'
```

预期：

- 能识别 `1203` 为 UN 号。
- 返回应急知识库答案。
- 未知数字不得误判为 UN 号。

## 5. RAG 字段

本地索引中优先用于 RAG 的字段：

```text
unNumber
uniqueCode
productName
productChineseName
chineseName
englishName
casNo
casCodes
cargoType
dangerClass
packagingCategory
generalDescription
publicSafety
evacuationIsolation
protectiveEquipment
personEmergencyMeasures
leakageEmergencyMeasures
fireEmergencyMeasures
emergencyResponseFire
spillOrLeak
leakOnDeck
leakBelowDeck
firstAid
```

## 6. 禁止事项

- 禁止手工编辑 `data/disposal_cards.json` 中的处置内容。
- 禁止在小卡内容缺失时让 LLM 编造应急方案。
- 禁止把无关业务敏感数据混入小卡索引。

## 7. 索引 metadata

`disposal_cards.json` 顶层包含兼容字段和 `metadata`。当前结构：

```json
{
  "version": 2,
  "metadata": {
    "source_file": "系统小卡20250701.xlsx",
    "source_path": "/Users/hwagent/Downloads/系统小卡20250701.xlsx",
    "source_sheet": "Result 1",
    "generated_at": "2026-06-18T02:25:36.090214+00:00",
    "record_count": 2300,
    "source_sha256": "..."
  },
  "sourceFile": "系统小卡20250701.xlsx",
  "sourceSheet": "Result 1",
  "generatedAt": "2026-06-18T02:25:36.090214+00:00",
  "count": 2300,
  "sourceSha256": "...",
  "records": []
}
```

字段说明：

| 字段 | 说明 |
|---|---|
| metadata.source_file | 来源 Excel 文件名 |
| metadata.source_path | 构建时使用的来源路径 |
| metadata.source_sheet | 读取的 sheet |
| metadata.generated_at | 构建时间，UTC ISO 8601 |
| metadata.record_count | 去重后的 UN 记录数 |
| metadata.source_sha256 | 来源 Excel 的 SHA256 |

兼容字段 `sourceFile`、`sourceSheet`、`generatedAt`、`count`、`sourceSha256` 保留给旧脚本或人工排查使用。
