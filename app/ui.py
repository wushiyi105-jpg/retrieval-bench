from __future__ import annotations

import html
import json
from typing import Any

from . import domain

STATUS_CLASS = {
    "healthy": "status-healthy",
    "needs_attention": "status-attention",
    "critical": "status-critical",
}
CAP_LABELS = {item["key"]: item["label"] for item in domain.CAPABILITIES}


def cap_label(key: str) -> str:
    return CAP_LABELS.get(key, key)



def esc(value: Any) -> str:
    return html.escape(str(value), quote=True)


def layout(title: str, body: str, *, active: str = "") -> str:
    links = [
        ("/app", "工作台", "app"),
        ("/app/runs", "评测记录", "runs"),
        ("/app/ai", "AI 记录", "ai"),
        ("/app/settings/ai", "模型设置", "settings"),
        ("/help", "帮助", "help"),
    ]
    nav = "".join(
        f'<a class="nav-link{" active" if key == active else ""}" href="{href}">{label}</a>'
        for href, label, key in links
    )
    return f'''<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>{esc(title)} · Retrieval Bench</title>
<style>
:root{{--ink:#111816;--ink-soft:#34423d;--paper:#eef2e8;--card:#fbfdf7;--line:#c8d4c2;--muted:#63736b;--signal:#d65a1f;--signal-soft:#f8e2d2;--lime:#b8e35f;--green:#1f6b4a;--green-soft:#dff0e4;--red:#a52f2a;--red-soft:#f6dfdc;--amber:#97620a;--amber-soft:#f6ebcd;--radius:16px}}
*{{box-sizing:border-box}} html{{background:var(--paper)}} body{{margin:0;color:var(--ink);font-family:"Noto Sans SC","PingFang SC","Microsoft YaHei",system-ui,sans-serif;background:radial-gradient(circle at 88% 0%,#f8ffe9 0,transparent 34rem),var(--paper);line-height:1.55}}
a{{color:var(--signal);text-decoration:none}} a:hover{{text-decoration:underline}} .wrap{{max-width:1140px;margin:0 auto;padding:0 22px 56px}}
.topbar{{border-bottom:1px solid var(--line);background:#f7faf0e6;backdrop-filter:blur(8px)}} .topbar-inner{{max-width:1140px;margin:auto;padding:12px 22px;display:flex;gap:22px;align-items:center;justify-content:space-between}}
.brand{{display:flex;align-items:center;gap:10px;font-weight:850;letter-spacing:.01em;color:var(--ink)}} .brand-mark{{width:30px;height:30px;display:grid;place-items:center;border:2px solid var(--ink);border-radius:50% 50% 4px 4px;background:var(--lime);font-size:12px;font-weight:900}}
.brand small{{display:block;font-size:9px;letter-spacing:.18em;font-weight:700;color:var(--muted)}}
nav{{display:flex;gap:4px;flex-wrap:wrap;justify-content:flex-end}} .nav-link{{padding:8px 10px;border-radius:8px;color:var(--ink-soft);font-size:14px}} .nav-link.active{{background:var(--ink);color:#f7ffe9;text-decoration:none}}
h1,h2,h3{{line-height:1.18;margin:0 0 8px}} h1{{font-size:clamp(30px,5vw,54px);letter-spacing:-.04em}} h2{{font-size:23px;letter-spacing:-.02em}} h3{{font-size:16px}}
p{{margin:0 0 12px}} .muted{{color:var(--muted)}} .small{{font-size:13px}} .tiny{{font-size:11px;letter-spacing:.04em}} .mono{{font-family:ui-monospace,SFMono-Regular,Consolas,monospace;font-size:12px;overflow-wrap:anywhere;word-break:break-all}}
.hero{{padding:52px 0 26px;display:grid;grid-template-columns:1.2fr .8fr;gap:34px;align-items:center}} .eyebrow{{font-size:11px;text-transform:uppercase;letter-spacing:.2em;color:var(--signal);font-weight:850;margin-bottom:12px}}
.hero p{{max-width:630px;font-size:17px;color:var(--ink-soft)}} .cta{{display:inline-flex;align-items:center;gap:8px;background:var(--ink);color:#f9ffef;padding:12px 18px;border-radius:10px;margin:8px 8px 0 0;min-height:44px;font-weight:750}} .cta:hover{{background:#26352f;text-decoration:none}}
.signal-art{{border:1px solid #aebfa8;background:linear-gradient(145deg,#f9ffe9,#e6efd8);border-radius:22px;padding:20px;box-shadow:12px 12px 0 #d6e2cc;position:relative;overflow:hidden}}
.signal-art:before{{content:"";position:absolute;inset:0;background:repeating-linear-gradient(90deg,transparent 0 31px,#cbd8c455 31px 32px);pointer-events:none}} .signal-art .stamp{{font-size:10px;letter-spacing:.18em;color:var(--muted);position:relative}} .signal-art .big{{font-size:34px;font-weight:900;line-height:1.02;margin:12px 0;position:relative;letter-spacing:-.04em}}
.signal-line{{display:flex;justify-content:space-between;align-items:center;border-top:1px solid #aebfa8;padding:11px 0;gap:8px;position:relative}} .signal-line strong{{font-size:13px}} .signal-line span{{font-size:12px;color:var(--muted)}}
.grid{{display:grid;gap:16px}} .grid-2{{grid-template-columns:1.45fr .8fr}} .grid-3{{grid-template-columns:repeat(3,1fr)}} .stack{{display:grid;gap:12px}} .grid>*,.detail-grid>*{{min-width:0}}
.card{{background:var(--card);border:1px solid var(--line);border-radius:var(--radius);padding:20px;box-shadow:0 8px 20px #40502f0a}} .card.tight{{padding:16px}} .card.dark{{background:var(--ink);color:#f6ffe9;border-color:var(--ink)}} .card.dark .muted{{color:#c8d6c6}}
.page-head{{display:flex;justify-content:space-between;gap:18px;align-items:flex-end;margin:34px 0 18px;min-width:0}} .page-head h1{{font-size:36px;overflow-wrap:anywhere}} .page-actions{{display:flex;flex-wrap:wrap;gap:8px;align-items:center;max-width:100%}}
.stat-row{{display:grid;grid-template-columns:repeat(4,1fr);gap:10px;margin:18px 0}} .stat{{border:1px solid var(--line);background:#f9fcef;border-radius:12px;padding:12px 14px}} .stat b{{display:block;font-size:27px;line-height:1.1;font-variant-numeric:tabular-nums}} .stat span{{font-size:11px;color:var(--muted);letter-spacing:.05em}}
.run-card{{display:grid;grid-template-columns:56px 1fr auto;gap:12px;align-items:start;padding:15px;border:1px solid var(--line);border-radius:12px;background:var(--card);margin-bottom:10px;position:relative;overflow:hidden;min-width:0}} .run-card>*{{min-width:0}} .run-card:before{{content:"";position:absolute;left:0;top:0;bottom:0;width:5px;background:var(--muted)}} .run-card.status-healthy:before{{background:var(--green)}} .run-card.status-attention:before{{background:var(--amber)}} .run-card.status-critical:before{{background:var(--red)}} .run-title{{font-weight:780;color:var(--ink);font-size:16px}} .run-meta{{font-size:12px;color:var(--muted);display:flex;gap:10px;flex-wrap:wrap;margin-top:3px}} .run-actions{{display:flex;gap:6px;align-items:center;flex-wrap:wrap;justify-content:flex-end}}
.badge{{display:inline-flex;align-items:center;min-height:24px;padding:2px 8px;border-radius:999px;font-size:11px;font-weight:750;white-space:nowrap}} .status-healthy{{background:var(--green-soft);color:var(--green)}} .status-attention{{background:var(--amber-soft);color:var(--amber)}} .status-critical{{background:var(--red-soft);color:var(--red)}} .status-neutral{{background:#e5ece1;color:var(--ink-soft)}}
.filters{{display:flex;gap:7px;flex-wrap:wrap;margin:12px 0 16px}} .chip{{padding:7px 11px;border:1px solid var(--line);border-radius:999px;background:#f9fcef;color:var(--ink-soft);font-size:12px}} .chip.active{{background:var(--ink);color:#fff;border-color:var(--ink)}}
label{{display:block;font-weight:680;font-size:13px;margin:12px 0 5px}} input,textarea,select{{display:block;width:100%;max-width:100%;padding:10px 11px;border:1px solid #b6c5ae;border-radius:8px;background:#fffef9;color:var(--ink);font:inherit;min-height:42px}} textarea{{resize:vertical}} input:focus,textarea:focus,select:focus,a:focus-visible,button:focus-visible{{outline:3px solid #e99a4b;outline-offset:2px}}
.form-grid{{display:grid;grid-template-columns:1fr 1fr;gap:0 14px}} .form-grid .wide{{grid-column:1/-1}} button{{border:1px solid transparent;border-radius:8px;padding:9px 13px;min-height:44px;background:var(--signal);color:#fff;font:inherit;font-weight:750;cursor:pointer}} button:hover{{filter:brightness(.95)}} button.secondary{{background:#e6eddf;color:var(--ink)}} button.dark{{background:var(--ink)}} button.danger{{background:var(--red)}} button.small{{min-height:34px;padding:6px 10px;font-size:12px}}
.notice{{border-left:4px solid var(--signal);background:var(--signal-soft);padding:10px 13px;border-radius:0 8px 8px 0;margin:12px 0}} .notice.error{{border-color:var(--red);background:var(--red-soft)}} .notice.ok{{border-color:var(--green);background:var(--green-soft)}}
.detail-grid{{display:grid;grid-template-columns:1.5fr .9fr;gap:16px;align-items:start}} .meta-list{{display:grid;grid-template-columns:1fr 1fr;gap:10px;margin:12px 0}} .meta-list div{{border-top:1px solid var(--line);padding-top:8px}} .meta-list span{{display:block;font-size:11px;color:var(--muted)}} .meta-list b{{font-size:14px;overflow-wrap:anywhere}}
pre{{white-space:pre-wrap;overflow-wrap:anywhere;word-break:break-word;background:#18221e;color:#eef7e4;border-radius:10px;padding:14px;font-size:12px;line-height:1.6;max-height:420px;overflow:auto}}
.table-wrap{{overflow:auto;border:1px solid var(--line);border-radius:10px}} table{{width:100%;border-collapse:collapse;font-size:12px;min-width:560px}} th,td{{text-align:left;padding:9px 10px;border-bottom:1px solid #e2e9dc;vertical-align:top}} th{{background:#eef5e5;font-size:11px;color:var(--muted);letter-spacing:.04em}} tr:last-child td{{border-bottom:0}} td.num{{text-align:right;font-variant-numeric:tabular-nums;white-space:nowrap}}
.check{{display:flex;gap:10px;align-items:flex-start;padding:9px 0;border-bottom:1px solid #e6ecdf}} .check:last-child{{border-bottom:0}} .dot{{width:9px;height:9px;border-radius:50%;margin-top:6px;flex:none;background:var(--green)}} .check.warn .dot{{background:var(--amber)}} .check.block .dot{{background:var(--red)}} .check b{{font-size:13px}} .check p{{font-size:12px;color:var(--muted);margin:1px 0 0}}
.ai-grid{{display:grid;grid-template-columns:1fr 1fr;gap:10px}} .ai-grid>div{{min-width:0}} .ai-form button{{width:100%;background:#2c3b34;font-size:12px}} .ai-form .hint{{font-size:11px;color:var(--muted);min-height:40px;margin:3px 0 0}}
.run-list{{list-style:none;padding:0;margin:0}} .run-list li{{padding:9px 0;border-bottom:1px solid #e6ecdf}} .run-list li:last-child{{border-bottom:0}}
.empty{{border:1px dashed #b6c5ae;border-radius:12px;padding:28px;text-align:center;color:var(--muted);background:#fafdf3}} .empty strong{{display:block;color:var(--ink);margin-bottom:4px}}
.footer{{margin-top:40px;padding-top:16px;border-top:1px solid var(--line);color:var(--muted);font-size:11px;display:flex;justify-content:space-between;gap:12px;flex-wrap:wrap}}
.landing-section{{padding:24px 0}} .feature{{border-top:3px solid var(--ink);padding-top:12px}} .feature b{{display:block;margin-bottom:4px}}
@media(max-width:880px){{.hero,.grid-2,.grid-3,.detail-grid{{grid-template-columns:1fr}} .stat-row{{grid-template-columns:repeat(2,1fr)}} .topbar-inner{{align-items:flex-start}} .page-head{{align-items:flex-start;flex-direction:column}} .signal-art{{box-shadow:6px 6px 0 #d6e2cc}}}}
@media(max-width:520px){{.wrap{{padding:0 14px 40px}} .topbar-inner{{padding:10px 14px;display:block}} .brand{{margin-bottom:8px}} nav{{justify-content:flex-start;gap:2px}} .nav-link{{font-size:12px;padding:7px 8px}} h1{{font-size:32px}} .page-head h1{{font-size:30px}} .form-grid,.stat-row{{grid-template-columns:1fr}} .run-card{{grid-template-columns:1fr;padding:14px}} .run-actions{{justify-content:flex-start}} .meta-list{{grid-template-columns:1fr 1fr}} .ai-grid{{grid-template-columns:1fr}} .hero{{padding-top:32px}} .card{{padding:15px}} .footer{{display:block}}}}
@media(prefers-reduced-motion:reduce){{*{{scroll-behavior:auto!important;transition:none!important}}}}
</style></head><body>
<header class="topbar"><div class="topbar-inner"><a class="brand" href="/app"><span class="brand-mark">RB</span><span>Retrieval Bench<small>RETRIEVAL EVALUATION LAB</small></span></a><nav>{nav}</nav></div></header>
<main class="wrap">{body}<div class="footer"><span>Retrieval Bench {domain.VERSION} · 本地检索评测工作台 · 作者：shiyi</span><span>指标由程序计算，方案由人确认。</span></div></main></body></html>'''


def status_badge(status: str) -> str:
    return f'<span class="badge {STATUS_CLASS.get(status, "status-neutral")}">{esc(domain.STATUS_LABEL.get(status, status))}</span>'


def _notice(message: str, kind: str = "") -> str:
    return f'<div class="notice {esc(kind)}">{esc(message)}</div>' if message else ""


def _metric(value: Any, digits: int = 3) -> str:
    try:
        return f"{float(value):.{digits}f}"
    except (TypeError, ValueError):
        return "0.000"


def landing() -> str:
    body = '''
<section class="hero"><div><div class="eyebrow">Retrieval evaluation · 召回评测</div>
<h1>把“感觉变好了”<br>变成可重跑的指标。</h1>
<p>Retrieval Bench 把 support-faq 的查询集、检索结果和失败样例放在一张工作台：程序计算 recall 与 MRR，助手解释指标、判断是否可用，并生成下一轮调优方案。</p>
<div><a class="cta" href="/app">进入工作台 <span aria-hidden="true">→</span></a><a class="cta" style="background:#fff;color:var(--ink);border:1px solid var(--line)" href="/app/runs/new">跑一组查询</a></div>
<p class="small muted" style="margin-top:14px">无需登录 · 本地 SQLite · 核心复核需配置 BYOK 模型</p></div>
<aside class="signal-art" aria-label="召回评测示意"><div class="stamp">DEMO / support-faq-v1 · 3 queries</div><div class="big">recall 0.500<br>MRR 0.667</div>
<div class="signal-line"><strong>命中查询</strong><span>2 / 3</span></div><div class="signal-line"><strong>失败样例</strong><span>2 条 · 缺失 d1、d4</span></div><div class="signal-line"><strong>下一轮</strong><span>补 d1、d4 + 复核同义词</span></div><div class="signal-line"><strong>导出</strong><span>JSON · 可回访</span></div></aside></section>
<section class="landing-section grid grid-3">
<div class="feature"><b>先算，再解释</b><p class="small muted">recall、MRR、precision 和命中率由纯函数计算；模型只解释和提出建议，不改写指标。</p></div>
<div class="feature"><b>失败样例能回指</b><p class="small muted">每条失败保留 qid、查询、相关文档、检索结果和缺失项；解释必须引用这些 qid。</p></div>
<div class="feature"><b>方案可编辑、可导出</b><p class="small muted">生成调优方案后可以继续修改，保存到运行记录，并随完整 JSON 导出。</p></div>
</section>
<section class="landing-section card"><div class="grid grid-2"><div><div class="eyebrow">Four AI moves</div><h2>判断、解释、生成、观察，围绕同一组查询。</h2><p class="muted">默认只算指标，不用规则冒充模型；配置 BYOK 后，预览确认才发送请求，输出需你显式采纳。</p></div><div class="stack small"><div><b>判断</b> · 当前检索是否可用、风险在哪</div><div><b>解释</b> · 指标由哪些查询拉动</div><div><b>生成</b> · 下一轮可执行的调优方案</div><div><b>观察</b> · 读取失败列表、查询详情和策略，再决定下一步</div></div></div></section>'''
    return layout("检索评测工作台", body)


def run_card(item: dict[str, Any]) -> str:
    r = item["result"]
    a = r.get("aggregate", {})
    return f'''<a class="run-card status-{esc(r.get("status", "needs_attention"))}" href="/app/runs/{esc(item["id"])}" style="color:inherit;text-decoration:none">
<div class="mono muted" style="padding-top:2px">{esc(item["id"][:6])}</div><div><div class="run-title">{esc(r.get("dataset", "未命名数据集"))}</div>
<div class="run-meta"><span>recall {_metric(a.get("recall"))}</span><span>MRR {_metric(a.get("mrr"))}</span><span>{esc(a.get("queries", 0))} 条查询</span><span>{esc(a.get("failures", 0))} 条失败</span><span>更新 {esc(str(item.get("updated_at") or item.get("created_at", ""))[:16].replace("T", " "))}</span></div></div>
<div class="run-actions">{status_badge(r.get("status", "needs_attention"))}<span class="muted small">→</span></div></a>'''


def workbench(items: list[dict[str, Any]], counts: dict[str, int], run_counts: dict[str, int], message: str = "", error: str = "") -> str:
    recent = items[:6]
    recent_html = "".join(run_card(item) for item in recent) or empty("还没有评测记录", "粘贴一组查询和检索结果，先得到第一份 recall/MRR。")
    body = f'''<div class="page-head"><div><div class="eyebrow">Bench desk / 今日评测</div><h1>工作台</h1><p class="muted">先看当前失败样例和最近一次召回，再决定补资料、改检索还是扩查询集。</p></div><div class="page-actions"><a class="cta" href="/app/runs/new">新建评测</a></div></div>
{_notice(message, "ok")}{_notice(error, "error")}
<div class="stat-row"><div class="stat"><b>{counts["runs"]}</b><span>评测记录</span></div><div class="stat"><b>{counts["healthy"]}</b><span>可用</span></div><div class="stat"><b>{counts["needs_attention"]}</b><span>需调优</span></div><div class="stat"><b>{counts["critical"]}</b><span>召回不足</span></div></div>
<div class="grid grid-2"><section><div class="card"><h2>最近评测</h2><p class="muted small">按最近更新排序。点开一条记录，查看逐查询指标、失败样例和 AI 方案。</p>{recent_html}</div>
<div class="card" style="margin-top:16px"><h2>AI 使用</h2><p class="muted small">默认只算指标；四项模型能力需要配置 BYOK，未配置时明确失败。确认后才发送到你的模型端点，输出经采纳才进入正式记录。</p><p class="small">运行 {run_counts.get("total", 0)} 次 · 本地 {run_counts.get("local", 0)} · BYOK {run_counts.get("byok", 0)}</p><a class="small" href="/app/ai">查看 AI 记录 →</a></div></section>
<aside class="stack"><div class="card dark"><div class="eyebrow" style="color:#d7f08d">Bench rule</div><h2>指标由程序算</h2><p class="small" style="color:#d5e0d0">recall、MRR、precision 和命中率来自同一份查询集；模型只能引用已算出的 qid 和缺失项，不能改写数字。</p><div class="mono" style="color:#d7f08d">recall + MRR + failure refs</div></div>
<div class="card"><h3>导出与回访</h3><p class="small muted">每条运行可导出完整 JSON，包含查询明细、检查项、AI 输出和备注。</p></div>
<div class="card"><h3>模型接入</h3><p class="small muted">默认只算指标；保存自己的 Base URL、模型名和 Key 后，四项模型能力才可用，页面只显示指纹。</p><a class="small" href="/app/settings/ai">打开模型设置 →</a></div></aside></div>'''
    return layout("工作台", body, active="app")


def runs_page(items: list[dict[str, Any]], status_filter: str = "", query: str = "", message: str = "", error: str = "") -> str:
    chips = [("", "全部"), ("healthy", "可用"), ("needs_attention", "需调优"), ("critical", "召回不足")]
    filters = "".join(
        f'<a class="chip{" active" if status_filter == value else ""}" href="/app/runs?status={value}">{label}</a>'
        for value, label in chips
    )
    rows = "".join(run_card(item) for item in items) or empty("没有符合条件的评测", "换一个筛选条件，或新建一条评测记录。")
    body = f'''<div class="page-head"><div><div class="eyebrow">Evaluation register</div><h1>评测记录</h1><p class="muted">按数据集、状态和最近更新查看全部召回评测。</p></div><a class="cta" href="/app/runs/new">新建评测</a></div>
{_notice(message, "ok")}{_notice(error, "error")}
<div class="card tight"><form method="get" action="/app/runs" style="display:flex;gap:8px;flex-wrap:wrap"><input name="q" value="{esc(query)}" placeholder="搜索数据集或摘要" style="flex:1;min-width:220px"><button type="submit">搜索</button></form><div class="filters">{filters}</div>{rows}</div>'''
    return layout("评测记录", body, active="runs")


def new_page(values: dict[str, Any] | None = None, error: str = "") -> str:
    values = values or {}
    fields = []
    for field in domain.FIELDS:
        name = field["name"]
        value = values.get(name, "")
        required = " required" if field.get("required") else ""
        attrs = f'name="{esc(name)}"'
        if field.get("placeholder"):
            attrs += f' placeholder="{esc(field["placeholder"])}"'
        if field.get("maxlength"):
            attrs += f' maxlength="{int(field["maxlength"])}"'
        if field.get("type") == "textarea":
            control = f'<textarea {attrs} rows="5"{required}>{esc(value)}</textarea>'
        else:
            control = f'<input {attrs} type="text" value="{esc(value)}"{required}>'
        wide = " wide" if field.get("type") == "textarea" else ""
        fields.append(f'<label class="{wide}">{esc(field["label"])}{control}</label>')
    body = f'''<div class="page-head"><div><div class="eyebrow">New benchmark / 录入</div><h1>新建评测</h1><p class="muted">把查询集和实际检索结果贴进来，系统会按 qid 计算 recall、MRR 和失败样例。</p></div><a class="cta" style="background:#e6eddf;color:var(--ink)" href="/app/runs">返回列表</a></div>
{_notice(error, "error")}<div class="grid grid-2"><div class="card"><form method="post" action="/app/runs/create"><div class="form-grid">{"".join(fields)}</div><button type="submit" style="margin-top:16px">计算并保存</button></form></div>
<aside class="card dark"><div class="eyebrow" style="color:#d7f08d">Input contract</div><h2>一行一个 qid</h2><p class="small" style="color:#d5e0d0">查询集和相关文档用于定义“应该召回什么”；检索结果必须按实际排序填写。程序只按 qid 对齐，不猜测缺失结果。</p><div class="stack small" style="color:#e7efdf"><div>q1 | 退款多久到账 | d1,d2</div><div>q1 | d2,d4</div><div>recall = 命中相关文档 / 全部相关文档</div><div>MRR = 首个命中的倒数排名</div></div></aside></div>'''
    return layout("新建评测", body, active="runs")


def _checks(result: dict[str, Any]) -> str:
    rows = []
    for check in result.get("checks", []):
        cls = "" if check.get("ok") else " warn"
        mark = "通过" if check.get("ok") else "注意"
        rows.append(f'<div class="check{cls}"><span class="dot"></span><div><b>{esc(check.get("label"))} · {mark}</b><p>{esc(check.get("detail", ""))}</p></div></div>')
    return "".join(rows) or "<p class='muted small'>暂无检查项。</p>"


def _detail_table(details: list[dict[str, Any]]) -> str:
    rows = []
    for item in details:
        rows.append(
            "<tr>"
            f"<td class='mono'>{esc(item['qid'])}</td>"
            f"<td>{esc(item['query'])}</td>"
            f"<td class='num'>{esc(item['recall'])}</td>"
            f"<td class='num'>{esc(item['rr'])}</td>"
            f"<td>{esc(', '.join(item['retrieved']) or '—')}</td>"
            f"<td>{esc(', '.join(item['missing']) or '—')}</td>"
            "</tr>"
        )
    return "".join(rows)


def _ai_panel(item: dict[str, Any], runs: list[dict[str, Any]], pending: dict[str, Any] | None) -> str:
    forms = []
    for cap in domain.CAPABILITIES:
        forms.append(
            f'<div class="ai-form"><form method="post" action="/app/runs/{esc(item["id"])}/ai/{cap["key"]}">'
            f'<button type="submit">{esc(cap["label"])}</button><p class="hint">{esc(cap["hint"])}</p></form></div>'
        )
    pending_html = ""
    if pending:
        pending_html = f'<div class="notice">待确认：{esc(pending["capability"])} · <a href="/app/ai/pending/{esc(pending["id"])}">查看并确认 →</a></div>'
    run_items = "".join(
        f'<li><a href="/app/ai/runs/{esc(run["id"])}">{esc(cap_label(run["capability"]))}</a> · {esc(run["provider"])} · {esc(run["created_at"][:16].replace("T", " "))}</li>'
        for run in runs[:6]
    ) or "<li class='muted small'>还没有 AI 运行。</li>"
    return f'''<div class="card" style="margin-top:16px"><h2>AI 助手</h2><p class="small muted">必须先配置 BYOK 模型；未配置时四项能力明确失败，不生成规则冒充结果。模型输出需在运行详情页显式采纳后进入正式记录。</p>{pending_html}<div class="ai-grid">{"".join(forms)}</div><h3 style="margin-top:16px">最近 AI 运行</h3><ul class="run-list">{run_items}</ul></div>'''


def _model_review_card(result: dict[str, Any]) -> str:
    review = result.get("model_review") or {}
    if not review:
        return '<div class="card" style="margin-top:16px"><h2>正式模型复核</h2><div class="notice">尚未采纳任何模型输出；recall/MRR 可用，但正式判断、解释、方案和观察仍为空。</div></div>'
    sections = []
    for capability in domain.MODEL_REVIEW_CAPABILITIES:
        entry = review.get(capability)
        if not entry:
            continue
        output = entry.get("output") or {}
        meta = f"{entry.get('model', '')} · {entry.get('run_id', '')} · {entry.get('created_at', '')[:16]}"
        if capability == "judge":
            body = (
                f"<p><b>{esc(output.get('verdict', ''))}</b> / 风险 {esc(output.get('risk', ''))} / "
                f"置信度 {esc(output.get('confidence', ''))}</p>"
                f"<p class='small'>{esc(output.get('next_action', ''))}</p>"
            )
        elif capability == "explain":
            body = f"<h3>{esc(output.get('title', ''))}</h3><p>{esc(output.get('body', ''))}</p>"
        elif capability == "generate":
            suggestions = "".join(
                f'<li><b>{esc(item.get("qid", ""))}</b> · {esc(item.get("suggestion", ""))}</li>'
                for item in output.get("suggestions", [])
            )
            body = f"<h3>{esc(output.get('title', ''))}</h3><pre>{esc(output.get('body', ''))}</pre><ul>{suggestions}</ul>"
        else:
            steps = output.get("steps") or []
            body = (
                f"<p>{esc(output.get('summary', ''))}</p>"
                f"<p class='small muted'>工具链：{esc(' → '.join(str(step.get('tool', '')) for step in steps))}</p>"
            )
        sections.append(f'<div style="border-top:1px solid var(--line);padding-top:10px;margin-top:10px"><div class="eyebrow">{esc(cap_label(capability))}</div><p class="tiny mono">{esc(meta)}</p>{body}</div>')
    return f'''<div class="card" style="margin-top:16px"><h2>正式模型复核</h2><p class="small muted">这些内容由已确认的 BYOK 模型运行产生，并已写入记录、随 JSON 导出。指标仍由程序计算。</p>{"".join(sections)}</div>'''


def detail_page(
    item: dict[str, Any],
    runs: list[dict[str, Any]],
    pending: dict[str, Any] | None = None,
    message: str = "",
    error: str = "",
) -> str:
    result = item["result"]
    aggregate = result.get("aggregate", {})
    suggestions = "".join(
        f'<li><b>{esc(s["qid"])}</b> · {esc(s["suggestion"])}</li>' for s in result.get("suggestions", [])
    ) or "<li class='muted small'>没有规则草稿。</li>"
    body = f'''<div class="page-head"><div><div class="eyebrow">Run detail / {esc(item["id"])}</div><h1>{esc(result.get("dataset", "未命名数据集"))}</h1><p class="muted">{esc(result.get("summary", ""))}</p></div><div class="page-actions">{status_badge(result.get("status", "needs_attention"))}<a class="cta" style="background:#e6eddf;color:var(--ink)" href="/app/runs">返回列表</a><a class="cta" href="/app/runs/{esc(item["id"])}/export">导出 JSON</a></div></div>
{_notice(message, "ok")}{_notice(error, "error")}
<div class="stat-row"><div class="stat"><b>{_metric(aggregate.get("recall"))}</b><span>Recall</span></div><div class="stat"><b>{_metric(aggregate.get("mrr"))}</b><span>MRR</span></div><div class="stat"><b>{_metric(aggregate.get("hit_rate"))}</b><span>命中查询</span></div><div class="stat"><b>{esc(aggregate.get("failures", 0))}</b><span>失败样例</span></div></div>
<div class="detail-grid"><section><div class="card"><h2>逐查询结果</h2><p class="small muted">按 qid 对齐；缺失项来自查询集的相关文档，不由模型补造。</p><div class="table-wrap"><table><thead><tr><th>qid</th><th>查询</th><th>Recall</th><th>RR</th><th>检索结果</th><th>缺失</th></tr></thead><tbody>{_detail_table(result.get("details", []))}</tbody></table></div></div>
{_model_review_card(result)}
<div class="card" style="margin-top:16px"><h2>规则草稿（非正式方案）</h2><p class="small muted">由确定性规则生成，只供排查；不会自动写入正式模型复核，也不会被当作模型结果。</p><ul>{suggestions}</ul></div>
<div class="card" style="margin-top:16px"><h2>人工备注</h2><form method="post" action="/app/runs/{esc(item["id"])}/memo"><label>人工补充，不替代模型复核<textarea name="memo" rows="8">{esc(result.get("memo", ""))}</textarea></label><button type="submit">保存备注</button></form></div></section>
<aside><div class="card"><h2>检查项</h2>{_checks(result)}</div>{_ai_panel(item, runs, pending)}</aside></div>'''
    return layout("评测详情", body, active="runs")


def ai_page(runs: list[dict[str, Any]], counts: dict[str, int], message: str = "", error: str = "") -> str:
    rows = "".join(
        f'<li><a href="/app/ai/runs/{esc(run["id"])}">{esc(cap_label(run["capability"]))}</a> · {esc(run["provider"])} · {esc(run["model"])} · {esc(run["created_at"][:16].replace("T", " "))}</li>'
        for run in runs
    ) or "<li class='muted small'>还没有 AI 运行。</li>"
    body = f'''<div class="page-head"><div><div class="eyebrow">AI audit</div><h1>AI 记录</h1><p class="muted">查看判断、解释、生成和观察的实际输入输出、来源与耗时。</p></div><a class="cta" style="background:#e6eddf;color:var(--ink)" href="/app">返回工作台</a></div>
{_notice(message, "ok")}{_notice(error, "error")}
<div class="stat-row"><div class="stat"><b>{counts.get("total", 0)}</b><span>全部运行</span></div><div class="stat"><b>{counts.get("local", 0)}</b><span>本地规则</span></div><div class="stat"><b>{counts.get("byok", 0)}</b><span>BYOK</span></div><div class="stat"><b>{esc(domain.VERSION)}</b><span>版本</span></div></div>
<div class="card"><ul class="run-list">{rows}</ul></div>'''
    return layout("AI 记录", body, active="ai")


def run_detail(
    run: dict[str, Any],
    record: dict[str, Any] | None = None,
    message: str = "",
    error: str = "",
) -> str:
    output = json.dumps(run["output"], ensure_ascii=False, indent=2)
    input_json = json.dumps(run["input"], ensure_ascii=False, indent=2)
    adoption = ""
    if record:
        review = record["result"].get("model_review") or {}
        adopted = (review.get(run["capability"]) or {}).get("run_id") == run["id"]
        if adopted:
            adoption = '<div class="notice ok">该模型运行已采纳进正式记录；导出会包含此复核包。</div>'
        elif run["provider"] == "byok":
            adoption = f'''<div class="card" style="margin-top:16px"><h3>采纳为正式模型复核</h3><p class="small muted">确认输出可回指 qid / 指标后，写入“{esc(record["result"].get("dataset", ""))}”记录并随 JSON 导出。</p><form method="post" action="/app/ai/runs/{esc(run["id"])}/adopt"><input type="hidden" name="record_id" value="{esc(record["id"])}"><input type="hidden" name="record_version" value="{esc(record["version"])}"><button type="submit">采纳到正式记录</button></form></div>'''
        else:
            adoption = '<div class="notice">本地规则运行不能采纳为正式模型复核。</div>'
    body = f'''<div class="page-head"><div><div class="eyebrow">AI run / {esc(run["id"])}</div><h1>{esc(cap_label(run["capability"]))}</h1><p class="muted">{esc(run["provider"])} · {esc(run["model"])} · {esc(run["created_at"][:16].replace("T", " "))}</p></div><a class="cta" style="background:#e6eddf;color:var(--ink)" href="/app/ai">返回 AI 记录</a></div>
{_notice(message, "ok")}{_notice(error, "error")}{adoption}
<div class="grid grid-2"><div class="card"><h2>输出</h2><pre>{esc(output)}</pre></div><div class="card"><h2>输入</h2><pre>{esc(input_json)}</pre><p class="small muted">Provider={esc(run["provider"])} · latency={esc(run["latency_ms"])}ms · tokens={esc(run["input_tokens"])}/{esc(run["output_tokens"])}</p></div></div>'''
    return layout("AI 运行", body, active="ai")


def settings_page(settings: dict[str, Any], message: str = "", error: str = "") -> str:
    selected = settings.get("mode", "local")
    body = f'''<div class="page-head"><div><div class="eyebrow">Model settings / BYOK</div><h1>模型设置</h1><p class="muted">默认只算指标；判断、解释、生成、观察需要配置自己的 OpenAI 兼容端点。保存不等于已验证。</p></div><a class="cta" style="background:#e6eddf;color:var(--ink)" href="/app">返回工作台</a></div>
{_notice(message, "ok")}{_notice(error, "error")}<div class="grid grid-2"><div class="card"><form method="post" action="/app/settings/ai">
<label>运行模式<select name="mode"><option value="local"{" selected" if selected == "local" else ""}>仅指标（不联网，模型不可用）</option><option value="byok"{" selected" if selected == "byok" else ""}>BYOK（自带 Key）</option></select></label>
<label>API Base URL<input name="base_url" value="{esc(settings.get("base_url", ""))}" placeholder="https://api.openai.com/v1"></label>
<label>模型名<input name="model_name" value="{esc(settings.get("model_name", ""))}" placeholder="gpt-4o-mini"></label>
<label>API Key<input type="password" name="api_key" placeholder="{'已保存，留空则保留' if settings.get('api_key_saved') else 'sk-...'}" autocomplete="new-password"></label>
<label><span class="small">已保存指纹：<span class="mono">{esc(settings.get("api_key_fingerprint") or "未保存")}</span></span></label>
<label class="small"><input type="checkbox" name="clear_key" value="1" style="display:inline;width:auto;min-height:0"> 删除已保存的 Key</label>
<div class="form-grid"><label>超时（秒）<input name="timeout_seconds" type="number" min="1" max="60" value="{esc(settings.get("timeout_seconds", 20))}"></label><label>输出上限<input name="max_output_tokens" type="number" min="64" max="4000" value="{esc(settings.get("max_output_tokens", 900))}"></label><label>每日请求上限<input name="daily_limit" type="number" min="1" max="200" value="{esc(settings.get("daily_limit", 20))}"></label></div>
<button type="submit" style="margin-top:16px">保存设置</button></form></div>
<aside class="stack"><div class="card dark"><div class="eyebrow" style="color:#d7f08d">Boundary</div><h2>保存 ≠ 已验证</h2><p class="small" style="color:#d5e0d0">页面只显示指纹，不返回 Key。预览页会列出将发送的端点、模型和消息数；确认后才发起请求。</p></div><div class="card"><h3>当前配置</h3><p class="small muted">模式：{esc(selected)}<br>Key：{esc("已保存" if settings.get("api_key_saved") else "未保存")}<br>生成代际：{esc(settings.get("settings_generation", 0))}</p><p class="small muted">真实模型连接与效果待你用自己的 Key 验证；CI 只使用合成响应。</p></div></aside></div>'''
    return layout("模型设置", body, active="settings")


def pending_page(pending: dict[str, Any], item: dict[str, Any], error: str = "") -> str:
    body = f'''<div class="page-head"><div><div class="eyebrow">Confirmation / {esc(pending["id"])}</div><h1>确认发送到模型</h1><p class="muted">这一步才会发起网络请求。请核对对象、端点、模型和消息。</p></div><a class="cta" style="background:#e6eddf;color:var(--ink)" href="/app/runs/{esc(item["id"])}">返回详情</a></div>
{_notice(error, "error")}<div class="grid grid-2"><div class="card"><h2>预览</h2><pre>{esc(pending["preview"])}</pre><form method="post" action="/app/ai/pending/{esc(pending["id"])}/confirm"><input type="hidden" name="record_id" value="{esc(item["id"])}"><button type="submit">确认并发送</button></form><form method="post" action="/app/ai/pending/{esc(pending["id"])}/cancel" style="margin-top:8px"><input type="hidden" name="record_id" value="{esc(item["id"])}"><button class="secondary" type="submit">取消</button></form></div>
<div class="card"><h2>对象</h2><p><b>{esc(item["result"].get("dataset", ""))}</b></p><p class="small muted">{esc(item["result"].get("summary", ""))}</p><p class="small muted">能力：{esc(pending["capability"])}<br>步骤：{esc(pending["step"])}<br>状态：{esc(pending["status"])}<br>过期：{esc(pending["expires_at"][:16].replace("T", " "))}</p><p class="small muted">确认时会重新校验记录版本、配置代际、Key 指纹和发送内容；任一变化都会作废。</p></div></div>'''
    return layout("确认发送", body, active="ai")


def help_page() -> str:
    body = '''<div class="page-head"><div><div class="eyebrow">How it works</div><h1>帮助与数据说明</h1><p class="muted">Retrieval Bench 是一个本地优先的检索评测工作台。</p></div><a class="cta" style="background:#e6eddf;color:var(--ink)" href="/app">返回工作台</a></div>
<div class="grid grid-2"><div class="card"><h2>怎么开始</h2><ol><li>新建评测，填入数据集名称、查询集和实际检索结果。</li><li>查看 recall、MRR、命中率和失败样例。</li><li>用判断/解释/生成/观察梳理下一轮方案。</li><li>保存备注并导出 JSON，回访对比。</li></ol><h3>输入格式</h3><pre>q1 | 退款多久到账 | d1,d2
q1 | d2,d4</pre><p class="small muted">查询集每行三列，检索结果每行两列；qid 必须一致。</p></div>
<div class="card"><h2>数据与边界</h2><p class="small muted">数据默认保存在本机 SQLite。BYOK Key 服务端加密保存，页面只显示指纹；预览确认后才发送。模型输出只作为建议，recall/MRR 由程序计算。</p><p class="small muted">未实现真实身份认证、完整 WCAG、读屏和回执防篡改声明。模拟模型通过只证明协议与业务集成，真实模型效果待用自己的 Key 验证。</p><p class="small muted">作者：shiyi · GitHub @wushiyi105-jpg · 18384198104</p></div></div>'''
    return layout("帮助", body, active="help")


def empty(title: str, detail: str) -> str:
    return f'<div class="empty"><strong>{esc(title)}</strong><span class="small">{esc(detail)}</span></div>'
