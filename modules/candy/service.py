"""Candy batch validation, snapshots and single-round evaluation."""

import math
import json
import re
from time import monotonic
from common.connections.errors import (
    StructuredCompletionError,
    CompletionFailureDetails,
)
from .contexts import Contexts
from .question import question_payload, CANDY_QUESTION_ID
from .grading import build_candy_result

PREF_PATH = "modules/candy/config.json"
MODES = ("api", "codex", "dsh")
FIELDS = {
    "connection_id",
    "path",
    "rounds",
    "timeout",
    "model",
    "reasoning_effort",
    "temperature",
    "use_user_config",
}


class VersionConflict(ValueError):
    pass


def validate_options(value, mode):
    if not isinstance(value, dict) or set(value) - FIELDS:
        raise ValueError("测试参数无效")
    allowed = {"rounds", "timeout", "connection_id" if mode=="api" else "path"}
    if mode == "api":
        allowed |= {"model", "reasoning_effort", "temperature"}
    if mode == "codex":
        allowed |= {"model", "reasoning_effort", "use_user_config"}
    if set(value) - allowed:
        raise ValueError("此模式不支持该参数")
    for field, low, high in [("rounds", 1, 50), ("timeout", 30, 1800)]:
        if field in value and (
            type(value[field]) is not int or not low <= value[field] <= high
        ):
            raise ValueError(f"{field} 必须为 {low}–{high} 的整数")
    for field in ("connection_id", "path", "model", "reasoning_effort"):
        if field in value and not isinstance(value[field], str):
            raise ValueError(f"{field} 无效")
    if "model" in value and not value["model"].strip():
        raise ValueError("请选择模型")
    if (
        mode == "codex"
        and "model" in value
        and not re.fullmatch(r"[A-Za-z0-9._/:-]{1,128}", value["model"])
    ):
        raise ValueError("模型标识无效")
    efforts = (
        ("low", "medium", "high", "xhigh")
        if mode == "codex"
        else ("", "none", "minimal", "low", "medium", "high", "xhigh")
    )
    if "reasoning_effort" in value and value["reasoning_effort"] not in efforts:
        raise ValueError("推理强度无效")
    temperature = value.get("temperature")
    if temperature is not None and (
        type(temperature) not in (int, float)
        or not math.isfinite(temperature)
        or not 0 <= temperature <= 2
    ):
        raise ValueError("温度必须为 0–2 的数值")
    if "use_user_config" in value and type(value["use_user_config"]) is not bool:
        raise ValueError("读取用户配置必须为布尔值")
    return dict(value)


def validate_preferences(value):
    if not isinstance(value, dict) or set(value) - {
        "schema_version",
        "selected_mode",
        "modes",
    }:
        raise ValueError("糖果配置无效")
    if type(value.get("schema_version")) is not int or value["schema_version"] != 1:
        raise ValueError("糖果配置版本无效")
    if (
        value.get("selected_mode") not in MODES
        or not isinstance(value.get("modes"), dict)
        or set(value["modes"]) - set(MODES)
    ):
        raise ValueError("糖果模式配置无效")
    return {
        **value,
        "modes": {
            mode: validate_options(options, mode)
            for mode, options in value["modes"].items()
        },
    }


def preferences(store):
    from common.connections.local import migrate_preferences
    from common.connections.service import ConnectionService
    value = validate_preferences(
        migrate_preferences(store.read_json(
            PREF_PATH, {"schema_version": 1, "selected_mode": "api", "modes": {}}
        ), ConnectionService(store))
    )
    if not store.path(PREF_PATH).exists():
        store.write_json(PREF_PATH, value)
    return value


def redact_text(text, api_key):
    """Redact the complete diagnostic before any caller truncates its preview."""
    if text is None:
        return None
    text = re.sub(r"\x1b\[[0-?]*[ -/]*[@-~]", "", text)
    if api_key:
        for secret in (
            api_key,
            json.dumps(api_key)[1:-1],
            json.dumps(api_key, ensure_ascii=False)[1:-1],
        ):
            text = text.replace(secret, "[REDACTED]")
    text = re.sub(r"""(?i)\bBearer\s+[^\s,;"'<>]+""", "Bearer [REDACTED]", text)
    text = re.sub(r"(?i)\bBasic\s+[A-Za-z0-9+/=]+", "Basic [REDACTED]", text)
    text = re.sub(
        r"""(?i)(["']?\b(?:api[_-]?key|x[_-]api[_-]?key|access[_-]?token|"""
        r"""refresh[_-]?token|id[_-]?token|token|authorization|password|passwd|"""
        r"""client[_-]?secret|secret|cookie|set[_-]?cookie)["']?\s*[:=]\s*)"""
        r"""("(?:\\.|[^"\\])*(?:"|$)|'(?:\\.|[^'\\])*(?:'|$)|[^\s,;<>"']+)""",
        lambda match: (
            match[1]
            + (
                match[2][0] + "[REDACTED]" + match[2][0]
                if match[2][0] in "\"'"
                else "[REDACTED]"
            )
        ),
        text,
    )
    text = re.sub(r"\bsk-[A-Za-z0-9_-]+", "[REDACTED]", text)
    return re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]", "", text)


class Candy:
    def __init__(self, store, connections):
        self.store = store
        self.connections = connections
        self.contexts = Contexts()

    def prepare(self, payload):
        if set(payload) - FIELDS - {"mode", "question_id"}:
            raise ValueError("未知测试参数")
        if payload.get("question_id") != CANDY_QUESTION_ID:
            raise VersionConflict("题目版本已变化，请重新开始")
        prefs = preferences(self.store)
        mode = payload.get("mode")
        if "mode" in payload and mode not in MODES:
            raise ValueError("测试模式无效")
        mode = mode or 'api'
        validate_options({k:v for k,v in payload.items() if k in FIELDS},mode)
        saved = prefs['modes'].get(mode,{})
        snapshot = (self.connections.resolve(payload.get('connection_id') or saved.get('connection_id'))
                    if mode=='api' else self.connections.resolve_local(mode,payload.get('path',saved.get('path',''))))
        if mode != snapshot.type: raise ValueError('连接类型与测试模式不匹配')
        if mode == "api" and snapshot.config["protocol"] not in (
            "chat_completions",
            "messages",
        ):
            raise ValueError("糖果测试仅支持 Chat Completions 和 Messages")
        options = {"rounds": 5, "timeout": 600}
        options.update(prefs["modes"].get(mode, {}))
        options.update({k: v for k, v in payload.items() if k in FIELDS})
        options = validate_options(options, mode)
        if mode != "dsh":
            options.setdefault("model", snapshot.defaults.get("model", ""))
            options.setdefault(
                "reasoning_effort",
                snapshot.defaults.get("reasoning_effort")
                or ("low" if mode == "codex" else ""),
            )
            if mode == "api" and snapshot.config["protocol"] == "messages":
                options["reasoning_effort"] = ""
            validate_options(options, mode)
        if mode != "api":
            status = self.connections.inspect(snapshot)
            if not status.get("available"):
                raise RuntimeError(status.get("error") or "程序不可用")
        question = question_payload()
        key = self.contexts.create(snapshot, options, question)
        summary = {
            "mode": mode,
            "connection_name": snapshot.name,
            "rounds": options["rounds"],
            "timeout": options["timeout"],
            "model": options.get("model"),
            "reasoning_effort": options.get("reasoning_effort"),
        }
        if mode == "dsh":
            summary["model"] = dict(snapshot.config.get("desktop_model") or {})
        secret = snapshot.config.get("api_key", "")
        summary = {
            k: redact_text(v, secret) if isinstance(v, str) else v
            for k, v in summary.items()
        }
        return {"context_id": key, "question": question, "summary": summary}

    def probe(self, payload):
        if set(payload) - {"context_id", "question_id", "round"}:
            raise ValueError("未知请求参数")
        if payload.get("question_id") != CANDY_QUESTION_ID:
            raise VersionConflict("题目版本已变化，请重新开始")
        with self.contexts.use(payload.get("context_id")) as item:
            options, snapshot = item["options"], item["snapshot"]
            if item["question"]["question_id"] != CANDY_QUESTION_ID:
                raise VersionConflict("题目版本已变化，请重新开始")
            round_number = payload.get("round")
            if (
                type(round_number) is not int
                or round_number != item["next_round"]
                or round_number > options["rounds"]
            ):
                raise ValueError("轮次无效或已执行")
            item["next_round"] += 1
            execution = {}
            if snapshot.type == "codex":
                execution = {
                    "ignore_user_config": not options.get("use_user_config", False),
                    "ephemeral": True,
                    "isolated_workspace": True,
                }
            elif snapshot.type == "dsh":
                execution = {"isolated_workspace": True, "disable_tools": True}
            started = monotonic()
            secret = snapshot.config.get("api_key", "")
            try:
                response = self.connections.complete(
                    snapshot,
                    item["question"]["prompt"],
                    model=options.get("model"),
                    reasoning_effort=options.get("reasoning_effort"),
                    timeout=options["timeout"],
                    temperature=options.get("temperature"),
                    options=execution,
                )
                text = response.get("text")
                if not isinstance(text, str) or not text.strip():
                    raise StructuredCompletionError(
                        "未返回可用回答",
                        details=CompletionFailureDetails(
                            text=text if isinstance(text, str) else None,
                            usage=response.get("usage"),
                        ),
                    )
                result = build_candy_result(
                    text, response.get("usage"), monotonic() - started
                )
            except Exception as error:
                details = getattr(error, "details", None)
                result = dict(
                    question_id=CANDY_QUESTION_ID,
                    status="error",
                    answer=getattr(details, "text", None),
                    final_answer=None,
                    grading_reason=None,
                    usage=getattr(details, "usage", None),
                    elapsed_seconds=monotonic() - started,
                    tps=None,
                    error=redact_text(str(error), secret),
                )
            result["answer"] = redact_text(result["answer"], secret)
            return result
