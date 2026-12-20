from flask import Blueprint, render_template
portal=Blueprint('portal',__name__,template_folder='templates',static_folder='static',static_url_path='/common/portal/static')
@portal.get('/')
def index(): return render_template('portal/index.html')
