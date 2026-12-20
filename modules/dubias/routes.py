from threading import RLock

from flask import Blueprint, current_app, jsonify, request, render_template
from .service import Dubias, preferences, validate_preferences, PREF_PATH
from .bank import sdk, catalog
from .contexts import Expired
from .sampling import SamplingError

_initialization_lock = RLock()

blueprint=Blueprint('dubias',__name__,template_folder='templates',static_folder='static')

def service():
    with _initialization_lock:
        if 'dubias' not in current_app.extensions:
            current_app.extensions['dubias']=Dubias(current_app.extensions['config_store'],current_app.extensions['connections'])
    return current_app.extensions['dubias']

@blueprint.before_request
def cleanup():
    service().contexts.clean()

def payload():
    value=request.get_json(silent=True)
    if not isinstance(value,dict): raise ValueError('请求内容必须是 JSON 对象')
    return value

@blueprint.errorhandler(ValueError)
@blueprint.errorhandler(KeyError)
def invalid(error): return jsonify(error=str(error)),400

@blueprint.errorhandler(Expired)
def expired(error): return jsonify(error=str(error)),410

@blueprint.errorhandler(RuntimeError)
def unavailable(error): return jsonify(error=str(error)),503

@blueprint.errorhandler(SamplingError)
def upstream(error): return jsonify(error=str(error)),502

@blueprint.get('/')
def index(): return render_template('dubias/index.html')

@blueprint.get('/api/challenges')
def challenges(): return jsonify(challenges=sdk().generate_challenges(3))

@blueprint.post('/api/contexts')
def prepare(): return jsonify(service().prepare(payload()))

@blueprint.delete('/api/contexts/<key>')
def release(key):
    service().contexts.release(key)
    return '',204

@blueprint.post('/api/probe')
def probe(): return jsonify(service().probe(payload()))

@blueprint.post('/api/analyze')
def analyze(): return jsonify(service().analyze(payload()))

@blueprint.get('/api/bank')
def bank(): return jsonify(catalog(service().bank.load()))

@blueprint.post('/api/bank/update')
def update(): return jsonify(service().bank.update())

@blueprint.route('/api/preferences',methods=['GET','PUT'])
def prefs():
    store=service().store
    with store.lock:
        current=preferences(store)
        if request.method=='PUT':
            current=validate_preferences(payload())
            store.write_json(PREF_PATH,current)
    return jsonify(current)
