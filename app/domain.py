TITLE = "Retrieval Bench"
TAGLINE = "用可重跑的查询集衡量召回与排序，并把失败样例转成下一轮调整建议。"
KIND = "retrieval_run"
FIELDS = [
    {"name": "dataset", "label": "数据集名称", "type": "text", "required": True, "placeholder": "support-faq-v1"},
    {"name": "queries", "label": "查询（每行：qid | 查询 | 相关文档,相关文档）", "type": "textarea", "required": True, "placeholder": "q1 | 退款多久到账 | d1,d2"},
    {"name": "retrieved", "label": "检索结果（每行：qid | 文档1,文档2）", "type": "textarea", "required": True, "placeholder": "q1 | d2,d3"},
]
ACTIONS = [{"value": "tune", "label": "生成调整建议"}]


def _queries(raw):
    rows = []
    for line in str(raw).splitlines():
        if not line.strip():
            continue
        parts = [p.strip() for p in line.split("|")]
        if len(parts) != 3:
            raise ValueError("查询格式必须是 qid | 查询 | 相关文档")
        rows.append({"qid": parts[0], "query": parts[1], "relevant": [x for x in parts[2].split(",") if x]})
    if not rows:
        raise ValueError("至少需要一个查询")
    return rows


def _retrieved(raw):
    out = {}
    for line in str(raw).splitlines():
        if not line.strip():
            continue
        parts = [p.strip() for p in line.split("|")]
        if len(parts) != 2:
            raise ValueError("结果格式必须是 qid | 文档1,文档2")
        out[parts[0]] = [x for x in parts[1].split(",") if x]
    return out


def create(p, existing=None):
    queries = _queries(p.get("queries", ""))
    retrieved = _retrieved(p.get("retrieved", ""))
    details = []
    recalls = []
    rrs = []
    for item in queries:
        docs = retrieved.get(item["qid"], [])
        relevant = set(item["relevant"])
        hit = relevant.intersection(docs)
        recall = len(hit) / len(relevant) if relevant else 0
        rank = next((i + 1 for i, doc in enumerate(docs) if doc in relevant), None)
        rr = 1 / rank if rank else 0
        recalls.append(recall)
        rrs.append(rr)
        details.append({"qid": item["qid"], "query": item["query"], "recall": round(recall, 3), "rr": round(rr, 3), "missing": sorted(relevant - set(docs))})
    failures = [d for d in details if d["recall"] < 1]
    return {
        "dataset": p.get("dataset", ""),
        "queries": len(queries),
        "recall": round(sum(recalls) / len(recalls), 3),
        "mrr": round(sum(rrs) / len(rrs), 3),
        "failures": failures,
        "details": details,
        "status": "measured",
        "summary": f"{p.get('dataset', '')}: recall={round(sum(recalls) / len(recalls), 3)} mrr={round(sum(rrs) / len(rrs), 3)}",
    }


def act(record, action, form):
    if action != "tune":
        raise ValueError("未知操作")
    result = dict(record["result"])
    result["suggestions"] = [
        {"qid": f["qid"], "suggestion": f"补入缺失文档 {', '.join(f['missing'])}，并检查同义词扩展" if f["missing"] else "检查排序权重"}
        for f in result["failures"]
    ]
    result["status"] = "tuned"
    result["summary"] = f"{result['dataset']}: {len(result['suggestions'])} 条调整建议"
    return result


def demo():
    created = create({"dataset": "support-faq-v1", "queries": "q1 | 退款多久到账 | d1,d2\nq2 | 发票怎么开 | d3", "retrieved": "q1 | d2,d4\nq2 | d3"})
    return {"created": created, "action": act({"result": created}, "tune", {})}
