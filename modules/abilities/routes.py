from threading import RLock
from flask import Blueprint, current_app, jsonify, render_template, request
from .contexts import Expired
from .preferences import preferences, validate_preferences, PREF_PATH
from .service import (
    Abilities,
    VersionConflict,
)

blueprint = Blueprint(
    "abilities", __name__, template_folder="templates", static_folder="static"
)
_initialization_lock = RLock()


def service():
    with _initialization_lock:
        if "abilities" not in current_app.extensions:
            current_app.extensions["abilities"] = Abilities(
                current_app.extensions["config_store"],
                current_app.extensions["connections"],
            )
    return current_app.extensions["abilities"]


@blueprint.before_request
def cleanup():
    service().contexts.clean()
    service().questions.clean()


def payload():
    value = request.get_json(silent=True)
    if not isinstance(value, dict):
        raise ValueError("请求内容必须是 JSON 对象")
    return value


@blueprint.errorhandler(ValueError)
@blueprint.errorhandler(KeyError)
def invalid(error):
    return jsonify(error=str(error)), 400


@blueprint.errorhandler(VersionConflict)
def conflict(error):
    return jsonify(error=str(error)), 409


@blueprint.errorhandler(Expired)
def expired(error):
    return jsonify(error=str(error)), 410


@blueprint.errorhandler(RuntimeError)
@blueprint.errorhandler(OSError)
def unavailable(error):
    return jsonify(error=str(error)), 503


@blueprint.get("/")
def index():
    return render_template("abilities/index.html")


@blueprint.get('/api/factories')
def factories():
    return jsonify(factories=service().registry.list())

@blueprint.post('/api/questions')
def question():
    return jsonify(service().create_question(payload()))

@blueprint.delete('/api/questions/<key>')
def release_question(key):
    service().questions.release(key)
    return '', 204


@blueprint.post("/api/contexts")
def prepare():
    return jsonify(service().prepare(payload()))


@blueprint.post("/api/probe")
def probe():
    return jsonify(service().probe(payload()))


@blueprint.delete("/api/contexts/<key>")
def release(key):
    service().contexts.release(key)
    return "", 204


@blueprint.route("/api/preferences", methods=["GET", "PUT"])
def prefs():
    store = service().store
    with store.lock:
        current = preferences(store, service().registry)
        if request.method == "PUT":
            current = validate_preferences(payload(), service().registry)
            store.write_json(PREF_PATH, current)
    return jsonify(current)
