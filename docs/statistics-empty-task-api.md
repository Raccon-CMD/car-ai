# 任务统计与空车统计接口文档

## 通用约定

- 接口根路径为 `/apis`；具体路径由包名和类名组成，类名大小写敏感。例如 `TaskStatistics` 的完整路径为 `/apis/statistics/TaskStatistics`。
- 所有普通接口的成功响应均为 `{ "code": 200, "msg": "success", "data": ... }`。下文的返回字段均指 `data` 内容。
- `POST` 接口可使用 `application/json` 请求体；`GET` 接口使用 query 参数。时间参数格式为 `yyyy-MM-dd HH:mm:ss`。
- 分页接口的统一返回结构：`pageNum`、`pageSize`、`currentSize`、`totalItems`、`totalPages`、`dataList`。
- 除明确标注“必填”的字段外，参数均为可选；字符串长度上限为 32（`columSort` 为 1024）。

分页结构示例：

```json
{
  "pageNum": 1,
  "pageSize": 10,
  "currentSize": 1,
  "totalItems": 1,
  "totalPages": 1,
  "dataList": []
}
```

## 一、任务统计（statistics）

### 1. 任务统计明细

`POST /apis/statistics/TaskStatistics`

按任务维度分页查询。计划相关筛选（出发地、目的地、提单、船名、码头、船次、船名代码）会先筛选计划；没有匹配计划时返回空分页。默认按 `beginTime` 倒序。

请求参数：使用下方“任务统计通用筛选参数”，并支持 `taskState`、`arriveTimeStart`、`arriveTimeEnd`、`columSort`、分页参数。

返回：分页 `TaskStatisticsVO`。主要字段如下：

| 字段 | 说明 |
| --- | --- |
| `taskCode` / `dispatchCode` / `carStateCode` | 任务、派车单、签到记录编号 |
| `driverName` / `driverJobNumber` / `carNumber` / `carInnerNo` / `trailerInnerNo` | 人员与车辆信息 |
| `businessType` / `businessTypeName` / `businessNumber` | 业务类型及业务编号 |
| `departureGateName` / `destinationGateName` | 出发地、目的地名称 |
| `boxNos` / `boxSizes` / `boxPiles` | 逗号分隔的箱号、箱尺、箱型原始值 |
| `boxNo` / `boxSize` / `boxPile` | 对应原始值拆分后的数组 |
| `boxWeights` / `imdgCodes` / `unCodes` / `boxTemperatures` | 箱重、危类、UN 号、温度 |
| `boxWeight` / `imdgCode` / `unCode` / `boxTemperature` | 对应原始值拆分后的数组 |
| `taskState` / `stateName` | 任务状态及展示名称 |
| `beginTime` / `completeTime` / `createDatetime` | 开始、完成、创建时间 |
| `blno` / `shipChineseName` / `shipEnglishName` / `portCode` / `vesselVoyage` | 计划与船期信息 |
| `isEmergency` / `isUphill` / `isScalage` / `isCheck` / `isMerge` / `isTz` | 抢险、登高、过磅、验车、拼车、套作标识 |
| `cancelReason` / `cancelUser` / `cancelTime` | 中途取消信息 |

### 2. 工作量统计明细

`POST /apis/statistics/TaskStatisticsWork`

除 `arriveTimeStart`、`arriveTimeEnd` 外，筛选与返回字段同“任务统计明细”；数据源为工作量统计查询，默认按 `taskCode` 倒序。计划筛选无数据时返回空分页。

### 3. 任务数字统计

`POST /apis/statistics/TaskStatisticsCount`

使用“任务统计通用筛选参数”（含 `taskState`，不含分页与排序）。计划相关筛选没有匹配数据时返回零值对象。

返回 `TaskStatisticsResultVo`：

| 字段 | 说明 |
| --- | --- |
| `workingTaskCount` / `completeTaskCount` / `waitingTaskCount` / `lapseTaskCount` | 作业中、已完成、待办、取消任务数 |
| `workingCarCount` / `waitingCarCount` / `freeCarCount` / `errorCarCount` | 作业、待接、空闲、异常车辆数 |
| `sumBoxCount` / `completeBoxCount` / `waitBoxCount` / `errorBoxCount` | 总、完成、待完成、破损箱数 |
| `boxCountList` | 按箱尺统计的数组，元素为 `{ "boxSize": 20, "count": 12 }` |

> 当前实现仅显式填充 `boxCountList`；其余数字字段保留对象默认值，使用时请以实际返回为准。

### 4. 已完成任务分组统计

`POST /apis/statistics/TaskStatisticsByExample`

仅统计已完成任务（服务端强制 `taskState = "3"`）。`groupType` 必填：`driverJobNumber`（司机）、`carInnerNo`（主车）、`businessType`（业务类型）、`boxPiles`（箱型）。支持“任务统计通用筛选参数”、`personWorkType`、`columSort` 和分页参数。

返回分页对象；`dataList` 的字段随分组类型变化：

| `groupType` | 返回项类型 | `showName` 含义 | 其他字段 |
| --- | --- | --- | --- |
| `driverJobNumber` | `TaskStatisticsDriverJobNumberVO` | 司机 | `searchName`、`sumBoxCount`、`boxSize20`、`boxSize40`、`waiGangPortTues`、`yangShanPortTues`、`transferTruckTues`、`h986InspectionTues`、`generalCargoTues`、`outboundShippingTues` |
| `carInnerNo` | `TaskStatisticsCarInnerNoVO` | 主车 | `searchName`、`sumBoxCount`、`boxSize20`、`boxSize40` |
| `businessType` | `TaskStatisticsBusinessTypeVO` | 业务类型名称 | `searchName`、`sumBoxCount`、`boxSize20`、`boxSize40` |
| `boxPiles` | `TaskStatisticsBoxPilesVO` | 箱型 | `searchName`、`sumBoxCount`、`boxSize20`、`boxSize40` |

### 5. 已完成任务统计导出

`GET /apis/statistics/TaskStatisticsByExampleOut`

使用“任务统计通用筛选参数”和 `personWorkType`、`pageNum`、`rowLength`。服务端强制只导出已完成任务；计划筛选无数据时返回“暂无数据”。

响应为 Excel 附件 `data.xlsx`，包含 7 个工作表：`自然箱量`、`司机`、`主车`、`业务类型`、`箱型`、`明细`、`单双拖统计`。其中单/双拖统计的 `singleBoxCount`、`doubleBoxCount` 按当前导出明细中每个任务的箱记录数计算。

### 6. 港区作业统计

`GET /apis/statistics/PortStatistics`

| 参数 | 类型 | 默认值 | 说明 |
| --- | --- | --- | --- |
| `startTime` / `endTime` | DateTime | 无 | 按任务创建时间筛选 |
| `pageNum` / `rowLength` | Integer | `1` / `10` | 分页参数 |

只统计已完成、业务类型为 `3` 的任务；无数据时返回“暂无数据”。此接口直接返回 MyBatis 分页对象（常见字段为 `records`、`total`、`size`、`current`、`pages`），不是通用分页结构。

`records` 元素字段：`destinationGateCode`、`destinationGateName`、`taskNumber`、`cargoNumber`、`avgTime`（分钟）、`maxTime`（分钟）、`maxTimeTask`（最长耗时的任务编号）、`totalTime`（分钟）。耗时取同一任务两条节点记录的时间差；节点不足两条的任务不参与耗时计算。

### 7. 签到统计

`GET /apis/statistics/SignStatisticsCount`

| 参数 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- |
| `startTime` | DateTime | 是 | 开始时间 |
| `endTime` | DateTime | 是 | 结束时间 |
| `personWorkType` | Integer | 否 | 班次：`1` 日班，`2` 夜班 |

返回 `List<SignStatisticsCountVO>`，元素字段为：`truckTeam`（车队）、`sumCount`（总数）、`noCount`、`yesCount`。源代码未进一步定义后两项的业务口径。

### 任务统计通用筛选参数

下表适用于任务明细、工作量统计、数字统计、分组统计与导出；各接口以所在章节的说明为准。

| 参数 | 说明 |
| --- | --- |
| `carNumber` / `carInnerNo` / `trailerInnerNo` | 车牌、主车内部编号、挂车内部编号 |
| `driverJobNumber` / `driverName` / `supercargoName` | 司机工号、司机姓名、押运员姓名 |
| `businessType` / `businessNumber` / `locationCode` | 业务类型、预约号/业务编号、位置 |
| `departureGateCode` / `destinationGateCode` | 出发地、到达地代码 |
| `taskState` | 任务状态：`1` 待办、`2` 作业中、`3` 已完成、`4` 中途取消；分组统计和导出会忽略该值并固定为 `3` |
| `beginTime` / `completeTime` | 任务开始、完成时间 |
| `arriveTimeStart` / `arriveTimeEnd` | 箱子预设抵港时间范围（仅任务明细支持） |
| `startStartTime` / `startEndTime` | 任务开始时间范围 |
| `endStartTime` / `endEndTime` | 任务完成时间范围 |
| `shipChineseName` / `shipEnglishName` / `portCode` / `vesselVoyage` | 船名、船名代码、码头代码、船次 |
| `boxNo` / `boxPiles` / `boxSizes` / `boxWeights` | 箱号、箱型、箱尺、箱重 |
| `imdgCodes` / `unCodes` / `boxTemperatures` | 危类、UN 号、温度 |
| `isEmergency` / `isUphill` / `isScalage` | `1` 是、`2` 否 |
| `isCheck` | `0` 否、`1` 是 |
| `isMerge` / `isTz` / `isUltraHighAndWeight` | `1` 是、`2` 否 |
| `blno` | 提单号 |
| `personWorkType` | 日夜班：`1` 日班、`2` 夜班（分组、导出接口支持） |
| `pageNum` / `rowLength` | 页码、每页条数，默认 `1`、`10` |

排序参数 `columSort` 格式为 `字段@@ascending` 或 `字段@@descending`，多字段用逗号分隔。例如 `beginTime@@descending,carInnerNo@@ascending`。任务明细和工作量统计只接受服务端白名单字段；分组统计会直接使用传入字段排序，应由调用方限制在返回字段中。

## 二、空车统计（emptyTask）

空车统计的公共筛选参数如下：

| 参数 | 类型 | 说明 |
| --- | --- | --- |
| `carInnerNo` / `driverJobNumber` / `driverName` / `carTeam` | String | 车辆、司机、车队筛选 |
| `departureGateCode` / `destinationGateCode` | String | 出发地、到达地代码 |
| `beginTime` / `completeTime` | DateTime | 空放任务开始、完成时间 |
| `pageNum` / `rowLength` | Integer | 分页参数，默认 `1`、`10`（汇总接口不使用） |
| `columSort` | String | 排序参数；格式同上（导出接口不支持） |

### 1. 空车统计明细

`POST /apis/emptyTask/EmptyTaskStatistics`

使用公共筛选参数，返回分页 `EmptyTaskStatisticsVO`：

| 字段 | 说明 |
| --- | --- |
| `driverName` / `driverJobNumber` / `carTeam` / `carInnerNo` | 人、车、车队信息 |
| `departureGateName` / `destinationGateName` | 空放起始地、结束地名称 |
| `kilometers` | 空放公里数 |
| `beginTime` / `completeTime` | 空放起始、结束时间 |
| `emptyTaskNumber` / `taskNumber` / `emptyTaskRate` | 空放任务数、任务数、空放任务占比 |

默认按 `carInnerNo` 升序。支持排序字段：`carTeam`、`driverJobNumber`、`carInnerNo`、`departureGateName`、`destinationGateName`、`beginTime`、`completeTime`。

### 2. 按车辆统计

`POST /apis/emptyTask/EmptyTaskStatisticsCar`

使用公共筛选参数，返回分页 `EmptyTaskStatisticsCarVO`：`carInnerNo`、`emptyTaskNumber`、`taskNumber`、`emptyKilometers`、`totalKilometers`、`emptyKilometersRate`（带 `%`）、`emptyTaskRate`（数值）、`emptyTaskRateShow`（带 `%`）。默认按 `carInnerNo` 升序。

可排序字段：`carInnerNo`、`emptyTaskNumber`、`emptyKilometers`、`totalKilometers`、`emptyKilometersRate`、`taskNumber`、`emptyTaskRate`。

### 3. 按人员统计

`POST /apis/emptyTask/EmptyTaskStatisticsPerson`

使用公共筛选参数，返回分页 `EmptyTaskStatisticsPersonVO`：`driverName`、`driverJobNumber`、`carTeam`、`emptyTaskNumber`、`taskNumber`、`emptyKilometers`、`totalKilometers`、`emptyKilometersRate`（带 `%`）、`emptyTaskRate`（数值）、`emptyTaskRateShow`（带 `%`）。默认按 `driverJobNumber` 升序。

可排序字段：`carTeam`、`driverJobNumber`、`emptyKilometers`、`totalKilometers`、`emptyKilometersRate`、`emptyTaskNumber`、`taskNumber`、`emptyTaskRate`。

### 4. 空车数字汇总

`POST /apis/emptyTask/EmptyTaskStatisticsCount`

仅使用公共筛选参数中的非分页、非排序字段。返回 `EmptyTaskStatisticsCountVO`：`emptyTaskNumber`（空放数）、`taskNumber`（任务数）、`emptyKilometers`（空放公里数）、`emptyTaskRate`（数值占比）、`emptyTaskRateShow`（带 `%` 的展示占比）。

### 5. 空车统计导出

`GET /apis/emptyTask/EmptyTaskStatisticsOut`

使用公共筛选参数中的非分页、非排序字段。响应为 Excel 附件 `data.xlsx`，包含：`统计`、`空放明细`、`人员排名统计`、`车辆排名统计` 四个工作表。导出不受分页限制，会查询全部匹配记录。

## 调用示例

```bash
curl -X POST 'https://{host}/{context-path}/apis/statistics/TaskStatistics' \
  -H 'Content-Type: application/json' \
  -d '{
    "beginTime": "2026-07-01 00:00:00",
    "completeTime": "2026-07-31 23:59:59",
    "taskState": "3",
    "pageNum": 1,
    "rowLength": 10,
    "columSort": "beginTime@@descending"
  }'
```

```bash
curl -G 'https://{host}/{context-path}/apis/emptyTask/EmptyTaskStatisticsOut' \
  --data-urlencode 'beginTime=2026-07-01 00:00:00' \
  --data-urlencode 'completeTime=2026-07-31 23:59:59' \
  -o data.xlsx
```
