import json
import re
from pathlib import Path
from typing import Any, Dict, List, Optional

import httpx

from .http_client import ApiNotConfigured, ApiRequestError, HttpClient, api_ok
from .settings import Settings


DEFAULT_PATHS = {
    "ai_card": "/apis/disposal_card/search/searchdisposalcardgroup",
    "cas_info": "/apis/disposal_card/search/cas/searchcasinfo",
    "leakage": "/apis/disposal_card/search/common/searchimdgleakage",
    "fire": "/apis/disposal_card/search/common/searchimdgmeasure",
    "sds": "/apis/disposal_card/search/common/searchstructsafetybook",
    "erg": "/apis/disposal_card/search/common/searchstructerg",
}

RAG_MAX_CONTEXT_CHARS = 3600

RAG_FIELD_LABELS = {
    "unNumber": "UN编号",
    "uniqueCode": "资料编号",
    "productName": "品名",
    "productChineseName": "中文品名",
    "chineseName": "中文名称",
    "englishName": "英文名称",
    "casNo": "CAS号",
    "casCodes": "CAS号",
    "cargoType": "货物类型",
    "dangerClass": "危险类别",
    "packagingCategory": "包装类别",
    "generalDescription": "总体说明",
    "publicSafety": "公共安全",
    "evacuationIsolation": "疏散隔离",
    "protectiveEquipment": "防护装备",
    "personEmergencyMeasures": "人员急救",
    "leakageEmergencyMeasures": "泄漏处置",
    "fireEmergencyMeasures": "火灾处置",
    "emergencyResponseFire": "火灾响应",
    "spillOrLeak": "泄漏响应",
    "leakOnDeck": "甲板泄漏",
    "leakBelowDeck": "舱内泄漏",
    "firstAid": "急救措施",
}

RAG_BASE_FIELD_ORDER = [
    "unNumber",
    "uniqueCode",
    "productName",
    "productChineseName",
    "chineseName",
    "englishName",
    "casNo",
    "casCodes",
    "cargoType",
    "dangerClass",
    "packagingCategory",
    "generalDescription",
    "publicSafety",
    "evacuationIsolation",
    "protectiveEquipment",
]

RAG_EVENT_FIELD_ORDER = {
    "fire": ["fireEmergencyMeasures", "emergencyResponseFire", "personEmergencyMeasures"],
    "leak": ["leakageEmergencyMeasures", "spillOrLeak", "leakOnDeck", "leakBelowDeck", "personEmergencyMeasures"],
    "first_aid": ["personEmergencyMeasures", "firstAid"],
}

SPOKEN_DIGIT_MAP = {
    "零": "0",
    "〇": "0",
    "0": "0",
    "一": "1",
    "幺": "1",
    "1": "1",
    "二": "2",
    "两": "2",
    "2": "2",
    "三": "3",
    "3": "3",
    "四": "4",
    "4": "4",
    "五": "5",
    "5": "5",
    "六": "6",
    "6": "6",
    "七": "7",
    "7": "7",
    "八": "8",
    "8": "8",
    "九": "9",
    "9": "9",
}


class KnowledgeService:
    def __init__(self, settings: Settings):
        self.settings = settings
        self._local_index: Optional[Dict[str, Dict[str, Any]]] = None
        self.client = HttpClient(
            settings.knowledge_base_url,
            settings.knowledge_api_token,
            settings.request_timeout_seconds,
            settings.knowledge_auth_scheme,
            service_name="应急知识库接口",
            auth_header=settings.knowledge_auth_header,
        )

    def extract_query_params(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        return extract_query_params(payload, self.known_un_numbers())

    def known_un_numbers(self) -> set[str]:
        return set(self._load_local_index().keys())

    async def query(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        """优先查询远端知识库，失败时回退到本地缓存。"""
        import sys
        query_params = dict(payload or {})
        if not (query_params.get("query_type") or query_params.get("un_number_source") or query_params.get("normalized_query")):
            query_params = self.extract_query_params(query_params)

        remote_result = await self._query_remote(query_params)
        if remote_result and api_ok(remote_result):
            un = query_params.get("un_number", "?")
            print(f"[KB] REMOTE OK: unNumber={un}", file=sys.stderr, flush=True)
            return remote_result

        local_result = self._query_local(query_params)
        if local_result:
            un = query_params.get("un_number", "?")
            print(f"[KB] LOCAL FALLBACK: unNumber={un}", file=sys.stderr, flush=True)
            return local_result

        return remote_result or {"code": 404, "msg": "应急知识库未找到该编号的处置卡信息。", "data": None}

    async def query_ragflow(self, question: str, event_type: str = "") -> Dict[str, Any]:
        """查询 RAGFlow 知识库，返回格式化结果。"""
        if not self.settings.ragflow_base_url or not self.settings.ragflow_api_key:
            return {"code": 404, "msg": "RAGFlow 知识库未配置。", "data": None}

        dataset_ids_str = self.settings.ragflow_dataset_ids or ""
        dataset_ids = [s.strip() for s in dataset_ids_str.split(",") if s.strip()]

        url = f"{self.settings.ragflow_base_url.rstrip('/')}/api/v1/retrieval"
        headers = {
            "Authorization": f"Bearer {self.settings.ragflow_api_key}",
            "Content-Type": "application/json",
        }
        payload = {
            "question": question,
            "dataset_ids": dataset_ids,
        }

        try:
            async with httpx.AsyncClient(timeout=self.settings.request_timeout_seconds, verify=False) as client:
                resp = await client.post(url, json=payload, headers=headers)
                resp.raise_for_status()
                result = resp.json()
        except httpx.HTTPStatusError as exc:
            return {"code": exc.response.status_code, "msg": f"RAGFlow 请求失败: {exc.response.status_code}", "data": None}
        except httpx.RequestError as exc:
            return {"code": 500, "msg": f"RAGFlow 网络异常: {exc}", "data": None}
        except Exception as exc:
            return {"code": 500, "msg": f"RAGFlow 查询异常: {exc}", "data": None}

        if result.get("code") != 0:
            error_msg = result.get("error", {}).get("message", "") or result.get("error", {}).get("detail", "未知错误")
            return {"code": result.get("code", 500), "msg": f"RAGFlow 返回错误: {error_msg}", "data": None}

        chunks = result.get("data", {}).get("chunks", [])
        if not chunks:
            return {"code": 200, "msg": "RAGFlow 未找到相关内容。", "data": {"chunks": []}}

        contents = []
        for i, chunk in enumerate(chunks[:5], start=1):
            content = chunk.get("content", "")
            if content:
                contents.append(f"检索资料{i}\n{content}")

        answer = "\n\n".join(contents)
        if event_type:
            answer = _filter_answer_by_event(answer, event_type)

        return {
            "code": 200,
            "msg": "success",
            "source": "ragflow",
            "data": {
                "answer": answer,
                "chunks": chunks,
            },
        }

    async def _query_remote(self, query_params: Dict[str, Any]) -> Dict[str, Any]:
        """查询远端知识库，失败返回 None 或错误结果。"""
        if not self.settings.knowledge_base_url:
            return None

        if self.settings.knowledge_query_path:
            if self.settings.knowledge_query_method == "GET":
                return await self._safe_request(self.client.get(self.settings.knowledge_query_path, query_params))
            return await self._safe_request(self.client.post(self.settings.knowledge_query_path, query_params))

        un_number = query_params.get("un_number", "")
        cas_number = query_params.get("cas_number", "")
        query_type = query_params.get("query_type", "ai_card")
        params = {
            "rowLength": 3,
            "pageNum": 1,
            "personCode": self.settings.knowledge_person_code,
            "isExport": 0,
        }
        if query_type == "ai_card":
            params["unNumber"] = un_number
        elif query_type == "cas_info":
            params["casCodes"] = cas_number
            params["unCodes"] = un_number
        elif query_type == "sds":
            params["unNumber"] = un_number
            params["casNo"] = cas_number
        return await self._safe_request(self.client.get(DEFAULT_PATHS[query_type], params))

    async def _safe_request(self, request):
        try:
            return await request
        except ApiRequestError as exc:
            return exc.to_result()

    def _query_local(self, query_params: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        un_number = query_params.get("un_number")
        if not un_number:
            return None
        record = self._load_local_index().get(str(un_number))
        if not record:
            return None
        return {
            "code": 200,
            "msg": "success",
            "source": "local_disposal_cards",
            "data": {
                "hasNext": False,
                "hasPrev": False,
                "pageNum": 1,
                "pageSize": 1,
                "currentSize": 1,
                "totalItems": 1,
                "totalPages": 1,
                "dataList": [record],
            },
        }

    def _load_local_index(self) -> Dict[str, Dict[str, Any]]:
        if self._local_index is not None:
            return self._local_index
        self._local_index = {}
        path = Path(self.settings.knowledge_local_index_path or "")
        if not path.exists():
            return self._local_index
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return self._local_index
        records = raw.get("records") if isinstance(raw, dict) else raw
        if not isinstance(records, list):
            return self._local_index
        for record in records:
            if not isinstance(record, dict):
                continue
            un_number = _normalize_un(record.get("unNumber") or record.get("un_number"))
            if un_number:
                self._local_index[un_number] = record
        return self._local_index

    def to_voice_answer(self, raw: Dict[str, Any], query: str, event_type: str = "") -> str:
        if not api_ok(raw):
            return raw.get("msg") or "应急知识库查询失败。"
        explicit = raw.get("answer")
        if not explicit and isinstance(raw.get("data"), dict):
            explicit = raw["data"].get("answer")
        if explicit:
            explicit_str = str(explicit)[:500]
            if event_type:
                explicit_str = _filter_answer_by_event(explicit_str, event_type)
            return f"根据应急知识库：{explicit_str}"

        values = _collect_values(raw.get("data", raw), query, event_type)
        if not values:
            return "应急知识库没有返回明确处置建议，请联系调度确认。"
        return "根据应急知识库：" + "；".join(values[:3])[:650]

    def to_rag_context(self, raw: Dict[str, Any], query: str, event_type: str = "") -> str:
        if not api_ok(raw):
            return ""

        explicit = raw.get("answer")
        if not explicit and isinstance(raw.get("data"), dict):
            explicit = raw["data"].get("answer")
        if explicit:
            explicit_str = _clean_text(explicit)
            if event_type:
                explicit_str = _filter_answer_by_event(explicit_str, event_type)
            return _truncate(f"知识库直接答案: {explicit_str}", RAG_MAX_CONTEXT_CHARS)

        data = raw.get("data", raw)
        records = _extract_records(data)
        field_order = _rag_field_order(query, event_type)
        chunks = []
        for index, record in enumerate(records[:3], start=1):
            lines = []
            seen_lines = set()
            for key in field_order:
                value = record.get(key)
                if not _has_value(value):
                    continue
                line = f"{RAG_FIELD_LABELS.get(key, key)}: {_clean_text(value)}"
                if line not in seen_lines:
                    lines.append(line)
                    seen_lines.add(line)
            if lines:
                chunks.append(f"检索资料{index}\n" + "\n".join(lines))

        if not chunks:
            values = _collect_values(data, query, event_type)
            if values:
                chunks.append("检索片段\n" + "\n".join(f"- {value}" for value in values[:8]))

        return _truncate("\n\n".join(chunks), RAG_MAX_CONTEXT_CHARS)


def _extract_un(text: str) -> str:
    match = re.search(r"\bUN\s*([0-9]{3,4})\b|UN([0-9]{3,4})", text or "", re.IGNORECASE)
    if not match:
        return ""
    return next(group for group in match.groups() if group)


def extract_query_params(payload: Dict[str, Any], known_un_numbers: Optional[set[str]] = None) -> Dict[str, Any]:
    source = payload or {}
    query = str(source.get("query") or "")
    event_type = _clean_param(source.get("event_type")) or _infer_event_type(query)
    explicit_un = _normalize_un(source.get("un_number")) or _extract_un(query)
    bare_un = "" if explicit_un else _extract_bare_un(query, known_un_numbers)
    un_number = explicit_un or bare_un
    cas_number = _clean_param(source.get("cas_number")) or _extract_cas(query)
    query_type = _clean_param(source.get("query_type")) or _guess_query_type(query, event_type, un_number, cas_number)
    normalized_query = _clean_param(source.get("normalized_query")) or query
    existing_un_number_source = _clean_param(source.get("un_number_source"))
    un_number_source = existing_un_number_source
    if existing_un_number_source:
        pass
    elif explicit_un:
        un_number_source = "explicit_un"
    elif bare_un:
        un_number_source = "bare_number_transform"
        normalized_query = _normalize_query_with_un(query, bare_un)
    result = dict(source)
    result.update(
        {
            "query": query,
            "normalized_query": normalized_query,
            "event_type": event_type,
            "un_number": un_number,
            "un_number_source": un_number_source,
            "cas_number": cas_number,
            "query_type": query_type,
        }
    )
    return result


def _extract_cas(text: str) -> str:
    match = re.search(r"\b([0-9]{2,7}-[0-9]{2}-[0-9])\b", text or "")
    return match.group(1) if match else ""


def _extract_bare_un(text: str, known_un_numbers: Optional[set[str]] = None) -> str:
    normalized_text = _normalize_spoken_digits(text)
    for match in re.finditer(r"(?<![A-Za-z0-9])([0-9]{4})(?![A-Za-z0-9])", normalized_text or ""):
        candidate = match.group(1)
        if known_un_numbers is not None and candidate not in known_un_numbers:
            continue
        return candidate
    return ""


def _normalize_spoken_digits(text: str) -> str:
    source = text or ""
    chars = []
    for char in source:
        chars.append(SPOKEN_DIGIT_MAP.get(char, char))
    normalized = "".join(chars)
    return re.sub(r"(?<=\d)\s+(?=\d)", "", normalized)


def _normalize_query_with_un(query: str, un_number: str) -> str:
    if not query:
        return f"UN{un_number}"
    if re.search(r"\bUN\s*[0-9]{3,4}\b|UN[0-9]{3,4}", query, re.IGNORECASE):
        return query
    normalized = re.sub(rf"(?<![A-Za-z0-9]){re.escape(un_number)}(?![A-Za-z0-9])", f"UN{un_number}", query, count=1)
    if normalized == query:
        return f"UN{un_number} {query}"
    return normalized


def infer_event_type(query: str) -> str:
    """根据查询文本推断事件类型（fire/leak/first_aid）。"""
    return _infer_event_type(query)


def _infer_event_type(query: str) -> str:
    text = (query or "").lower()
    if "火" in text or "着火" in text or "fire" in text:
        return "fire"
    if "泄漏" in text or "漏" in text or "spill" in text or "leak" in text:
        return "leak"
    if "急救" in text or "first" in text:
        return "first_aid"
    return ""


def _normalize_un(value: Any) -> str:
    text = _clean_param(value)
    if not text:
        return ""
    match = re.search(r"([0-9]{3,4})", text)
    return match.group(1) if match else text


def _clean_param(value: Any) -> str:
    if value is None:
        return ""
    return str(value).strip()


def _guess_query_type(query: str, event_type: str, un_number: str, cas_number: str) -> str:
    text = f"{query} {event_type}".lower()
    if cas_number:
        return "cas_info"
    if un_number:
        return "ai_card"
    if "火" in text or "fire" in text:
        return "fire"
    if "泄漏" in text or "漏" in text or "spill" in text or "leak" in text:
        return "leakage"
    return "ai_card"


def _rag_field_order(query: str, event_type: str) -> List[str]:
    event_key = _event_key(query, event_type)
    event_fields = RAG_EVENT_FIELD_ORDER.get(event_key, [])

    if event_fields:
        return RAG_BASE_FIELD_ORDER[:] + event_fields

    fields = RAG_BASE_FIELD_ORDER[:] + [
        "leakageEmergencyMeasures",
        "fireEmergencyMeasures",
        "personEmergencyMeasures",
        "emergencyResponseFire",
        "spillOrLeak",
        "leakOnDeck",
        "leakBelowDeck",
        "firstAid",
    ]
    result = []
    seen = set()
    for field in fields:
        if field not in seen:
            result.append(field)
            seen.add(field)
    return result


def _event_key(query: str, event_type: str) -> str:
    text = f"{query} {event_type}".lower()
    if "火" in text or "fire" in text:
        return "fire"
    if "泄漏" in text or "漏" in text or "spill" in text or "leak" in text:
        return "leak"
    if "急救" in text or "first" in text:
        return "first_aid"
    return ""


def _extract_records(data: Any) -> List[Dict[str, Any]]:
    records: List[Dict[str, Any]] = []
    seen_nodes = set()

    def walk(node: Any):
        node_id = id(node)
        if node_id in seen_nodes:
            return
        seen_nodes.add(node_id)
        if isinstance(node, dict):
            if any(key in node for key in RAG_FIELD_LABELS):
                records.append(node)
            for value in node.values():
                if isinstance(value, (dict, list)):
                    walk(value)
        elif isinstance(node, list):
            for item in node[:8]:
                walk(item)

    walk(data)
    return records


def _collect_values(data: Any, query: str, event_type: str) -> List[str]:
    text = f"{query} {event_type}".lower()
    keys = ["answer"]
    if "火" in text or "fire" in text:
        keys += ["fireEmergencyMeasures", "emergencyResponseFire"]
    elif "泄漏" in text or "漏" in text or "spill" in text or "leak" in text:
        keys += ["leakageEmergencyMeasures", "spillOrLeak", "leakOnDeck", "leakBelowDeck"]
    elif "急救" in text or "first" in text:
        keys += ["personEmergencyMeasures", "firstAid"]
    else:
        keys += [
            "fireEmergencyMeasures",
            "leakageEmergencyMeasures",
            "personEmergencyMeasures",
            "evacuationIsolation",
            "publicSafety",
            "protectiveEquipment",
            "generalDescription",
        ]

    values: List[str] = []

    def walk(node: Any):
        if isinstance(node, dict):
            for key in keys:
                value = node.get(key)
                if isinstance(value, str) and value.strip():
                    values.append(re.sub(r"\s+", " ", value).strip())
            for value in node.values():
                walk(value)
        elif isinstance(node, list):
            for item in node[:5]:
                walk(item)

    walk(data)
    deduped = []
    seen = set()
    for value in values:
        if value not in seen:
            deduped.append(value)
            seen.add(value)
    return deduped


def _has_value(value: Any) -> bool:
    if value is None:
        return False
    if isinstance(value, str):
        return bool(value.strip())
    if isinstance(value, (list, dict)):
        return bool(value)
    return True


def _clean_text(value: Any) -> str:
    text = str(value)
    text = re.sub(r"<br\s*/?>", " ", text, flags=re.IGNORECASE)
    text = re.sub(r"</p>|</div>|</li>", " ", text, flags=re.IGNORECASE)
    text = re.sub(r"<[^>]+>", "", text)
    text = re.sub(r"\s+", " ", text)
    return text.strip()


def _truncate(text: str, limit: int) -> str:
    if len(text) <= limit:
        return text
    return text[:limit].rstrip() + "..."


def _filter_answer_by_event(answer: str, event_type: str) -> str:
    """从显式答案字符串中过滤出与事件类型相关的段落。"""
    if not event_type:
        return answer
    paragraphs = re.split(r"\n+", answer)
    filtered = []
    for para in paragraphs:
        para_lower = para.lower()
        if event_type == "fire" and ("火" in para_lower or "fire" in para_lower or "灭火" in para_lower):
            filtered.append(para)
        elif event_type == "leak" and ("泄漏" in para_lower or "漏" in para_lower or "spill" in para_lower or "leak" in para_lower):
            filtered.append(para)
        elif event_type == "first_aid" and ("急救" in para_lower or "first" in para_lower or "受伤" in para_lower):
            filtered.append(para)
        elif not any(w in para_lower for w in ["泄漏", "漏", "火", "fire", "急救", "first", "受伤"]):
            filtered.append(para)
    return "\n".join(filtered) if filtered else answer
