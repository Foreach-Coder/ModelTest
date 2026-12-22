"""Generic question-bound batches with independent single-round calls."""
from time import monotonic
from common.connections.errors import StructuredCompletionError, CompletionFailureDetails
from .contexts import Contexts
from .questions import Questions
from .factories.registry import default_registry
from .preferences import preferences, validate_options, validate_factory_options, FIELDS, MODES
from .results import build_result, failed_result, redact, redact_result

class VersionConflict(ValueError):
    pass

class Abilities:
    def __init__(self, store, connections, registry=None):
        self.store = store
        self.connections = connections
        self.contexts = Contexts()
        self.questions = Questions()
        self.registry = registry or default_registry()

    def create_question(self, payload):
        if not isinstance(payload, dict) or set(payload) - {'factory_id', 'params'}:
            raise ValueError('出题请求无效')
        factory = self.registry.get(payload.get('factory_id'))
        params = validate_factory_options(payload.get('params', {}), factory)
        question = factory.create(params)
        self.questions.add(question)
        return question.public()

    def prepare(self, payload):
        if set(payload) - FIELDS - {"mode", "question_id"}:
            raise ValueError("未知测试参数")
        question = self.questions.get(payload.get("question_id"))
        prefs = preferences(self.store, self.registry)
        mode = payload.get("mode")
        if "mode" in payload and mode not in MODES:
            raise ValueError("测试模式无效")
        mode = mode or 'api'
        validate_options({k:v for k,v in payload.items() if k in FIELDS},mode)
        saved = prefs['modes'].get(mode,{})
        snapshot = (self.connections.resolve(payload.get('connection_id') or saved.get('connection_id'))
                    if mode=='api' else self.connections.resolve_local(mode,payload.get('path',saved.get('path','')),
                        **({'model':payload.get('model',saved.get('model'))} if mode=='dsh' else {})))
        if mode != snapshot.type: raise ValueError('连接类型与测试模式不匹配')
        if mode == "api" and snapshot.config["protocol"] not in (
            "chat_completions",
            "messages",
        ):
            raise ValueError("能力测试仅支持 Chat Completions 和 Messages")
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
        for field in ("connection_name", "model", "reasoning_effort"):
            summary[field] = redact(summary[field], secret)
        return {"context_id": key, "question": question.public(), "summary": summary}

    def probe(self, payload):
        if set(payload) - {"context_id", "question_id", "round"}:
            raise ValueError("未知请求参数")
        with self.contexts.use(payload.get("context_id")) as item:
            options, snapshot = item["options"], item["snapshot"]
            if item["question"].question_id != payload.get("question_id"):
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
                    item["question"].prompt,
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
            except Exception as error:
                result = failed_result(item['question'], error, monotonic() - started)
            else:
                result = build_result(item['question'], text, response.get('usage'), monotonic() - started)
            return redact_result(result, secret)
