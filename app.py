from flask import Flask, redirect, url_for
from common.config.store import ConfigStore
from common.connections.service import ConnectionService
from common.connections.routes import connections
from common.connections.local import runtime
from common.portal.routes import portal
from common.modules.registry import register_modules

def create_app(config_root=None,module_specs=None):
    app=Flask(__name__,static_folder=None)
    store=ConfigStore(config_root)
    settings=store.read_json('config.json',{'schema_version':1})
    if settings.get('schema_version')!=1: raise ValueError('应用配置版本无效')
    if not store.path('config.json').exists(): store.write_json('config.json',settings)
    app.extensions['config_store']=store
    app.extensions['connections']=ConnectionService(store)
    app.register_blueprint(portal)
    app.register_blueprint(connections)
    app.register_blueprint(runtime)
    if module_specs is None:
        from modules.catalog import MODULES
        module_specs=MODULES
    app.extensions['modules']=register_modules(app,list(module_specs))
    @app.context_processor
    def navigation(): return {'module_specs':app.extensions['modules']}
    if any(module.id == "abilities" for module in app.extensions["modules"]):
        app.add_url_rule("/modules/candy/", "legacy_candy", lambda: redirect(url_for("abilities.index")))
    return app
