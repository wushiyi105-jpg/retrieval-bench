from __future__ import annotations

import hashlib
import json
import re
from typing import Any

TITLE = "Retrieval Bench"
TAGLINE = "用可重跑的查询集衡量召回与排序，把失败样例转成下一轮调整方案。"
VERSION = "0.3.2"
KIND = "retrieval_run"

STATUS_LABEL = {
    "healthy": "可用",
    "needs_attention": "需调优",
    "critical": "召回不足",
}

CAPABILITIES = [
    {"key": "judge", "label": "判断", "hint": "结合指标与失败样例，判断当前检索是否可用"},
    {"key": "explain", "label": "解释", "hint": "解释 recall/MRR 的来源、主要失败和不确定性"},
    {"key": "generate", "label": "生成", "hint": "生成可编辑、可保存、可导出的调优方案"},
    {"key": "observe", "label": "观察", "hint": "按收到的工具结果，逐步选择下一步诊断动作"},
]

FIELDS = [
    {
        "name": "dataset",
        "label": "数据集",
        "type": "text",
        "required": True,
        "placeholder": "support-faq-v1",
        "maxlength": 80,
    },
    {
        "name": "context",
        "label": "检索方案说明（可选）",
        "type": "textarea",
        "required": False,
        "placeholder": "BM25 + 同义词扩展；top-5；知识库为客服 FAQ 2026-11 版",
        "maxlength": 600,
    },
    {
        "name": "queries",
        "label": "查询集（每行：qid | 查询 | 相关文档,相关文档）",
        "type": "textarea",
        "required": True,
        "placeholder": "q1 | 退款多久到账 | d1,d2\nq2 | 发票怎么开 | d3",
    },
    {
        "name": "retrieved",
        "label": "检索结果（每行：qid | 文档1,文档2，按排序）",
        "type": "textarea",
        "required": True,
        "placeholder": "q1 | d2,d4\nq2 | d3",
    },
]
ACTIONS = [{"value": "tune", "label": "生成规则草稿（非正式方案）"}]
MODEL_REVIEW_CAPABILITIES = ("judge", "explain", "generate", "observe")

_QID = re.compile(r"^[A-Za-z0-9_-]{1,32}$")
_DOC = re.compile(r"^[^\s,|]{1,80}$")


def digest(value: Any) -> str:
    canonical = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _doc_list(raw: str, label: str) -> list[str]:
    docs = [part.strip() for part in raw.split(",") if part.strip()]
    if len(docs) > 20:
        raise ValueError(f"{label}最多 20 个文档")
    for doc in docs:
        if not _DOC.match(doc):
            raise ValueError(f"{label}中的文档名不合法：{doc[:30]}")
    if len(set(docs)) != len(docs):
        raise ValueError(f"{label}中不能有重复文档")
    return docs


def _queries(raw: Any) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    seen: set[str] = set()
    for line in str(raw or "").splitlines():
        if not line.strip():
            continue
        parts = [part.strip() for part in line.split("|")]
        if len(parts) != 3:
            raise ValueError("查询格式必须是 qid | 查询 | 相关文档")
        qid, query, docs_raw = parts
        if not _QID.match(qid):
            raise ValueError(f"qid 只能使用字母、数字、下划线或短横线：{qid[:30]}")
        if qid in seen:
            raise ValueError(f"qid 重复：{qid}")
        if not 1 <= len(query) <= 200:
            raise ValueError(f"{qid} 的查询必须在 1 到 200 个字符之间")
        relevant = _doc_list(docs_raw, f"{qid} 的相关文档")
        if not relevant:
            raise ValueError(f"{qid} 至少需要一个相关文档")
        seen.add(qid)
        rows.append({"qid": qid, "query": query, "relevant": relevant})
    if not rows:
        raise ValueError("至少需要一个查询")
    if len(rows) > 200:
        raise ValueError("一次最多评测 200 个查询")
    return rows


def _retrieved(raw: Any) -> dict[str, list[str]]:
    out: dict[str, list[str]] = {}
    for line in str(raw or "").splitlines():
        if not line.strip():
            continue
        parts = [part.strip() for part in line.split("|")]
        if len(parts) != 2:
            raise ValueError("结果格式必须是 qid | 文档1,文档2")
        qid, docs_raw = parts
        if qid in out:
            raise ValueError(f"检索结果中 qid 重复：{qid}")
        out[qid] = _doc_list(docs_raw, f"{qid} 的检索结果")
    return out


def _metric(values: list[float]) -> float:
    return round(sum(values) / len(values), 3) if values else 0.0


def suggestions_for(result: dict[str, Any]) -> list[dict[str, str]]:
    suggestions = []
    for failure in result.get("failures", []):
        if failure.get("missing"):
            text = f"补入缺失文档 {', '.join(failure['missing'])}，并检查同义词扩展"
        elif failure.get("retrieved"):
            text = f"检查排序权重，把 {failure['relevant'][0]} 提前到首位"
        else:
            text = "检查该查询的倒排召回、同义词和文档切分"
        suggestions.append({"qid": failure["qid"], "suggestion": text})
    if result.get("aggregate", {}).get("failures", 0) == 0:
        suggestions.append({"qid": "*", "suggestion": "当前查询集全部命中，可扩充长尾查询后再回归"})
    else:
        suggestions.append({"qid": "*", "suggestion": "复核 top-k、同义词和知识库版本，再跑同一查询集对比"})
    return suggestions


def _text(value: Any) -> str:
    return str(value or "").strip()


def substantive_model_output(capability: str, output: dict[str, Any] | None, record: dict[str, Any] | None = None) -> bool:
    """Reject empty or non-checkable model output before it can enter a record."""
    if not isinstance(output, dict):
        return False
    if capability == "judge":
        verdict = _text(output.get("verdict"))
        risk = _text(output.get("risk"))
        if verdict not in {"usable", "needs_tuning", "blocked"} or risk not in {"low", "medium", "high"}:
            return False
        if _text(output.get("next_action")):
            return True
        findings = output.get("findings")
        return isinstance(findings, list) and any(_text(item.get("finding")) for item in findings if isinstance(item, dict))
    if capability == "explain":
        return bool(_text(output.get("title")) and _text(output.get("body")))
    if capability == "generate":
        if not (_text(output.get("title")) and _text(output.get("body"))):
            return False
        suggestions = output.get("suggestions")
        if not isinstance(suggestions, list) or not suggestions:
            return False
        known = {item.get("qid") for item in (record or {}).get("details", [])}
        for item in suggestions:
            if not isinstance(item, dict):
                return False
            qid = _text(item.get("qid"))
            suggestion = _text(item.get("suggestion"))
            if not suggestion or (known and qid not in known and qid != "*"):
                return False
        return True
    if capability == "observe":
        steps = output.get("steps")
        if not isinstance(steps, list) or not steps:
            return False
        if not _text(output.get("summary")):
            return False
        return all(isinstance(step, dict) and _text(step.get("tool")) and "result" in step for step in steps)
    return False


def adopt_model_output(result: dict[str, Any], run: dict[str, Any]) -> dict[str, Any]:
    """Write a reviewed, validated model run into the record as the formal model pack."""
    if run.get("provider") != "byok":
        raise ValueError("只有 BYOK 模型运行可以采纳为正式复核")
    capability = str(run.get("capability", ""))
    if capability not in MODEL_REVIEW_CAPABILITIES:
        raise ValueError("未知模型能力，不能采纳")
    output = run.get("output")
    if not substantive_model_output(capability, output, result):
        raise ValueError("模型输出没有可采纳的实质内容")
    review = dict(result.get("model_review") or {})
    review[capability] = {
        "run_id": str(run.get("id", "")),
        "model": str(run.get("model", "")),
        "created_at": str(run.get("created_at", "")),
        "output": output,
    }
    updated = dict(result)
    updated["model_review"] = review
    updated["stage"] = "model_reviewed"
    aggregate = updated.get("aggregate", {})
    updated["summary"] = (
        f"{updated.get('dataset', '')}: 模型复核 {len(review)} 项 · "
        f"recall={aggregate.get('recall', 0):.3f} · MRR={aggregate.get('mrr', 0):.3f}"
    )
    return updated


def create(p: dict[str, Any], existing: Any = None) -> dict[str, Any]:
    del existing
    dataset = str(p.get("dataset", "")).strip()
    if not 2 <= len(dataset) <= 80:
        raise ValueError("数据集名称必须在 2 到 80 个字符之间")
    context = str(p.get("context", "")).strip()
    if len(context) > 600:
        raise ValueError("方案说明不能超过 600 个字符")
    queries = _queries(p.get("queries", ""))
    retrieved = _retrieved(p.get("retrieved", ""))
    known = {item["qid"] for item in queries}
    unknown = sorted(set(retrieved) - known)
    if unknown:
        raise ValueError(f"检索结果包含未声明的 qid：{', '.join(unknown[:5])}")

    details = []
    recalls: list[float] = []
    rrs: list[float] = []
    precisions: list[float] = []
    hit_count = 0
    for item in queries:
        docs = retrieved.get(item["qid"], [])
        relevant = set(item["relevant"])
        hit = relevant.intersection(docs)
        recall = len(hit) / len(relevant)
        rank = next((index + 1 for index, doc in enumerate(docs) if doc in relevant), None)
        rr = 1 / rank if rank else 0.0
        precision = len(hit) / len(docs) if docs else 0.0
        recalls.append(recall)
        rrs.append(rr)
        precisions.append(precision)
        if hit:
            hit_count += 1
        details.append(
            {
                "qid": item["qid"],
                "query": item["query"],
                "relevant": item["relevant"],
                "retrieved": docs,
                "recall": round(recall, 3),
                "rr": round(rr, 3),
                "precision": round(precision, 3),
                "rank": rank,
                "missing": [doc for doc in item["relevant"] if doc not in docs],
            }
        )

    failures = [detail for detail in details if detail["recall"] < 1]
    aggregate = {
        "queries": len(details),
        "relevant_docs": sum(len(detail["relevant"]) for detail in details),
        "hit_queries": hit_count,
        "hit_rate": round(hit_count / len(details), 3),
        "recall": _metric(recalls),
        "mrr": _metric(rrs),
        "precision": _metric(precisions),
        "failures": len(failures),
    }
    if aggregate["failures"] == 0:
        status = "healthy"
    elif aggregate["recall"] >= 0.5:
        status = "needs_attention"
    else:
        status = "critical"

    checks = [
        {"key": "dataset", "label": "数据集已命名", "ok": True, "detail": dataset},
        {
            "key": "coverage",
            "label": "查询集覆盖",
            "ok": aggregate["queries"] >= 3,
            "detail": f"{aggregate['queries']} 条查询；建议至少 3 条再比较方案",
        },
        {
            "key": "recall",
            "label": "召回达到 0.8",
            "ok": aggregate["recall"] >= 0.8,
            "detail": f"当前 recall={aggregate['recall']:.3f}",
        },
        {
            "key": "failures",
            "label": "失败样例已列出",
            "ok": True,
            "detail": f"{aggregate['failures']} 条未完全召回",
        },
    ]
    result = {
        "dataset": dataset,
        "context": context,
        "aggregate": aggregate,
        "details": details,
        "failures": failures,
        "checks": checks,
        "status": status,
        "stage": "measured",
        "suggestions": [],
        "suggestion_source": "",
        "model_review": {},
        "memo": "",
        "summary": f"{dataset}: recall={aggregate['recall']:.3f} · mrr={aggregate['mrr']:.3f} · {aggregate['queries']} 条查询",
    }
    return result


def act(record: dict[str, Any], action: str, form: dict[str, Any]) -> dict[str, Any]:
    if action != "tune":
        raise ValueError("未知操作")
    del form
    result = dict(record["result"])
    result["suggestions"] = suggestions_for(result)
    result["suggestion_source"] = "rules"
    result["stage"] = "rule_draft"
    result["summary"] = f"{result['dataset']}: 规则草稿，不是模型正式方案"
    return result


def save_memo(record: dict[str, Any], form: dict[str, Any]) -> dict[str, Any]:
    memo = str(form.get("memo", "")).strip()
    if not 1 <= len(memo) <= 8000:
        raise ValueError("备注必须在 1 到 8000 个字符之间")
    result = dict(record["result"])
    result["memo"] = memo
    result["stage"] = "annotated"
    result["summary"] = f"{result['dataset']}: 已保存调优备注"
    return result


def snapshot(result: dict[str, Any]) -> dict[str, Any]:
    return {
        "dataset": result.get("dataset"),
        "context": result.get("context"),
        "aggregate": result.get("aggregate"),
        "details": result.get("details"),
        "status": result.get("status"),
        "stage": result.get("stage"),
        "suggestions": result.get("suggestions", []),
        "suggestion_source": result.get("suggestion_source", ""),
        "model_review": result.get("model_review", {}),
        "memo": result.get("memo", ""),
    }


TOOL_SPECS = [
    {"name": "list_failures", "description": "列出未完全召回的查询摘要", "args": {}},
    {"name": "query_detail", "description": "读取一个查询的相关文档、检索结果与缺失项", "args": {"qid": "string"}},
    {"name": "policy", "description": "读取评测阈值和解释规则", "args": {}},
    {"name": "finish", "description": "结束观察并给出结论", "args": {}},
]


def run_tool(result: dict[str, Any], tool: str, args: dict[str, Any] | None = None) -> dict[str, Any]:
    args = args or {}
    if tool == "list_failures":
        return {
            "tool": tool,
            "count": len(result.get("failures", [])),
            "failures": [
                {"qid": item["qid"], "query": item["query"], "recall": item["recall"], "missing": item["missing"]}
                for item in result.get("failures", [])
            ],
        }
    if tool == "query_detail":
        qid = str(args.get("qid", "")).strip()
        if not qid:
            raise ValueError("query_detail 需要 qid")
        detail = next((item for item in result.get("details", []) if item["qid"] == qid), None)
        if not detail:
            raise ValueError(f"查询不存在：{qid}")
        return {"tool": tool, "detail": detail}
    if tool == "policy":
        return {
            "tool": tool,
            "thresholds": {"recall_healthy": 0.8, "recall_critical": 0.5},
            "rules": ["recall 与 MRR 由程序计算", "模型解释必须引用 qid", "结论不替代人工复核"],
        }
    if tool == "finish":
        return {"tool": tool, "summary": result.get("summary", ""), "status": result.get("status", "")}
    raise ValueError(f"未登记的工具：{tool}")


def demo() -> dict[str, Any]:
    created = create(
        {
            "dataset": "support-faq-v1",
            "context": "BM25 + 同义词扩展；top-5",
            "queries": "q1 | 退款多久到账 | d1,d2\nq2 | 发票怎么开 | d3\nq3 | 如何修改收货地址 | d4",
            "retrieved": "q1 | d2,d4\nq2 | d3\nq3 | d5,d6",
        }
    )
    return {"created": created, "action": act({"result": created}, "tune", {})}
