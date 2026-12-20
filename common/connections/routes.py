from flask import Blueprint,current_app,jsonify,render_template,request
from werkzeug.exceptions import BadRequest
from .redaction import _redacted_upstream_text
connections=Blueprint('connections',__name__,url_prefix='/common/connections',template_folder='templates',static_folder='static')
def service(): return current_app.extensions['connections']
@connections.get('/')
def index(): return render_template('connections/index.html')
@connections.route('/api',methods=['GET','POST'])
def collection():
    if request.method=='GET': return jsonify(connections=service().list())
    return jsonify(connection=service().create(request.get_json())),201
@connections.route('/api/<connection_id>',methods=['GET','PUT','DELETE'])
def item(connection_id):
    if request.method=='GET': return jsonify(connection=service().get(connection_id))
    if request.method=='PUT': return jsonify(connection=service().update(connection_id,request.get_json()))
    service().delete(connection_id); return '',204
@connections.post('/api/<connection_id>/inspect')
def inspect(connection_id): return jsonify(service().inspect(service().resolve(connection_id)))
@connections.post('/api/<connection_id>/models')
def models(connection_id): return jsonify(models=service().list_models(service().resolve(connection_id)))
@connections.errorhandler(Exception)
def error(exc):
    status=404 if isinstance(exc,KeyError) else 400 if isinstance(exc,(ValueError,BadRequest)) else 502
    message=str(exc)
    try:
        for record in service()._read()['connections']:
            message=_redacted_upstream_text(message,record['config'].get('api_key',''))
    except Exception: message=_redacted_upstream_text(message,'')
    return jsonify(error=message),status
